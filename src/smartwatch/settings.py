import sqlite3
from collections.abc import Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from smartwatch.analysis import AnalysisParams
from smartwatch.config import Config

DEFAULTS = {
    "min_coverage": "0.5",
    "robust_z_threshold": "3.5",
    "severe_spo2_threshold": "88",
    "severe_duration_seconds": "300",
}


def get_settings(connection: sqlite3.Connection, config: Config) -> dict[str, str]:
    settings = {
        "timezone": config.timezone,
        "latitude": str(config.latitude),
        "longitude": str(config.longitude),
        **DEFAULTS,
    }
    rows = connection.execute("SELECT key, value FROM app_settings").fetchall()
    settings.update({row["key"]: row["value"] for row in rows})
    return settings


def _number(form: Mapping[str, object], key: str, minimum: float, maximum: float) -> str:
    value = form.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Missing setting: {key}")
    try:
        parsed = float(value)
    except ValueError as error:
        raise ValueError(f"{key} must be numeric") from error
    if not minimum <= parsed <= maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}")
    return str(parsed)


def validate_settings(form: Mapping[str, object]) -> dict[str, str]:
    timezone = form.get("timezone")
    if not isinstance(timezone, str):
        raise ValueError("Missing timezone")
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError("Unknown timezone") from error
    return {
        "timezone": timezone,
        "latitude": _number(form, "latitude", -90, 90),
        "longitude": _number(form, "longitude", -180, 180),
        "min_coverage": _number(form, "min_coverage", 0, 1),
        "robust_z_threshold": _number(form, "robust_z_threshold", 0.1, 20),
        "severe_spo2_threshold": _number(form, "severe_spo2_threshold", 50, 100),
        "severe_duration_seconds": _number(form, "severe_duration_seconds", 0, 86400),
    }


def save_settings(connection: sqlite3.Connection, values: Mapping[str, str]) -> None:
    with connection:
        for key, value in values.items():
            connection.execute(
                """
                INSERT INTO app_settings(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (key, value),
            )


def analysis_params(connection: sqlite3.Connection, config: Config) -> AnalysisParams:
    settings = get_settings(connection, config)
    return AnalysisParams(
        min_coverage=float(settings["min_coverage"]),
        robust_z_threshold=float(settings["robust_z_threshold"]),
        severe_spo2_threshold=float(settings["severe_spo2_threshold"]),
        severe_duration_seconds=float(settings["severe_duration_seconds"]),
    )
