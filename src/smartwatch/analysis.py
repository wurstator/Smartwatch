import json
import math
import sqlite3
import statistics
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from smartwatch.db import utc_now

METHOD_VERSION = "2.0"


@dataclass(frozen=True, slots=True)
class AnalysisParams:
    spo2_min_valid: float = 50.0
    spo2_max_valid: float = 100.0
    min_coverage: float = 0.5
    min_valid_samples: int = 10
    min_event_seconds: float = 60.0
    event_gap_seconds: float = 120.0
    baseline_nights: int = 28
    min_baseline_nights: int = 7
    robust_z_threshold: float = 3.5
    severe_spo2_threshold: float = 88.0
    severe_duration_seconds: float = 300.0
    hr_min_valid: float = 20.0
    hr_max_valid: float = 250.0


@dataclass(frozen=True, slots=True)
class Sample:
    start: datetime
    end: datetime
    value: float


def _datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _normalize_samples(samples: list[Sample]) -> list[Sample]:
    events: dict[datetime, list[tuple[int, int, float]]] = {}
    for index, sample in enumerate(samples):
        if sample.end <= sample.start:
            continue
        events.setdefault(sample.start, []).append((1, index, sample.value))
        events.setdefault(sample.end, []).append((-1, index, sample.value))
    timestamps = sorted(events)
    active: dict[int, float] = {}
    active_sum = 0.0
    normalized: list[Sample] = []
    for start, end in zip(timestamps, timestamps[1:], strict=False):
        for change, index, value in events[start]:
            if change > 0:
                active[index] = value
                active_sum += value
            else:
                active.pop(index, None)
                active_sum -= value
        if active and end > start:
            normalized.append(Sample(start, end, active_sum / len(active)))
    return normalized


def _covered_seconds(samples: list[Sample]) -> float:
    return sum((sample.end - sample.start).total_seconds() for sample in samples)


def _weighted_mean(samples: list[Sample]) -> float | None:
    duration = _covered_seconds(samples)
    if duration <= 0:
        return None
    return (
        sum(sample.value * (sample.end - sample.start).total_seconds() for sample in samples)
        / duration
    )


def _weighted_quantile(samples: list[Sample], quantile: float) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples, key=lambda sample: sample.value)
    total = _covered_seconds(ordered)
    if total <= 0:
        return None
    target = quantile * total
    cumulative = 0.0
    for index, sample in enumerate(ordered):
        cumulative += (sample.end - sample.start).total_seconds()
        if cumulative > target or math.isclose(cumulative, target):
            if quantile == 0.5 and math.isclose(cumulative, target) and index + 1 < len(ordered):
                return (sample.value + ordered[index + 1].value) / 2
            return sample.value
    return ordered[-1].value


def _weighted_std(samples: list[Sample], mean: float | None) -> float | None:
    duration = _covered_seconds(samples)
    if mean is None or duration <= 0 or len(samples) < 2:
        return None
    variance = (
        sum(
            (sample.end - sample.start).total_seconds() * (sample.value - mean) ** 2
            for sample in samples
        )
        / duration
    )
    return math.sqrt(max(0.0, variance))


def _desaturation_events(
    samples: list[Sample], baseline: float, drop: float, params: AnalysisParams
) -> tuple[int, float]:
    events: list[tuple[datetime, datetime]] = []
    current_start: datetime | None = None
    current_end: datetime | None = None
    for sample in samples:
        flagged = sample.value <= baseline - drop
        if flagged:
            if (
                current_start is None
                or current_end is None
                or sample.start > current_end + timedelta(seconds=params.event_gap_seconds)
            ):
                if current_start is not None and current_end is not None:
                    events.append((current_start, current_end))
                current_start = sample.start
            current_end = sample.end
        elif current_start is not None and current_end is not None:
            events.append((current_start, current_end))
            current_start = None
            current_end = None
    if current_start is not None and current_end is not None:
        events.append((current_start, current_end))
    durations = [(end - start).total_seconds() for start, end in events]
    accepted = [duration for duration in durations if duration >= params.min_event_seconds]
    return len(accepted), sum(accepted)


