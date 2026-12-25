import sqlite3
from pathlib import Path

import pytest

from smartwatch.importers import ImportValidationError, import_bytes, import_file
from smartwatch.synthetic import generate_synthetic_archive


def test_synthetic_archive_import_is_idempotent(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    archive = generate_synthetic_archive(tmp_path / "synthetic.zip", nights=3, scenario="normal")

    result = import_file(connection, archive, tmp_path / "raw")

    assert result.files_imported == 6
    assert result.nights_imported == 3
    assert result.samples_imported > 1000
    assert connection.execute("SELECT COUNT(*) FROM sleep_nights").fetchone()[0] == 3
    spo2_count = connection.execute(
        "SELECT COUNT(*) FROM samples WHERE metric LIKE '%spo2%'"
    ).fetchone()[0]
    assert spo2_count == 3 * 8 * 60

    repeated = import_file(connection, archive, tmp_path / "raw")

    assert repeated.skipped is True
    assert (
        connection.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == result.samples_imported
    )


def test_raw_blocks_are_expanded(connection: sqlite3.Connection, tmp_path: Path) -> None:
    content = b'start,duration,value\n2025-01-01T22:00:00+00:00,"[60,120]","[96,95]"\n'

    result = import_bytes(connection, "raw_spo2_auto_spo2.csv", content, tmp_path / "raw", "UTC")

    rows = connection.execute(
        "SELECT start_ts, end_ts, value FROM samples ORDER BY start_ts"
    ).fetchall()
    assert result.samples_imported == 2
    assert rows[0]["value"] == 96
    assert rows[1]["value"] == 95
    assert rows[1]["start_ts"] == "2025-01-01T22:01:00+00:00"
    assert rows[1]["end_ts"] == "2025-01-01T22:03:00+00:00"


def test_mismatched_raw_arrays_are_rejected(connection: sqlite3.Connection, tmp_path: Path) -> None:
    content = b'start,duration,value\n2025-01-01T22:00:00Z,"[60,60]","[96]"\n'

    with pytest.raises(ImportValidationError, match="lengths differ"):
        import_bytes(connection, "raw_spo2_auto_spo2.csv", content, tmp_path / "raw")


def test_naive_timestamps_use_configured_timezone(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    content = b"Date,Weight (kg)\n2025-01-01 08:00:00,80.5\n"

    import_bytes(connection, "weight.csv", content, tmp_path / "raw", "Europe/Paris")

    row = connection.execute("SELECT start_ts, value FROM samples").fetchone()
    assert row["start_ts"] == "2025-01-01T07:00:00+00:00"
    assert row["value"] == 80.5
