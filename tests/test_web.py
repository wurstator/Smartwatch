import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from smartwatch.auth import LOGIN_CSRF_COOKIE, create_user
from smartwatch.config import Config
from smartwatch.db import connect
from smartwatch.journal import get_log
from smartwatch.synthetic import generate_synthetic_archive
from smartwatch.web import create_app, line_chart, templates

PASSWORD = "correct-horse-42"


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    application = create_app(Config(data_dir=tmp_path, timezone="UTC"))
    with connect(tmp_path / "smartwatch.db") as connection:
        create_user(connection, "admin", PASSWORD, "admin")
        create_user(connection, "alice", PASSWORD, "user")
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


def login(client: TestClient, username: str, password: str = PASSWORD) -> None:
    client.get("/login")
    token = client.cookies.get(LOGIN_CSRF_COOKIE)
    response = client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": token},
    )
    assert response.status_code == 303, response.text


def page_csrf(client: TestClient, path: str) -> str:
    response = client.get(path)
    assert response.status_code == 200, response.text
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert match is not None
    return match.group(1)


def test_health_and_authentication_redirect(client: TestClient) -> None:
    health = client.get("/health")
    assert health.json() == {"status": "ok"}
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in health.headers["content-security-policy"]
    response = client.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert client.post("/login", data={"username": "admin"}).status_code == 403


def test_chart_template_escapes_untrusted_label() -> None:
    chart = line_chart([96, 95], '<img src=x onerror="alert(1)">')
    assert chart is not None
    html = templates.get_template("_line_chart.html").render(chart=chart)
    assert "<img" not in html
    assert "&lt;img" in html


def test_user_can_save_journal_but_not_administer(client: TestClient, app: FastAPI) -> None:
    login(client, "alice")
    assert "Tableau de bord" in client.get("/").text
    token = page_csrf(client, "/journal")

    response = client.post(
        "/journal",
        data={
            "csrf_token": token,
            "day": "2025-01-02",
            "sport_done": "on",
            "sport_type": "Pompes",
            "sport_reps": "20",
            "meals_text": "Brocolis",
            "mask_used": "on",
            "mask_hours": "7.5",
            "sleep_quality": "4",
        },
    )

    assert response.status_code == 303, response.text
    config = app.state.config
    with connect(config.database_path) as connection:
        log = get_log(connection, "2025-01-02")
    assert log["sport_reps"] == 20
    assert log["mask_hours"] == 7.5
    assert client.get("/import").status_code == 403
    assert client.get("/weather").status_code == 403
    assert client.get("/admin").status_code == 403


def test_invalid_journal_date_is_a_client_error(client: TestClient) -> None:
    login(client, "alice")
    assert client.get("/journal?day=not-a-date").status_code == 400


