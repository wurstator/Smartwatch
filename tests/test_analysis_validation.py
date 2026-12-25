import math
import random
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from smartwatch.analysis import analyze, get_anomalies, get_features
from smartwatch.db import connect, init_db, utc_now


def _insert_night(
    connection: sqlite3.Connection,
    start: datetime,
    values: list[float],
    duration_minutes: int | None = None,
) -> None:
    duration = duration_minutes or len(values)
    end = start + timedelta(minutes=duration)
    connection.execute(
        """
        INSERT INTO sleep_nights(
            start_ts, end_ts, hr_avg, hr_min, hr_max, wakeups, source_file
        ) VALUES (?, ?, 60, 50, 70, 2, 'validation')
        """,
        (start.isoformat(), end.isoformat()),
    )
    for index, value in enumerate(values):
        sample_start = start + timedelta(minutes=index)
        sample_end = sample_start + timedelta(minutes=1)
        connection.execute(
            """
            INSERT INTO samples(
                metric, start_ts, end_ts, value, unit, source_file, dedup_key, created_at
            ) VALUES ('spo2_auto', ?, ?, ?, '%', 'validation', ?, ?)
            """,
            (
                sample_start.isoformat(),
                sample_end.isoformat(),
                value,
                f"{start.isoformat()}-{index}",
                utc_now(),
            ),
        )


def test_overlapping_samples_use_time_weighted_features(
    connection: sqlite3.Connection,
) -> None:
    start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC)
    _insert_night(connection, start, [], duration_minutes=30)
    samples = [
        (0, 10, 90.0),
        (5, 10, 96.0),
        (10, 30, 96.0),
    ]
    for index, (start_minute, end_minute, value) in enumerate(samples):
        connection.execute(
            """
            INSERT INTO samples(
                metric, start_ts, end_ts, value, unit, source_file, dedup_key, created_at
            ) VALUES ('spo2_auto', ?, ?, ?, '%', 'validation', ?, ?)
            """,
            (
                (start + timedelta(minutes=start_minute)).isoformat(),
                (start + timedelta(minutes=end_minute)).isoformat(),
                value,
                f"overlap-{index}",
                utc_now(),
            ),
        )

    feature = get_features(connection, analyze(connection))[0]

    expected_mean = (5 * 90 + 5 * 93 + 20 * 96) / 30
    expected_variance = (
        5 * (90 - expected_mean) ** 2
        + 5 * (93 - expected_mean) ** 2
        + 20 * (96 - expected_mean) ** 2
    ) / 30
    assert float(feature["spo2_valid_seconds"]) == 1800
    assert math.isclose(float(feature["spo2_mean"]), expected_mean)
    assert math.isclose(float(feature["spo2_std"]), math.sqrt(expected_variance))
    assert float(feature["spo2_median"]) == 96


def test_high_desaturation_burden_does_not_hide_events(
    connection: sqlite3.Connection,
) -> None:
    pattern = [90, 96, 90, 96, 90, 96, 90, 96, 90, 90]
    values = [float(value) for value in pattern for _ in range(30)]
    start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC)
    _insert_night(connection, start, values)

    feature = get_features(connection, analyze(connection))[0]

    assert float(feature["spo2_median"]) == 90
    assert float(feature["spo2_baseline"]) == 96
    assert int(feature["desat3_count"]) == 5


def test_severe_alert_requires_adequate_coverage(connection: sqlite3.Connection) -> None:
    start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC)
    _insert_night(connection, start, [85.0] * 10, duration_minutes=480)

    anomalies = get_anomalies(connection, analyze(connection))

    assert "data_quality" in {item["kind"] for item in anomalies}
    assert "severe_desaturation" not in {item["kind"] for item in anomalies}


def test_personal_alerts_skip_low_quality_current_night(connection: sqlite3.Connection) -> None:
    start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC)
    for night_index in range(8):
        _insert_night(connection, start + timedelta(days=night_index), [96.0] * 120)
    low_start = start + timedelta(days=8)
    _insert_night(connection, low_start, [85.0] * 10, duration_minutes=480)

    anomalies = get_anomalies(connection, analyze(connection))
    low_kinds = {item["kind"] for item in anomalies if item["night_start"] == low_start.isoformat()}

    assert low_kinds == {"data_quality"}


def test_labeled_simulation_detection_bounds(tmp_path: Path) -> None:
    true_positive = false_positive = true_negative = false_negative = 0
    for seed in range(8):
        database_path = tmp_path / f"simulation-{seed}.db"
        init_db(database_path)
        with connect(database_path) as connection:
            for night_index in range(20):
                rng = random.Random(seed * 100 + night_index)
                values = [96 + rng.gauss(0, 0.25) for _ in range(120)]
                labeled = night_index >= 8 and night_index % 2 == 1
                if labeled:
                    for event_start in (10, 40, 70, 100):
                        for index in range(event_start, event_start + 8):
                            values[index] -= 6
                start = datetime(2025, 1, 1, 22, 0, tzinfo=UTC) + timedelta(days=night_index)
                _insert_night(connection, start, values)
            run_id = analyze(connection)
            features = get_features(connection, run_id)
            anomalies = get_anomalies(connection, run_id)
            for night_index in range(8, 20):
                night_start = features[night_index]["night_start"]
                kinds = {item["kind"] for item in anomalies if item["night_start"] == night_start}
                predicted = bool(
                    kinds
                    & {
                        "personal_odi3",
                        "personal_t90",
                        "personal_spo2_min",
                        "severe_desaturation",
                    }
                )
                labeled = night_index % 2 == 1
                if predicted and labeled:
                    true_positive += 1
                elif predicted:
                    false_positive += 1
                elif labeled:
                    false_negative += 1
                else:
                    true_negative += 1

    assert (true_positive, false_positive, true_negative, false_negative) == (48, 0, 48, 0)
    sensitivity = true_positive / (true_positive + false_negative)
    false_positive_rate = false_positive / (false_positive + true_negative)
    assert sensitivity >= 0.75
    assert false_positive_rate <= 0.25
