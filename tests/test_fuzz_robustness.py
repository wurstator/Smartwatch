import random
import sqlite3
from pathlib import Path

import pytest

from smartwatch.analysis import analyze, get_features
from smartwatch.db import utc_now
from smartwatch.importers import ImportValidationError, import_bytes


def test_oversized_csv_field_is_a_validation_error(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    content = b"Date,Weight (kg)\n2025-01-01T08:00:00Z," + b"x" * 140_000 + b"\n"

    with pytest.raises(ImportValidationError, match="CSV"):
        import_bytes(connection, "weight.csv", content, tmp_path / "raw")


def test_deeply_nested_json_is_a_validation_error(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    nested = b"[" * 2000 + b"]" * 2000
    content = b'start,duration,value\n2025-01-01T22:00:00Z,"[60]",' + nested + b"\n"

    with pytest.raises(ImportValidationError, match="array"):
        import_bytes(connection, "raw_spo2_auto_spo2.csv", content, tmp_path / "raw")


def test_random_malformed_csv_only_raises_validation_errors(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    rng = random.Random(20250101)
    alphabet = b'abc012,"[]\n\r\x00\xff'
    for index in range(150):
        content = bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, 512)))
        try:
            import_bytes(connection, f"fuzz-{index}.csv", content, tmp_path / "raw")
        except ImportValidationError:
            continue


def test_analysis_rejects_invalid_night_interval_in_database(
    connection: sqlite3.Connection,
) -> None:
    connection.execute(
        """
        INSERT INTO sleep_nights(start_ts, end_ts, source_file)
        VALUES ('2025-01-02T08:00:00+00:00', '2025-01-01T08:00:00+00:00', 'test')
        """
    )

    with pytest.raises(ValueError, match="after"):
        analyze(connection)


def test_analysis_ignores_non_finite_existing_samples(
    connection: sqlite3.Connection,
) -> None:
    connection.execute(
        """
        INSERT INTO sleep_nights(start_ts, end_ts, source_file)
        VALUES ('2025-01-01T22:00:00+00:00', '2025-01-02T06:00:00+00:00', 'test')
        """
    )
    connection.execute(
        """
        INSERT INTO samples(
            metric, start_ts, end_ts, value, unit, source_file, dedup_key, created_at
        ) VALUES (
            'spo2_auto', '2025-01-01T22:00:00+00:00', '2025-01-01T22:01:00+00:00',
            'Infinity', '%', 'test', 'infinite', ?
        )
        """,
        (utc_now(),),
    )

    run_id = analyze(connection)
    feature = get_features(connection, run_id)[0]

    assert feature["spo2_quality"] == "low"
    assert feature["spo2_invalid_samples"] == 1