def _longest_below(samples: list[Sample], threshold: float, gap_seconds: float) -> float:
    longest = 0.0
    current_start: datetime | None = None
    current_end: datetime | None = None
    for sample in samples:
        if sample.value <= threshold:
            if current_start is None or current_end is None:
                current_start = sample.start
            elif sample.start > current_end + timedelta(seconds=gap_seconds):
                longest = max(longest, (current_end - current_start).total_seconds())
                current_start = sample.start
            current_end = sample.end
        elif current_start is not None and current_end is not None:
            longest = max(longest, (current_end - current_start).total_seconds())
            current_start = None
            current_end = None
    if current_start is not None and current_end is not None:
        longest = max(longest, (current_end - current_start).total_seconds())
    return longest


def _night_samples(
    connection: sqlite3.Connection,
    start: datetime,
    end: datetime,
    metric_pattern: str,
    valid_range: tuple[float, float] | None = None,
) -> tuple[list[Sample], int]:
    rows = connection.execute(
        """
        SELECT start_ts, end_ts, value FROM samples
        WHERE metric LIKE ? AND start_ts < ? AND end_ts > ?
        ORDER BY start_ts
        """,
        (metric_pattern, end.isoformat(), start.isoformat()),
    ).fetchall()
    valid: list[Sample] = []
    invalid = 0
    for row in rows:
        value = float(row["value"])
        sample_start = max(start, _datetime(row["start_ts"]))
        sample_end = min(end, _datetime(row["end_ts"]))
        if sample_end <= sample_start:
            continue
        is_valid = math.isfinite(value)
        if valid_range is not None:
            is_valid = is_valid and valid_range[0] <= value <= valid_range[1]
        if is_valid:
            valid.append(Sample(sample_start, sample_end, value))
        else:
            invalid += 1
    return valid, invalid


def _valid_summary_hr(value: object, params: AnalysisParams) -> float | None:
    if not isinstance(value, int | float):
        return None
    numeric = float(value)
    if not math.isfinite(numeric) or not params.hr_min_valid <= numeric <= params.hr_max_valid:
        return None
    return numeric


