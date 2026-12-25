import os
import stat
from pathlib import Path

import pytest

from smartwatch.config import Config
from smartwatch.db import backup_database, connect, init_db
from smartwatch.importers import import_bytes

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX permissions required")


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_data_directories_and_database_are_private(tmp_path: Path) -> None:
    config = Config(data_dir=tmp_path / "private")
    config.ensure_directories()
    init_db(config.database_path)

    assert _mode(config.data_dir) == 0o700
    assert _mode(config.raw_dir) == 0o700
    assert _mode(config.database_path) == 0o600


def test_raw_import_and_backup_files_are_private(tmp_path: Path) -> None:
    config = Config(data_dir=tmp_path / "private")
    config.ensure_directories()
    init_db(config.database_path)
    with connect(config.database_path) as connection:
        import_bytes(
            connection,
            "weight.csv",
            b"Date,Weight (kg)\n2025-01-01T08:00:00Z,80 kg\n",
            config.raw_dir,
        )
    raw_file = next(config.raw_dir.iterdir())
    backup = tmp_path / "backups" / "backup.db"
    backup_database(config.database_path, backup)

    assert _mode(raw_file) == 0o600
    assert _mode(backup) == 0o600
    assert _mode(backup.parent) == 0o700


def test_existing_directory_permissions_are_not_changed(tmp_path: Path) -> None:
    parent = tmp_path / "existing"
    parent.mkdir(mode=0o755)
    parent.chmod(0o755)
    database_path = parent / "smartwatch.db"
    init_db(database_path)
    backup_database(database_path, parent / "backup.db")

    assert _mode(parent) == 0o755
    assert _mode(database_path) == 0o600
    assert _mode(parent / "backup.db") == 0o600
