import sqlite3
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

import httpx

from smartwatch.config import Config
from smartwatch.settings import get_settings

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_FIELDS = "temperature_2m,relative_humidity_2m,precipitation,pressure_msl"


class WeatherError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class WeatherRecord:
    timestamp: datetime
    temperature_c: float | None
    humidity_pct: float | None
    precipitation_mm: float | None
    pressure_hpa: float | None
    source: str = "open-meteo"


def _optional_float(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def _parse_payload(payload: object) -> list[WeatherRecord]:
    if not isinstance(payload, dict):
        raise WeatherError("Invalid Open-Meteo response")
    if payload.get("error"):
        raise WeatherError(str(payload.get("reason", "Open-Meteo error")))
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
        raise WeatherError("Open-Meteo response has no hourly data")
    times = hourly["time"]
    fields = {
        "temperature_c": hourly.get("temperature_2m", []),
        "humidity_pct": hourly.get("relative_humidity_2m", []),
        "precipitation_mm": hourly.get("precipitation", []),
        "pressure_hpa": hourly.get("pressure_msl", []),
    }
    records = []
    for index, timestamp in enumerate(times):
        parsed = datetime.fromisoformat(str(timestamp)).replace(tzinfo=UTC)
        values = {
            key: _optional_float(values[index]) if index < len(values) else None
            for key, values in fields.items()
        }
        if any(value is not None for value in values.values()):
            records.append(
                WeatherRecord(
                    timestamp=parsed,
                    temperature_c=values["temperature_c"],
                    humidity_pct=values["humidity_pct"],
                    precipitation_mm=values["precipitation_mm"],
                    pressure_hpa=values["pressure_hpa"],
                )
            )
    return records


def _get(
    client: httpx.Client, url: str, params: dict[str, str | int | float]
) -> list[WeatherRecord]:
    try:
        response = client.get(url, params=params)
        response.raise_for_status()
        return _parse_payload(response.json())
    except (httpx.HTTPError, ValueError) as error:
        raise WeatherError(f"Open-Meteo request failed: {error}") from error


def fetch_archive(
    client: httpx.Client,
    latitude: float,
    longitude: float,
    start_date: date,
    end_date: date,
) -> list[WeatherRecord]:
    records = _get(
        client,
        ARCHIVE_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "hourly": HOURLY_FIELDS,
            "timezone": "UTC",
        },
    )
    return [replace(record, source="open-meteo-archive") for record in records]


def fetch_recent(
    client: httpx.Client, latitude: float, longitude: float, past_days: int
) -> list[WeatherRecord]:
    records = _get(
        client,
        FORECAST_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "past_days": past_days,
            "forecast_days": 1,
            "hourly": HOURLY_FIELDS,
            "timezone": "UTC",
        },
    )
    return [replace(record, source="open-meteo-forecast") for record in records]


def sync_weather(
    connection: sqlite3.Connection,
    config: Config,
    client: httpx.Client,
    days: int = 30,
    today: date | None = None,
) -> int:
    if not 1 <= days <= 92:
        raise ValueError("days must be between 1 and 92")
    today = today or datetime.now(UTC).date()
    start = today - timedelta(days=days - 1)
    settings = get_settings(connection, config)
    latitude = float(settings["latitude"])
    longitude = float(settings["longitude"])
    records: dict[datetime, WeatherRecord] = {}

    archive_end = min(today, today - timedelta(days=5))
    if start <= archive_end:
        for record in fetch_archive(client, latitude, longitude, start, archive_end):
            records[record.timestamp] = record
    recent_start = max(start, today - timedelta(days=6))
    for record in fetch_recent(client, latitude, longitude, (today - recent_start).days + 1):
        if recent_start <= record.timestamp.date() <= today:
            records[record.timestamp] = record

    with connection:
        for record in records.values():
            connection.execute(
                """
                INSERT INTO weather_hourly(
                    timestamp, temperature_c, humidity_pct, precipitation_mm, pressure_hpa, source
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(timestamp) DO UPDATE SET
                    temperature_c=excluded.temperature_c, humidity_pct=excluded.humidity_pct,
                    precipitation_mm=excluded.precipitation_mm, pressure_hpa=excluded.pressure_hpa,
                    source=excluded.source
                """,
                (
                    record.timestamp.isoformat(),
                    record.temperature_c,
                    record.humidity_pct,
                    record.precipitation_mm,
                    record.pressure_hpa,
                    record.source,
                ),
            )
    return len(records)