def _compute_night(
    connection: sqlite3.Connection, night: sqlite3.Row, params: AnalysisParams
) -> dict[str, float | int | str | None]:
    start = _datetime(night["start_ts"])
    end = _datetime(night["end_ts"])
    if end <= start:
        raise ValueError(f"Sleep night end must be after start: {night['start_ts']}")
    duration = (end - start).total_seconds()
    raw_spo2, invalid = _night_samples(
        connection,
        start,
        end,
        "%spo2%",
        (params.spo2_min_valid, params.spo2_max_valid),
    )
    spo2 = _normalize_samples(raw_spo2)
    valid_seconds = _covered_seconds(spo2)
    coverage = valid_seconds / duration if duration > 0 else 0.0
    values = [sample.value for sample in spo2]
    mean = _weighted_mean(spo2)
    median = _weighted_quantile(spo2, 0.5)
    baseline = _weighted_quantile(spo2, 0.75)
    desat3_count, desat3_seconds = (
        _desaturation_events(spo2, baseline, 3.0, params) if baseline is not None else (0, 0.0)
    )
    desat4_count, _ = (
        _desaturation_events(spo2, baseline, 4.0, params) if baseline is not None else (0, 0.0)
    )
    observation_hours = valid_seconds / 3600
    severe_seconds = _longest_below(spo2, params.severe_spo2_threshold, params.event_gap_seconds)
    hr_range = (params.hr_min_valid, params.hr_max_valid)
    hr, _ = _night_samples(connection, start, end, "%hr%", hr_range)
    if not hr:
        hr, _ = _night_samples(connection, start, end, "%heart%", hr_range)
    hr = _normalize_samples(hr)
    hr_values = [sample.value for sample in hr]
    quality = (
        "good"
        if coverage >= params.min_coverage and len(raw_spo2) >= params.min_valid_samples
        else "low"
    )
    return {
        "night_start": night["start_ts"],
        "night_end": night["end_ts"],
        "duration_s": duration,
        "spo2_valid_samples": len(raw_spo2),
        "spo2_invalid_samples": invalid,
        "spo2_valid_seconds": valid_seconds,
        "spo2_coverage": coverage,
        "spo2_quality": quality,
        "spo2_mean": mean,
        "spo2_median": median,
        "spo2_baseline": baseline,
        "spo2_min": min(values) if values else None,
        "spo2_max": max(values) if values else None,
        "spo2_std": _weighted_std(spo2, mean),
        "spo2_t90_pct": (
            100 * _covered_seconds([sample for sample in spo2 if sample.value < 90]) / valid_seconds
            if valid_seconds
            else None
        ),
        "desat3_count": desat3_count,
        "desat3_seconds": desat3_seconds,
        "odi3": desat3_count / observation_hours if observation_hours else None,
        "desat4_count": desat4_count,
        "odi4": desat4_count / observation_hours if observation_hours else None,
        "severe_spo2_seconds": severe_seconds,
        "hr_avg": (_weighted_mean(hr) if hr else _valid_summary_hr(night["hr_avg"], params)),
        "hr_min": (min(hr_values) if hr_values else _valid_summary_hr(night["hr_min"], params)),
        "hr_max": (max(hr_values) if hr_values else _valid_summary_hr(night["hr_max"], params)),
        "wakeups": night["wakeups"],
        "light_s": night["light_s"],
        "deep_s": night["deep_s"],
        "rem_s": night["rem_s"],
        "awake_s": night["awake_s"],
    }


def _robust_score(
    value: float, history: list[float], direction: int, min_delta: float, z_threshold: float
) -> float:
    median = statistics.median(history)
    mad = statistics.median(abs(item - median) for item in history)
    scale = 1.4826 * mad
    difference = (value - median) * direction
    if scale > 0:
        score = difference / scale
        return score if score >= z_threshold else 0.0
    outside = (direction > 0 and value > max(history)) or (direction < 0 and value < min(history))
    if outside and difference >= min_delta:
        return difference / min_delta
    return 0.0


def _detect_anomalies(
    features: list[dict[str, float | int | str | None]], params: AnalysisParams
) -> list[dict[str, Any]]:
    anomalies: list[dict[str, object]] = []
    rules = (
        ("personal_odi3", "odi3", 1, 0.1, "ODI 3 %"),
        ("personal_t90", "spo2_t90_pct", 1, 1.0, "temps sous 90 %"),
        ("personal_wakeups", "wakeups", 1, 2.0, "réveils"),
        ("personal_spo2_min", "spo2_min", -1, 2.0, "SpO₂ minimale"),
    )
    for index, night in enumerate(features):
        night_start = str(night["night_start"])
        if night["spo2_quality"] == "low":
            anomalies.append(
                {
                    "night_start": night_start,
                    "kind": "data_quality",
                    "severity": "warning",
                    "score": night["spo2_coverage"],
                    "message": (
                        "Couverture SpO₂ insuffisante : interpréter cette nuit avec prudence."
                    ),
                    "details": {
                        "coverage": night["spo2_coverage"],
                        "valid_samples": night["spo2_valid_samples"],
                        "invalid_samples": night["spo2_invalid_samples"],
                    },
                }
            )
            continue
        severe_seconds = float(night["severe_spo2_seconds"] or 0)
        if severe_seconds >= params.severe_duration_seconds:
            anomalies.append(
                {
                    "night_start": night_start,
                    "kind": "severe_desaturation",
                    "severity": "critical",
                    "score": severe_seconds,
                    "message": (
                        f"SpO₂ ≤ {params.severe_spo2_threshold:g} % pendant "
                        f"{severe_seconds / 60:.1f} min : signal à discuter avec un professionnel."
                    ),
                    "details": {"threshold": params.severe_spo2_threshold},
                }
            )
        history_nights = features[max(0, index - params.baseline_nights) : index]
        for kind, metric, direction, min_delta, label in rules:
            value = night[metric]
            if not isinstance(value, int | float):
                continue
            history: list[float] = []
            for item in history_nights:
                historical_value = item[metric]
                if (
                    item["spo2_quality"] == "good"
                    and isinstance(historical_value, int | float)
                    and math.isfinite(float(historical_value))
                ):
                    history.append(float(historical_value))
            if len(history) < params.min_baseline_nights:
                continue
            score = _robust_score(
                float(value), history, direction, min_delta, params.robust_z_threshold
            )
            if score > 0:
                baseline = statistics.median(history)
                anomalies.append(
                    {
                        "night_start": night_start,
                        "kind": kind,
                        "severity": "warning",
                        "score": score,
                        "message": (
                            f"{label} inhabituel par rapport aux {len(history)} nuits précédentes "
                            f"(valeur {value:.2f}, médiane {baseline:.2f})."
                        ),
                        "details": {"metric": metric, "baseline_median": baseline},
                    }
                )
    return anomalies


