import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf_token TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS import_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256 TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    status TEXT NOT NULL,
    files_imported INTEGER NOT NULL,
    samples_imported INTEGER NOT NULL,
    nights_imported INTEGER NOT NULL,
    message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    metric TEXT NOT NULL,
    start_ts TEXT NOT NULL,
    end_ts TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    source_file TEXT NOT NULL,
    dedup_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_samples_metric_start ON samples(metric, start_ts);
CREATE TABLE IF NOT EXISTS sleep_nights (
    start_ts TEXT PRIMARY KEY,
    end_ts TEXT NOT NULL,
    light_s REAL,
    deep_s REAL,
    rem_s REAL,
    awake_s REAL,
    wakeups REAL,
    duration_to_sleep_s REAL,
    duration_to_wakeup_s REAL,
    snoring_s REAL,
    snoring_episodes REAL,
    hr_avg REAL,
    hr_min REAL,
    hr_max REAL,
    night_events TEXT,
    source_file TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_logs (
    log_date TEXT PRIMARY KEY,
    sport_done INTEGER NOT NULL DEFAULT 0,
    sport_type TEXT NOT NULL DEFAULT '',
    sport_duration_min REAL,
    sport_reps INTEGER,
    swimming_done INTEGER NOT NULL DEFAULT 0,
    swimming_duration_min REAL,
    meals_text TEXT NOT NULL DEFAULT '',
    alcohol INTEGER NOT NULL DEFAULT 0,
    late_meal INTEGER NOT NULL DEFAULT 0,
    medication_text TEXT NOT NULL DEFAULT '',
    weight_kg REAL,
    mask_used INTEGER NOT NULL DEFAULT 0,
    mask_hours REAL,
    mask_discomfort TEXT NOT NULL DEFAULT '',
    sleep_quality INTEGER CHECK (sleep_quality BETWEEN 1 AND 5),
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS weather_hourly (
    timestamp TEXT PRIMARY KEY,
    temperature_c REAL,
    humidity_pct REAL,
    precipitation_mm REAL,
    pressure_hpa REAL,
    source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    method_version TEXT NOT NULL,
    params_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS night_features (
    run_id INTEGER NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    night_start TEXT NOT NULL,
    features_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(run_id, night_start)
);
CREATE TABLE IF NOT EXISTS anomalies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    night_start TEXT NOT NULL,
    kind TEXT NOT NULL,
    severity TEXT NOT NULL,
    score REAL,
    message TEXT NOT NULL,
    details_json TEXT NOT NULL,
    UNIQUE(run_id, night_start, kind)
);
CREATE INDEX IF NOT EXISTS idx_anomalies_run ON anomalies(run_id);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def connect(database_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database_path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def init_db(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with connect(database_path) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            msg = f"Database schema {version} is newer than supported {SCHEMA_VERSION}"
            raise RuntimeError(msg)
        has_v1_features = (
            version == 1
            and connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'night_features'"
            ).fetchone()
        )
        statements = ["BEGIN IMMEDIATE;"]
        if has_v1_features:
            statements.append("ALTER TABLE night_features RENAME TO night_features_v1;")
        statements.append(SCHEMA)
        if has_v1_features:
            statements.append(
                """
                INSERT INTO night_features(run_id, night_start, features_json, created_at)
                SELECT run_id, night_start, features_json, created_at FROM night_features_v1;
                DROP TABLE night_features_v1;
                """
            )
        statements.extend(
            (
                f"PRAGMA user_version = {SCHEMA_VERSION};",
                "DELETE FROM schema_meta;",
            )
        )
        try:
            connection.executescript("\n".join(statements))
            connection.execute("INSERT INTO schema_meta(version) VALUES (?)", (SCHEMA_VERSION,))
        except Exception:
            connection.rollback()
            raise
    if os.name == "posix":
        database_path.chmod(0o600)


def backup_database(database_path: Path, destination: Path) -> None:
    if database_path.resolve() == destination.resolve():
        raise ValueError("Backup destination must differ from the source database")
    destination_parent_existed = destination.parent.exists()
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix" and not destination_parent_existed:
        destination.parent.chmod(0o700)
    with connect(database_path) as source, sqlite3.connect(destination) as target:
        source.backup(target)
    if os.name == "posix":
        destination.chmod(0o600)
