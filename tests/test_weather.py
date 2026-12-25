import sqlite3
from datetime import date

import httpx
import pytest

from smartwatch.config import Config
from smartwatch.weather import WeatherError, sync_weather


def _payload(times: list[str], temperature: list[float]) -> dict[str, object]:
    return {
        "hourly": {
            "time": times,
            "temperature_2m": temperature,
            "relative_humidity_2m": [50] * len(times),
            "precipitation": [0] * len(times),
            "pressure_msl": [1015] * len(times),
        }
    }


def test_sync_combines_archive_and_recent(connection: sqlite3.Connection, tmp_path) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/v1/archive":
            return httpx.Response(200, json=_payload(["2025-01-01T00:00"], [10]))
        return httpx.Response(
            200,
            json=_payload(["2025-01-09T00:00", "2025-01-10T00:00"], [20, 21]),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        count = sync_weather(
            connection,
            Config(data_dir=tmp_path, latitude=45, longitude=4),
            client,
            days=10,
            today=date(2025, 1, 10),
        )

    assert count == 3
    assert {request.url.path for request in requests} == {"/v1/archive", "/v1/forecast"}
    rows = connection.execute(
        "SELECT timestamp, temperature_c, source FROM weather_hourly ORDER BY timestamp"
    ).fetchall()
    assert [row["temperature_c"] for row in rows] == [10, 20, 21]
    assert [row["source"] for row in rows] == [
        "open-meteo-archive",
        "open-meteo-forecast",
        "open-meteo-forecast",
    ]


def test_recent_values_update_existing_rows(connection: sqlite3.Connection, tmp_path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_payload(["2025-01-10T00:00"], [22]))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        config = Config(data_dir=tmp_path)
        sync_weather(connection, config, client, days=2, today=date(2025, 1, 10))
        sync_weather(connection, config, client, days=2, today=date(2025, 1, 10))

    assert connection.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0] == 1


def test_open_meteo_error_is_wrapped(connection: sqlite3.Connection, tmp_path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": True, "reason": "bad coordinates"})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(WeatherError, match="bad coordinates"),
    ):
        sync_weather(
            connection,
            Config(data_dir=tmp_path),
            client,
            days=2,
            today=date(2025, 1, 10),
        )
