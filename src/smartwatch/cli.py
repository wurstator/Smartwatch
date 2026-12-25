import argparse
import getpass
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx
import uvicorn

from smartwatch.analysis import analyze, get_anomalies, get_features
from smartwatch.auth import create_user
from smartwatch.config import Config
from smartwatch.db import backup_database, connect, init_db
from smartwatch.importers import import_file
from smartwatch.settings import analysis_params, get_settings
from smartwatch.stats import analyze_interventions
from smartwatch.synthetic import generate_synthetic_archive
from smartwatch.weather import sync_weather
from smartwatch.web import create_app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="smartwatch")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init-db", help="Initialize the SQLite database")
    import_parser = subparsers.add_parser("import", help="Import a Withings ZIP or CSV file")
    import_parser.add_argument("path", type=Path)
    subparsers.add_parser("analyze", help="Analyze all imported nights")
    subparsers.add_parser("stats", help="Print exploratory intervention statistics")
    backup_parser = subparsers.add_parser("backup", help="Create a consistent SQLite backup")
    backup_parser.add_argument("--output", type=Path)
    weather_parser = subparsers.add_parser("weather-sync", help="Sync Open-Meteo weather")
    weather_parser.add_argument("--days", type=int, default=30)
    user_parser = subparsers.add_parser("create-user", help="Create an admin or user account")
    user_parser.add_argument("--username", required=True)
    user_parser.add_argument("--role", choices=("admin", "user"), default="user")
    serve_parser = subparsers.add_parser("serve", help="Run the loopback web server")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    synthetic_parser = subparsers.add_parser(
        "generate-synthetic", help="Generate a synthetic Withings archive"
    )
    synthetic_parser.add_argument("output", type=Path)
    synthetic_parser.add_argument("--nights", type=int, default=14)
    synthetic_parser.add_argument(
        "--scenario",
        choices=("normal", "desaturation", "artifacts", "missing", "mixed"),
        default="mixed",
    )
    synthetic_parser.add_argument("--seed", type=int, default=42)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = Config.from_env()
    config.ensure_directories()
    init_db(config.database_path)

    if args.command == "init-db":
        print(f"Initialized {config.database_path}")
    elif args.command == "generate-synthetic":
        output = generate_synthetic_archive(
            args.output, nights=args.nights, scenario=args.scenario, seed=args.seed
        )
        print(f"Generated {output}")
    elif args.command == "create-user":
        password = getpass.getpass("Password (at least 12 characters): ")
        if password != getpass.getpass("Confirm password: "):
            print("Passwords do not match")
            return 1
        with connect(config.database_path) as connection:
            user = create_user(connection, args.username, password, args.role)
        print(f"Created {user.role} user {user.username}")
    elif args.command == "serve":
        uvicorn.run(create_app(config), host=args.host, port=args.port)
    elif args.command == "backup":
        filename = datetime.now(UTC).strftime("smartwatch-%Y%m%dT%H%M%SZ.db")
        destination = args.output or config.data_dir / "backups" / filename
        backup_database(config.database_path, destination)
        print(f"Created backup {destination}")
    elif args.command == "stats":
        with connect(config.database_path) as connection:
            report = analyze_interventions(connection, config)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.command == "weather-sync":
        with (
            connect(config.database_path) as connection,
            httpx.Client(timeout=30, follow_redirects=True) as client,
        ):
            count = sync_weather(connection, config, client, days=args.days)
        print(f"Synchronized {count} hourly weather records")
    elif args.command == "analyze":
        with connect(config.database_path) as connection:
            run_id = analyze(connection, analysis_params(connection, config))
            features = get_features(connection, run_id)
            anomalies = get_anomalies(connection, run_id)
        print(f"Analysis run {run_id}: {len(features)} nights, {len(anomalies)} alerts")
    elif args.command == "import":
        with connect(config.database_path) as connection:
            timezone = get_settings(connection, config)["timezone"]
            result = import_file(connection, args.path, config.raw_dir, timezone)
        if result.skipped:
            print(f"Skipped {args.path}: archive already imported")
        else:
            print(
                f"Imported {result.files_imported} files, {result.nights_imported} nights, "
                f"{result.samples_imported} samples"
            )
            for warning in result.warnings:
                print(f"Warning: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
