import sqlite3
from pathlib import Path

import pytest

from smartwatch.auth import create_user
from smartwatch.db import backup_database, connect


def test_backup_preserves_committed_data(connection: sqlite3.Connection, tmp_path: Path) -> None:
    create_user(connection, "alice", "correct-horse-42", "user")
    connection.commit()
    source = tmp_path / "test.db"
    destination = tmp_path / "backups" / "backup.db"

    backup_database(source, destination)

    with connect(destination) as backup:
        assert backup.execute("SELECT username FROM users").fetchone()[0] == "alice"


def test_backup_cannot_overwrite_source(tmp_path: Path) -> None:
    source = tmp_path / "test.db"
    with pytest.raises(ValueError, match="must differ"):
        backup_database(source, source)
