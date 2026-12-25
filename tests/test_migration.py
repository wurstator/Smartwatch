import sqlite3
from pathlib import Path

import pytest

from smartwatch.db import connect, init_db


def test_v1_features_are_preserved_during_v2_migration(tmp_path: Path) -> None:
    database_path = tmp_path / "v1.db"
    with sqlite3.connect(database_path) as connection:
        connection.executescript(
            """
            PRAGMA user_version = 1;
            CREATE TABLE analysis_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                method_version TEXT NOT NULL,
                params_json TEXT NOT NULL
            );
            CREATE TABLE night_features (
                night_start TEXT PRIMARY KEY,
                run_id INTEGER NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
                features_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            INSERT INTO analysis_runs VALUES (7, '2025-01-01', '1.0', '{}');
            INSERT INTO night_features VALUES (
                '2025-01-01T22:00:00+00:00', 7, '{"spo2_mean": 96}', '2025-01-02'
            );
            """
        )

    init_db(database_path)
    init_db(database_path)

    with connect(database_path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        row = connection.execute(
            "SELECT run_id, night_start, features_json FROM night_features"
        ).fetchone()
        assert tuple(row) == (7, "2025-01-01T22:00:00+00:00", '{"spo2_mean": 96}')
        primary_key = [
            item["name"]
            for item in connection.execute("PRAGMA table_info(night_features)")
            if item["pk"]
        ]
        assert primary_key == ["run_id", "night_start"]
        assert connection.execute("SELECT version FROM schema_meta").fetchone()[0] == 2


def test_newer_database_schema_is_rejected(tmp_path: Path) -> None:
    database_path = tmp_path / "future.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA user_version = 99")

    with pytest.raises(RuntimeError, match="newer"):
        init_db(database_path)
