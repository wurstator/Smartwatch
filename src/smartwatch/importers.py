import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from smartwatch.db import utc_now

MAX_IMPORT_BYTES = 50 * 1024 * 1024
MAX_MEMBER_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 1000


class ImportValidationError(ValueError):
    pass


@dataclass(slots=True)
class ImportResult:
    sha256: str
    filename: str
    files_imported: int = 0
    samples_imported: int = 0
    nights_imported: int = 0
    warnings: list[str] = field(default_factory=list)
    skipped: bool = False


def _csv_rows(reader: csv.DictReader, filename: str) -> Iterator[dict[str, str]]:
    try:
        yield from reader
    except csv.Error as error:
        raise ImportValidationError(f"{filename}: invalid CSV: {error}") from error


def _csv_fieldnames(reader: csv.DictReader, filename: str) -> Sequence[str] | None:
    try:
        return reader.fieldnames
    except csv.Error as error:
        raise ImportValidationError(f"{filename}: invalid CSV: {error}") from error


def _normalize_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _row_value(row: dict[str, str], *names: str) -> str | None:
    normalized = {_normalize_header(key): value for key, value in row.items() if key}
    for name in names:
        target = _normalize_header(name)
        for key, value in normalized.items():
            if (key == target or key.startswith(f"{target}_")) and value and value.strip():
                return value.strip()
    return None


def _parse_timestamp(value: str, timezone: str) -> str:
    try:
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            parsed = datetime.fromtimestamp(float(value), UTC)
        else:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError) as error:
        raise ImportValidationError(f"Invalid timestamp: {value!r}") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(timezone))
    return parsed.astimezone(UTC).isoformat()


def _parse_number(value: str | None, field_name: str) -> float | None:
    if value is None or not value.strip():
        return None
    cleaned = value.strip().replace(",", ".")
    match = re.fullmatch(
        r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)(?:\s*[a-zA-Zµ°%/+]+)?",
        cleaned,
    )
    if not match:
        raise ImportValidationError(f"Invalid numeric value for {field_name}: {value!r}")
    parsed = float(match.group(1))
    if not math.isfinite(parsed):
        raise ImportValidationError(f"Invalid numeric value for {field_name}: {value!r}")
    return parsed


def _parse_array(value: str, field_name: str) -> list[float]:
    try:
        parsed = json.loads(value)
    except (json.JSONDecodeError, RecursionError) as error:
        raise ImportValidationError(f"Invalid {field_name} array") from error
    if not isinstance(parsed, list) or not all(
        isinstance(item, int | float) and not isinstance(item, bool) and math.isfinite(float(item))
        for item in parsed
    ):
        raise ImportValidationError(f"Invalid {field_name} array: values must be finite numbers")
    return [float(item) for item in parsed]


def _metric_from_filename(filename: str) -> tuple[str, str]:
    metric = Path(filename).stem.lower().removeprefix("raw_")
    if "spo2" in metric:
        unit = "%"
    elif "hr" in metric or "heart" in metric:
        unit = "bpm"
    elif "sleep_state" in metric or "sleep-state" in metric:
        unit = "state"
    else:
        unit = ""
    return metric, unit


