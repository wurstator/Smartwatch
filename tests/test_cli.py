from pathlib import Path

import pytest

from smartwatch.cli import main
from smartwatch.db import connect


def test_generate_and_import_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTWATCH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SMARTWATCH_TIMEZONE", "UTC")
    archive = tmp_path / "synthetic.zip"

    assert main(["generate-synthetic", str(archive), "--nights", "2", "--scenario", "normal"]) == 0
    assert main(["import", str(archive)]) == 0
    assert main(["import", str(archive)]) == 0
    assert main(["analyze"]) == 0
    assert main(["stats"]) == 0
    backup = tmp_path / "backup.db"
    assert main(["backup", "--output", str(backup)]) == 0

    with connect(tmp_path / "data" / "smartwatch.db") as connection:
        assert connection.execute("SELECT COUNT(*) FROM sleep_nights").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0] == 1
    with connect(backup) as connection:
        assert connection.execute("SELECT COUNT(*) FROM sleep_nights").fetchone()[0] == 2
