import sqlite3
from collections.abc import Mapping
from datetime import date

from smartwatch.db import utc_now

DEFAULT_LOG: dict[str, object] = {
    "log_date": "",
    "sport_done": 0,
    "sport_type": "",
    "sport_duration_min": None,
    "sport_reps": None,
    "swimming_done": 0,
    "swimming_duration_min": None,
    "meals_text": "",
    "alcohol": 0,
    "late_meal": 0,
    "medication_text": "",
    "weight_kg": None,
    "mask_used": 0,
    "mask_hours": None,
    "mask_discomfort": "",
    "sleep_quality": None,
    "notes": "",
}

TEXT_LIMITS = {
    "sport_type": 100,
    "meals_text": 2000,
    "medication_text": 2000,
    "mask_discomfort": 500,
    "notes": 2000,
}


def validate_day(value: str) -> str:
    return date.fromisoformat(value).isoformat()


def get_log(connection: sqlite3.Connection, day: str) -> dict[str, object]:
    day = validate_day(day)
    row = connection.execute("SELECT * FROM daily_logs WHERE log_date = ?", (day,)).fetchone()
    if row is None:
        return {**DEFAULT_LOG, "log_date": day}
    return dict(row)


def _text(form: Mapping[str, object], key: str) -> str:
    value = form.get(key, "")
    if not isinstance(value, str):
        return ""
    value = value.strip()
    limit = TEXT_LIMITS.get(key, 2000)
    if len(value) > limit:
        raise ValueError(f"{key} exceeds {limit} characters")
    return value


def _checkbox(form: Mapping[str, object], key: str) -> int:
    return int(form.get(key) in {"on", "1", "true"})


def _optional_float(
    form: Mapping[str, object], key: str, minimum: float, maximum: float
) -> float | None:
    value = form.get(key)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = float(value)
    except ValueError as error:
        raise ValueError(f"{key} must be numeric") from error
    if not minimum <= parsed <= maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}")
    return parsed


def _optional_int(form: Mapping[str, object], key: str, minimum: int, maximum: int) -> int | None:
    value = _optional_float(form, key, minimum, maximum)
    if value is None:
        return None
    if not value.is_integer():
        raise ValueError(f"{key} must be an integer")
    return int(value)


def save_log(connection: sqlite3.Connection, day: str, form: Mapping[str, object]) -> None:
    day = validate_day(day)
    values = (
        day,
        _checkbox(form, "sport_done"),
        _text(form, "sport_type"),
        _optional_float(form, "sport_duration_min", 0, 1440),
        _optional_int(form, "sport_reps", 0, 100000),
        _checkbox(form, "swimming_done"),
        _optional_float(form, "swimming_duration_min", 0, 1440),
        _text(form, "meals_text"),
        _checkbox(form, "alcohol"),
        _checkbox(form, "late_meal"),
        _text(form, "medication_text"),
        _optional_float(form, "weight_kg", 2, 500),
        _checkbox(form, "mask_used"),
        _optional_float(form, "mask_hours", 0, 24),
        _text(form, "mask_discomfort"),
        _optional_int(form, "sleep_quality", 1, 5),
        _text(form, "notes"),
        utc_now(),
    )
    with connection:
        connection.execute(
            """
            INSERT INTO daily_logs(
                log_date, sport_done, sport_type, sport_duration_min, sport_reps,
                swimming_done, swimming_duration_min, meals_text, alcohol, late_meal,
                medication_text, weight_kg, mask_used, mask_hours, mask_discomfort,
                sleep_quality, notes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(log_date) DO UPDATE SET
                sport_done=excluded.sport_done, sport_type=excluded.sport_type,
                sport_duration_min=excluded.sport_duration_min, sport_reps=excluded.sport_reps,
                swimming_done=excluded.swimming_done,
                swimming_duration_min=excluded.swimming_duration_min,
                meals_text=excluded.meals_text, alcohol=excluded.alcohol,
                late_meal=excluded.late_meal, medication_text=excluded.medication_text,
                weight_kg=excluded.weight_kg, mask_used=excluded.mask_used,
                mask_hours=excluded.mask_hours, mask_discomfort=excluded.mask_discomfort,
                sleep_quality=excluded.sleep_quality, notes=excluded.notes,
                updated_at=excluded.updated_at
            """,
            values,
        )