def _insert_sample(
    connection: sqlite3.Connection,
    metric: str,
    start_ts: str,
    end_ts: str,
    value: float,
    unit: str,
    source_file: str,
) -> bool:
    identity = f"{metric}|{start_ts}|{end_ts}|{value}|{unit}"
    dedup_key = hashlib.sha256(identity.encode()).hexdigest()
    cursor = connection.execute(
        """
        INSERT OR IGNORE INTO samples(
            metric, start_ts, end_ts, value, unit, source_file, dedup_key, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (metric, start_ts, end_ts, value, unit, source_file, dedup_key, utc_now()),
    )
    return cursor.rowcount > 0


def _import_raw(
    connection: sqlite3.Connection,
    filename: str,
    content: str,
    timezone: str,
) -> int:
    reader = csv.DictReader(io.StringIO(content))
    fieldnames = _csv_fieldnames(reader, filename)
    if fieldnames is None or not {"start", "duration", "value"}.issubset(
        {name.strip().lower() for name in fieldnames if name}
    ):
        raise ImportValidationError(f"{filename}: expected start,duration,value columns")
    metric, unit = _metric_from_filename(filename)
    inserted = 0
    for line_number, row in enumerate(_csv_rows(reader, filename), start=2):
        normalized = {_normalize_header(key): value or "" for key, value in row.items() if key}
        try:
            start = datetime.fromisoformat(_parse_timestamp(normalized["start"], timezone))
            durations = _parse_array(normalized["duration"], "duration")
            values = _parse_array(normalized["value"], "value")
        except KeyError as error:
            raise ImportValidationError(f"{filename}:{line_number}: missing column") from error
        if len(durations) != len(values):
            raise ImportValidationError(f"{filename}:{line_number}: array lengths differ")
        cursor = start
        for duration, value in zip(durations, values, strict=True):
            if duration <= 0:
                continue
            end = cursor + timedelta(seconds=duration)
            inserted += _insert_sample(
                connection,
                metric,
                cursor.isoformat(),
                end.isoformat(),
                value,
                unit,
                filename,
            )
            cursor = end
    return inserted


def _import_sleep(
    connection: sqlite3.Connection, filename: str, content: str, timezone: str
) -> int:
    reader = csv.DictReader(io.StringIO(content))
    imported = 0
    fields = {
        "light_s": ("light (s)", "light"),
        "deep_s": ("deep (s)", "deep"),
        "rem_s": ("rem (s)", "rem"),
        "awake_s": ("awake (s)", "awake"),
        "wakeups": ("wake up", "wakeups"),
        "duration_to_sleep_s": ("Duration to sleep (s)",),
        "duration_to_wakeup_s": ("Duration to wake up (s)",),
        "snoring_s": ("Snoring (s)",),
        "snoring_episodes": ("Snoring episodes",),
        "hr_avg": ("Average heart rate",),
        "hr_min": ("Heart rate (min)",),
        "hr_max": ("Heart rate (max)",),
    }
    for line_number, row in enumerate(_csv_rows(reader, filename), start=2):
        start_value = _row_value(row, "from", "start")
        end_value = _row_value(row, "to", "end")
        if start_value is None or end_value is None:
            raise ImportValidationError(f"{filename}:{line_number}: missing sleep start/end")
        start_ts = _parse_timestamp(start_value, timezone)
        end_ts = _parse_timestamp(end_value, timezone)
        if datetime.fromisoformat(end_ts) <= datetime.fromisoformat(start_ts):
            raise ImportValidationError(f"{filename}:{line_number}: sleep end must be after start")
        values = {
            column: _parse_number(_row_value(row, *aliases), column)
            for column, aliases in fields.items()
        }
        connection.execute(
            """
            INSERT INTO sleep_nights(
                start_ts, end_ts, light_s, deep_s, rem_s, awake_s, wakeups,
                duration_to_sleep_s, duration_to_wakeup_s, snoring_s, snoring_episodes,
                hr_avg, hr_min, hr_max, night_events, source_file
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(start_ts) DO UPDATE SET
                end_ts=excluded.end_ts, light_s=excluded.light_s, deep_s=excluded.deep_s,
                rem_s=excluded.rem_s, awake_s=excluded.awake_s, wakeups=excluded.wakeups,
                duration_to_sleep_s=excluded.duration_to_sleep_s,
                duration_to_wakeup_s=excluded.duration_to_wakeup_s,
                snoring_s=excluded.snoring_s, snoring_episodes=excluded.snoring_episodes,
                hr_avg=excluded.hr_avg, hr_min=excluded.hr_min, hr_max=excluded.hr_max,
                night_events=excluded.night_events, source_file=excluded.source_file
            """,
            (
                start_ts,
                end_ts,
                *values.values(),
                _row_value(row, "Night events") or "",
                filename,
            ),
        )
        imported += 1
    return imported


GENERIC_FILES = {
    "weight.csv": (("weight", ("weight", "poids"), "kg"),),
    "spo2.csv": (("spo2_manual", ("spo2", "oxygen_saturation"), "%"),),
    "temperature.csv": (("body_temperature", ("temperature", "body_temperature"), "°C"),),
    "calories.csv": (("calories", ("calories",), "kcal"),),
    "height.csv": (("height", ("height", "taille"), "m"),),
    "activity.csv": (
        ("steps", ("steps",), "count"),
        ("distance", ("distance",), ""),
        ("elevation", ("elevation", "floors"), "floors"),
        ("active_calories", ("active_calories", "calories"), "kcal"),
    ),
}


def _import_generic(
    connection: sqlite3.Connection,
    filename: str,
    content: str,
    timezone: str,
) -> int:
    reader = csv.DictReader(io.StringIO(content))
    inserted = 0
    metrics = GENERIC_FILES[filename]
    for line_number, row in enumerate(_csv_rows(reader, filename), start=2):
        timestamp = _row_value(row, "date", "datetime", "timestamp", "start")
        if timestamp is None:
            raise ImportValidationError(f"{filename}:{line_number}: missing date")
        start_ts = _parse_timestamp(timestamp, timezone)
        for metric, aliases, unit in metrics:
            value = _parse_number(_row_value(row, *aliases), metric)
            if value is not None:
                inserted += _insert_sample(
                    connection, metric, start_ts, start_ts, value, unit, filename
                )
    return inserted


def _decode(content: bytes, filename: str) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ImportValidationError(f"{filename}: CSV must be UTF-8") from error


def _zip_members(content: bytes) -> list[tuple[str, bytes]]:
    members: list[tuple[str, bytes]] = []
    total_size = 0
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            items = [item for item in archive.infolist() if not item.is_dir()]
            if len(items) > MAX_ARCHIVE_MEMBERS:
                raise ImportValidationError("Archive has too many members")
            for item in items:
                if Path(item.filename).suffix.lower() != ".csv":
                    continue
                member_name = Path(item.filename).name
                if item.flag_bits & 0x1:
                    raise ImportValidationError(
                        f"{member_name}: encrypted ZIP members are unsupported"
                    )
                if item.file_size > MAX_MEMBER_BYTES:
                    raise ImportValidationError(f"{member_name}: member is too large")
                with archive.open(item) as source:
                    member_content = source.read(MAX_MEMBER_BYTES + 1)
                if len(member_content) > MAX_MEMBER_BYTES:
                    raise ImportValidationError(f"{member_name}: member is too large")
                total_size += len(member_content)
                if total_size > MAX_UNCOMPRESSED_BYTES:
                    raise ImportValidationError("Archive uncompressed content is too large")
                members.append((member_name, member_content))
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, NotImplementedError) as error:
        raise ImportValidationError("Invalid or unsupported ZIP archive") from error
    return members


def import_bytes(
    connection: sqlite3.Connection,
    filename: str,
    content: bytes,
    raw_dir: Path,
    timezone: str = "UTC",
) -> ImportResult:
    if len(content) > MAX_IMPORT_BYTES:
        raise ImportValidationError("Archive exceeds the 50 MiB import limit")
    digest = hashlib.sha256(content).hexdigest()
    existing = connection.execute(
        "SELECT filename FROM import_batches WHERE sha256 = ?", (digest,)
    ).fetchone()
    if existing:
        return ImportResult(sha256=digest, filename=filename, skipped=True)

    suffix = Path(filename).suffix.lower() or ".csv"
    if suffix == ".zip":
        members = _zip_members(content)
    elif suffix == ".csv":
        if len(content) > MAX_MEMBER_BYTES:
            raise ImportValidationError("CSV member is too large")
        members = [(Path(filename).name, content)]
    else:
        raise ImportValidationError("Only ZIP and CSV imports are supported")

    result = ImportResult(sha256=digest, filename=filename)
    with connection:
        for member_name, member_content in members:
            basename = member_name.lower()
            text = _decode(member_content, member_name)
            if basename == "sleep.csv":
                result.nights_imported += _import_sleep(connection, member_name, text, timezone)
                result.files_imported += 1
            elif basename in GENERIC_FILES:
                result.samples_imported += _import_generic(connection, member_name, text, timezone)
                result.files_imported += 1
            elif basename.startswith("raw_") and basename.endswith(".csv"):
                result.samples_imported += _import_raw(connection, member_name, text, timezone)
                result.files_imported += 1
            elif basename not in {"account.csv", "user.csv"}:
                result.warnings.append(f"Ignored unsupported file: {member_name}")
        if result.files_imported == 0:
            raise ImportValidationError("No supported Withings CSV file found")
        connection.execute(
            """
            INSERT INTO import_batches(
                sha256, filename, imported_at, status, files_imported,
                samples_imported, nights_imported, message
            ) VALUES (?, ?, ?, 'ok', ?, ?, ?, ?)
            """,
            (
                digest,
                filename,
                utc_now(),
                result.files_imported,
                result.samples_imported,
                result.nights_imported,
                json.dumps(result.warnings),
            ),
        )
    raw_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw_path = raw_dir / f"{digest}{suffix}"
    raw_path.write_bytes(content)
    if os.name == "posix":
        raw_path.chmod(0o600)
    return result


def import_file(
    connection: sqlite3.Connection,
    path: Path,
    raw_dir: Path,
    timezone: str = "UTC",
) -> ImportResult:
    return import_bytes(connection, path.name, path.read_bytes(), raw_dir, timezone)