def analyze(connection: sqlite3.Connection, params: AnalysisParams | None = None) -> int:
    params = params or AnalysisParams()
    nights = connection.execute("SELECT * FROM sleep_nights ORDER BY start_ts").fetchall()
    if not nights:
        raise ValueError("No sleep nights available")
    features = [_compute_night(connection, night, params) for night in nights]
    anomalies = _detect_anomalies(features, params)
    with connection:
        cursor = connection.execute(
            "INSERT INTO analysis_runs(created_at, method_version, params_json) VALUES (?, ?, ?)",
            (utc_now(), METHOD_VERSION, json.dumps(asdict(params))),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("Could not create analysis run")
        run_id = cursor.lastrowid
        for night in features:
            connection.execute(
                """
                INSERT INTO night_features(run_id, night_start, features_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, night["night_start"], json.dumps(night), utc_now()),
            )
        for anomaly in anomalies:
            connection.execute(
                """
                INSERT INTO anomalies(
                    run_id, night_start, kind, severity, score, message, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    anomaly["night_start"],
                    anomaly["kind"],
                    anomaly["severity"],
                    anomaly["score"],
                    anomaly["message"],
                    json.dumps(anomaly["details"]),
                ),
            )
    return run_id


def latest_run_id(connection: sqlite3.Connection) -> int | None:
    row = connection.execute("SELECT MAX(id) AS id FROM analysis_runs").fetchone()
    return int(row["id"]) if row["id"] is not None else None


def get_features(connection: sqlite3.Connection, run_id: int | None = None) -> list[dict[str, Any]]:
    if run_id is None:
        run_id = latest_run_id(connection)
    if run_id is None:
        return []
    rows = connection.execute(
        "SELECT features_json FROM night_features WHERE run_id = ? ORDER BY night_start", (run_id,)
    ).fetchall()
    return [json.loads(row["features_json"]) for row in rows]


def get_anomalies(
    connection: sqlite3.Connection, run_id: int | None = None
) -> list[dict[str, Any]]:
    if run_id is None:
        run_id = latest_run_id(connection)
    if run_id is None:
        return []
    rows = connection.execute(
        """
        SELECT night_start, kind, severity, score, message, details_json
        FROM anomalies WHERE run_id = ? ORDER BY night_start DESC, id DESC
        """,
        (run_id,),
    ).fetchall()
    return [
        {
            "night_start": row["night_start"],
            "kind": row["kind"],
            "severity": row["severity"],
            "score": row["score"],
            "message": row["message"],
            "details": json.loads(row["details_json"]),
        }
        for row in rows
    ]