def test_journal_requires_csrf(client: TestClient, app: FastAPI) -> None:
    login(client, "alice")
    response = client.post("/journal", data={"day": "2025-01-02", "notes": "test"})
    assert response.status_code == 403
    with connect(app.state.config.database_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM daily_logs").fetchone()[0] == 0


def test_admin_import_analysis_and_settings(
    client: TestClient, app: FastAPI, tmp_path: Path
) -> None:
    login(client, "admin")
    token = page_csrf(client, "/import")
    archive = generate_synthetic_archive(tmp_path / "web.zip", nights=3, scenario="normal")

    response = client.post(
        "/import",
        data={"csrf_token": token},
        files={"file": ("synthetic.zip", archive.read_bytes(), "application/zip")},
    )
    assert response.status_code == 200, response.text
    assert "3 nuits" in response.text

    token = page_csrf(client, "/import")
    response = client.post("/analyze", data={"csrf_token": token})
    assert response.status_code == 303, response.text
    assert response.headers["location"].startswith("/?analyzed=")
    assert "Nuits analysées" in client.get("/nights").text
    dashboard = client.get("/")
    assert "ODI 3" in dashboard.text
    assert "<svg" in dashboard.text
    with connect(app.state.config.database_path) as connection:
        night_start = connection.execute(
            "SELECT start_ts FROM sleep_nights ORDER BY start_ts LIMIT 1"
        ).fetchone()[0]
    detail = client.get(f"/nights/{quote(night_start, safe='')}")
    assert detail.status_code == 200
    assert "<svg" in detail.text
    stats = client.get("/stats")
    assert stats.status_code == 200
    assert "Interventions et tendances" in stats.text

    token = page_csrf(client, "/admin")
    response = client.post(
        "/admin/settings",
        data={
            "csrf_token": token,
            "timezone": "Europe/Paris",
            "latitude": "45.0",
            "longitude": "4.0",
            "min_coverage": "0.6",
            "robust_z_threshold": "3.5",
            "severe_spo2_threshold": "88",
            "severe_duration_seconds": "300",
        },
    )
    assert response.status_code == 303, response.text
    with connect(app.state.config.database_path) as connection:
        settings = dict(connection.execute("SELECT key, value FROM app_settings").fetchall())
    assert settings["timezone"] == "Europe/Paris"
    assert settings["min_coverage"] == "0.6"


def test_admin_can_create_user(client: TestClient, app: FastAPI) -> None:
    login(client, "admin")
    token = page_csrf(client, "/admin")
    response = client.post(
        "/admin/users",
        data={
            "csrf_token": token,
            "username": "newuser",
            "password": "another-long-password",
            "role": "user",
        },
    )
    assert response.status_code == 303, response.text
    with connect(app.state.config.database_path) as connection:
        row = connection.execute(
            "SELECT username, role FROM users WHERE username = 'newuser'"
        ).fetchone()
    assert tuple(row) == ("newuser", "user")


def test_weather_sync_route(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    called: dict[str, Any] = {}

    def fake_sync(*args: Any, **kwargs: Any) -> int:
        called["days"] = kwargs["days"]
        return 7

    monkeypatch.setattr("smartwatch.web.sync_weather", fake_sync)
    login(client, "admin")
    token = page_csrf(client, "/weather")
    response = client.post("/weather/sync", data={"csrf_token": token, "days": "7"})
    assert response.status_code == 303, response.text
    assert response.headers["location"] == "/weather?synced=7"
    assert called["days"] == 7


def test_logout_deletes_session(client: TestClient) -> None:
    login(client, "alice")
    token = page_csrf(client, "/")
    response = client.post("/logout", data={"csrf_token": token})
    assert response.status_code == 303
    assert client.get("/").status_code == 303


def test_sensitive_pages_are_not_cached_and_csp_disables_script(
    client: TestClient,
) -> None:
    login(client, "alice")
    response = client.get("/")
    assert response.headers["cache-control"] == "no-store"
    assert "script-src 'none'" in response.headers["content-security-policy"]


def test_secure_configuration_enables_hsts(tmp_path: Path) -> None:
    application = create_app(Config(data_dir=tmp_path, cookie_secure=True))
    with TestClient(application) as secure_client:
        response = secure_client.get("/login")
    assert response.headers["strict-transport-security"] == "max-age=31536000"
    assert "Secure" in response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=lax" in response.headers["set-cookie"]


def test_login_rate_limit_spans_usernames(client: TestClient) -> None:
    client.get("/login")
    token = client.cookies.get(LOGIN_CSRF_COOKIE)
    for index in range(5):
        response = client.post(
            "/login",
            data={"username": f"user{index}", "password": "wrong", "csrf_token": token},
        )
        assert response.status_code == 401
    response = client.post(
        "/login",
        data={"username": "another", "password": "wrong", "csrf_token": token},
    )
    assert response.status_code == 429


def test_login_rate_limit(client: TestClient) -> None:
    client.get("/login")
    token = client.cookies.get(LOGIN_CSRF_COOKIE)
    for _ in range(5):
        response = client.post(
            "/login",
            data={"username": "nobody", "password": "wrong", "csrf_token": token},
        )
        assert response.status_code == 401
    response = client.post(
        "/login",
        data={"username": "nobody", "password": "wrong", "csrf_token": token},
    )
    assert response.status_code == 429


def test_long_password_login_is_rejected(client: TestClient) -> None:
    client.get("/login")
    token = client.cookies.get(LOGIN_CSRF_COOKIE)
    response = client.post(
        "/login",
        data={"username": "admin", "password": "x" * 257, "csrf_token": token},
    )
    assert response.status_code == 401


def test_malformed_upload_returns_400(client: TestClient) -> None:
    login(client, "admin")
    token = page_csrf(client, "/import")
    content = b"Date,Weight (kg)\n2025-01-01T08:00:00Z," + b"x" * 140_000 + b"\n"
    response = client.post(
        "/import",
        data={"csrf_token": token},
        files={"file": ("weight.csv", content, "text/csv")},
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    ("field", "value"),
    [("weight_kg", "nan"), ("weight_kg", "inf"), ("sleep_quality", "1.5"), ("sport_reps", "-1")],
)
def test_journal_rejects_invalid_numbers(client: TestClient, field: str, value: str) -> None:
    login(client, "alice")
    token = page_csrf(client, "/journal")
    response = client.post(
        "/journal",
        data={"csrf_token": token, "day": "2025-01-02", field: value},
    )
    assert response.status_code == 400


def test_journal_output_is_escaped(client: TestClient) -> None:
    login(client, "alice")
    token = page_csrf(client, "/journal")
    response = client.post(
        "/journal",
        data={
            "csrf_token": token,
            "day": "2025-01-02",
            "notes": "<script>alert(1)</script>",
        },
    )
    assert response.status_code == 303
    page = client.get("/journal?day=2025-01-02")
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page.text
