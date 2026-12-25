import io
import sqlite3
import zipfile
from pathlib import Path

import pytest

from smartwatch.analysis import analyze, get_features
from smartwatch.importers import ImportValidationError, import_bytes, import_file
from smartwatch.synthetic import generate_synthetic_archive


def test_non_finite_raw_values_are_rejected(connection: sqlite3.Connection, tmp_path: Path) -> None:
    content = b'start,duration,value\n2025-01-01T22:00:00Z,"[60]","[NaN]"\n'

    with pytest.raises(ImportValidationError, match="finite"):
        import_bytes(connection, "raw_spo2_auto_spo2.csv", content, tmp_path / "raw")


def test_invalid_sleep_interval_is_rejected(connection: sqlite3.Connection, tmp_path: Path) -> None:
    content = b"from,to,light (s)\n2025-01-02T08:00:00Z,2025-01-01T08:00:00Z,3600\n"

    with pytest.raises(ImportValidationError, match="after"):
        import_bytes(connection, "sleep.csv", content, tmp_path / "raw")


def test_numeric_field_rejects_embedded_number(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    content = b"Date,Weight (kg)\n2025-01-01T08:00:00Z,abc80kg\n"

    with pytest.raises(ImportValidationError, match="numeric"):
        import_bytes(connection, "weight.csv", content, tmp_path / "raw")


def test_zip_member_size_limit_is_enforced(
    connection: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("smartwatch.importers.MAX_MEMBER_BYTES", 1024, raising=False)
    raw = b'start,duration,value\n2025-01-01T22:00:00Z,"[60]","[96]"\n' + b" " * 2048
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("raw_spo2_auto_spo2.csv", raw)

    with pytest.raises(ImportValidationError, match="large"):
        import_bytes(connection, "archive.zip", buffer.getvalue(), tmp_path / "raw")


def test_overlapping_archives_deduplicate_samples(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    raw = b'start,duration,value\n2025-01-01T22:00:00Z,"[60]","[96]"\n'
    for name, extra in (("first.zip", b"first"), ("second.zip", b"second")):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("raw_spo2_auto_spo2.csv", raw)
            archive.writestr("unsupported.txt", extra)
        import_bytes(connection, name, buffer.getvalue(), tmp_path / "raw")

    assert connection.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 2


def test_previous_analysis_runs_remain_available(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    archive = generate_synthetic_archive(tmp_path / "history.zip", nights=1, scenario="normal")
    import_file(connection, archive, tmp_path / "raw")
    first_run = analyze(connection)
    first_mean = get_features(connection, first_run)[0]["spo2_mean"]
    connection.execute("UPDATE samples SET value = 90 WHERE metric LIKE '%spo2%'")

    second_run = analyze(connection)

    assert get_features(connection, first_run)[0]["spo2_mean"] == first_mean
    assert get_features(connection, second_run)[0]["spo2_mean"] == 90
    assert connection.execute("SELECT COUNT(*) FROM night_features").fetchone()[0] == 2


def test_heart_rate_artifacts_are_excluded(connection: sqlite3.Connection, tmp_path: Path) -> None:
    archive = generate_synthetic_archive(tmp_path / "hr.zip", nights=1, scenario="normal")
    import_file(connection, archive, tmp_path / "raw")
    connection.execute(
        """
        UPDATE samples SET value = -500
        WHERE metric LIKE '%hr%' AND id = (SELECT MIN(id) FROM samples WHERE metric LIKE '%hr%')
        """
    )

    run_id = analyze(connection)
    feature = get_features(connection, run_id)[0]

    assert float(feature["hr_min"]) >= 20
    assert float(feature["hr_max"]) <= 250


def test_invalid_summary_heart_rate_is_not_used_as_fallback(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    archive = generate_synthetic_archive(tmp_path / "summary-hr.zip", nights=1, scenario="normal")
    import_file(connection, archive, tmp_path / "raw")
    connection.execute("DELETE FROM samples WHERE metric LIKE '%hr%'")
    connection.execute("UPDATE sleep_nights SET hr_avg = 60, hr_min = -500, hr_max = 500")

    run_id = analyze(connection)
    feature = get_features(connection, run_id)[0]

    assert feature["hr_avg"] == 60
    assert feature["hr_min"] is None
    assert feature["hr_max"] is None


def test_zip_total_size_and_member_count_limits(
    connection: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("smartwatch.importers.MAX_UNCOMPRESSED_BYTES", 1024)
    monkeypatch.setattr("smartwatch.importers.MAX_ARCHIVE_MEMBERS", 1)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("first.csv", b"x" * 700)
        archive.writestr("second.csv", b"y" * 700)

    with pytest.raises(ImportValidationError, match="too many"):
        import_bytes(connection, "members.zip", buffer.getvalue(), tmp_path / "raw")

    monkeypatch.setattr("smartwatch.importers.MAX_ARCHIVE_MEMBERS", 2)
    with pytest.raises(ImportValidationError, match="large"):
        import_bytes(connection, "total.zip", buffer.getvalue(), tmp_path / "raw")


def test_zip_member_paths_cannot_escape_raw_directory(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "../../raw_spo2_auto_spo2.csv",
            b'start,duration,value\n2025-01-01T22:00:00Z,"[60]","[96]"\n',
        )
    raw_dir = tmp_path / "private" / "raw"

    import_bytes(connection, "traversal.zip", buffer.getvalue(), raw_dir)

    assert [path.parent for path in raw_dir.iterdir()] == [raw_dir]
    assert not (tmp_path / "raw_spo2_auto_spo2.csv").exists()
