import argparse
from collections.abc import Sequence
from pathlib import Path

from smartwatch.analysis import analyze, get_anomalies, get_features
from smartwatch.config import Config
from smartwatch.db import connect, init_db
from smartwatch.importers import import_file
from smartwatch.synthetic import generate_synthetic_archive


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="smartwatch")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init-db", help="Initialize the SQLite database")
    import_parser = subparsers.add_parser("import", help="Import a Withings ZIP or CSV file")
    import_parser.add_argument("path", type=Path)
    subparsers.add_parser("analyze", help="Analyze all imported nights")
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
    elif args.command == "analyze":
        with connect(config.database_path) as connection:
            run_id = analyze(connection)
            features = get_features(connection, run_id)
            anomalies = get_anomalies(connection, run_id)
        print(f"Analysis run {run_id}: {len(features)} nights, {len(anomalies)} alerts")
    elif args.command == "import":
        with connect(config.database_path) as connection:
            result = import_file(connection, args.path, config.raw_dir, config.timezone)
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
