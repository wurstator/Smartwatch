import math
import secrets
import sqlite3
from collections.abc import Iterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Annotated, cast
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape
from starlette.datastructures import FormData, UploadFile
from starlette.middleware.base import RequestResponseEndpoint

from smartwatch.analysis import (
    analyze,
    get_anomalies,
    get_features,
    latest_run_id,
)
from smartwatch.auth import (
    LOGIN_CSRF_COOKIE,
    SESSION_COOKIE,
    SessionData,
    authenticate,
    create_session,
    create_user,
    delete_session,
    get_session,
)
from smartwatch.config import Config
from smartwatch.db import connect, init_db
from smartwatch.importers import MAX_IMPORT_BYTES, ImportValidationError, import_bytes
from smartwatch.journal import get_log, save_log, validate_day
from smartwatch.settings import (
    analysis_params,
    get_settings,
    save_settings,
    validate_settings,
)
from smartwatch.stats import analyze_interventions
from smartwatch.weather import WeatherError, sync_weather

PACKAGE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")


class LoginRateLimiter:
    def __init__(self, max_attempts: int = 5, window_seconds: float = 900) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.failures: dict[tuple[str, str], list[float]] = {}

    def allowed(self, key: tuple[str, str]) -> bool:
        now = datetime.now().timestamp()
        recent = [item for item in self.failures.get(key, []) if now - item < self.window_seconds]
        self.failures[key] = recent
        return len(recent) < self.max_attempts

    def record_failure(self, key: tuple[str, str]) -> None:
        self.failures.setdefault(key, []).append(datetime.now().timestamp())

    def reset(self, key: tuple[str, str]) -> None:
        self.failures.pop(key, None)


def get_config(request: Request) -> Config:
    return cast(Config, request.app.state.config)


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    with connect(get_config(request).database_path) as connection:
        yield connection


Db = Annotated[sqlite3.Connection, Depends(get_db)]


def optional_session(request: Request, connection: Db) -> SessionData | None:
    return get_session(connection, request.cookies.get(SESSION_COOKIE))


def require_user(
    session: Annotated[SessionData | None, Depends(optional_session)],
) -> SessionData:
    if session is None:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return session


CurrentSession = Annotated[SessionData, Depends(require_user)]


def require_admin(session: CurrentSession) -> SessionData:
    if session.user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    return session


AdminSession = Annotated[SessionData, Depends(require_admin)]


async def validated_form(request: Request, session: SessionData) -> FormData:
    form = await request.form()
    token = form.get("csrf_token")
    if not isinstance(token, str) or not secrets.compare_digest(token, session.csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return form


def render(
    request: Request,
    name: str,
    session: SessionData | None = None,
    status_code: int = 200,
    **context: object,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name=name,
        context={
            "user": session.user if session else None,
            "csrf_token": session.csrf_token if session else "",
            **context,
        },
        status_code=status_code,
    )


def line_chart(values: Sequence[float | None], label: str) -> Markup:
    clean = [value for value in values if value is not None and math.isfinite(value)]
    if len(clean) < 2:
        return Markup('<p class="muted">Pas assez de données pour le graphique.</p>')
    if len(clean) > 200:
        indices = [round(index * (len(clean) - 1) / 199) for index in range(200)]
        clean = [clean[index] for index in indices]
    width, height, margin = 760, 230, 30
    minimum, maximum = min(clean), max(clean)
    span = maximum - minimum or 1.0
    points = []
    for index, value in enumerate(clean):
        x = margin + index * (width - 2 * margin) / (len(clean) - 1)
        y = height - margin - (value - minimum) * (height - 2 * margin) / span
        points.append(f"{x:.1f},{y:.1f}")
    svg = (
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(label)}">'
        f'<line x1="{margin}" y1="{height - margin}" x2="{width - margin}" '
        f'y2="{height - margin}" class="axis"/>'
        f'<polyline points="{" ".join(points)}" class="line"/>'
        f'<text x="{margin}" y="18">max {maximum:.2f}</text>'
        f'<text x="{margin}" y="{height - 6}">min {minimum:.2f}</text>'
        "</svg>"
    )
    return Markup(svg)


def _today(config: Config, connection: sqlite3.Connection) -> str:
    settings = get_settings(connection, config)
    return datetime.now(ZoneInfo(settings["timezone"])).date().isoformat()


def _batches(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute("SELECT * FROM import_batches ORDER BY id DESC LIMIT 20").fetchall()


def create_app(config: Config | None = None) -> FastAPI:
    config = config or Config.from_env()
    config.ensure_directories()
    init_db(config.database_path)
    app = FastAPI(title="Smartwatch", docs_url=None, redoc_url=None)
    app.state.config = config
    app.state.login_limiter = LoginRateLimiter()
    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")

    @app.middleware("http")
    async def security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'"
        )
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/login")
    def login_page(request: Request, connection: Db) -> Response:
        if get_session(connection, request.cookies.get(SESSION_COOKIE)):
            return RedirectResponse("/", status_code=303)
        token = secrets.token_urlsafe(24)
        response = render(request, "login.html", login_csrf=token)
        response.set_cookie(
            LOGIN_CSRF_COOKIE,
            token,
            secure=config.cookie_secure,
            httponly=True,
            samesite="lax",
        )
        return response

    @app.post("/login")
    async def login(request: Request, connection: Db) -> Response:
        form = await request.form()
        expected = request.cookies.get(LOGIN_CSRF_COOKIE, "")
        token = form.get("csrf_token")
        if (
            not isinstance(token, str)
            or not expected
            or not secrets.compare_digest(token, expected)
        ):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
        username = str(form.get("username", ""))
        password = str(form.get("password", ""))
        client = request.client.host if request.client else "unknown"
        key = (client, username.lower())
        limiter = cast(LoginRateLimiter, request.app.state.login_limiter)
        if not limiter.allowed(key):
            raise HTTPException(status_code=429, detail="Too many login attempts")
        user = authenticate(connection, username, password)
        if user is None:
            limiter.record_failure(key)
            return render(
                request,
                "login.html",
                login_csrf=expected,
                error="Identifiant ou mot de passe incorrect.",
                status_code=401,
            )
        limiter.reset(key)
        session_token, _ = create_session(connection, user.id, config.session_days)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            SESSION_COOKIE,
            session_token,
            max_age=config.session_days * 86400,
            secure=config.cookie_secure,
            httponly=True,
            samesite="lax",
            path="/",
        )
        response.delete_cookie(LOGIN_CSRF_COOKIE)
        return response

    @app.post("/logout")
    async def logout(request: Request, connection: Db, session: CurrentSession) -> Response:
        await validated_form(request, session)
        delete_session(connection, request.cookies.get(SESSION_COOKIE))
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(SESSION_COOKIE)
        return response

    @app.get("/")
    def dashboard(request: Request, connection: Db, session: CurrentSession) -> Response:
        features = get_features(connection)
        anomalies = get_anomalies(connection)
        logs = connection.execute(
            "SELECT * FROM daily_logs ORDER BY log_date DESC LIMIT 7"
        ).fetchall()
        odi_values = [
            float(feature["odi3"])
            for feature in features[-14:]
            if isinstance(feature.get("odi3"), int | float)
        ]
        return render(
            request,
            "dashboard.html",
            session,
            features=list(reversed(features[-10:])),
            anomalies=anomalies[:20],
            logs=logs,
            run_id=latest_run_id(connection),
            odi_chart=line_chart(odi_values, "ODI 3 % des dernières nuits"),
            today=_today(config, connection),
        )

    @app.get("/nights")
    def nights(request: Request, connection: Db, session: CurrentSession) -> Response:
        return render(
            request,
            "nights.html",
            session,
            features=list(reversed(get_features(connection))),
            run_id=latest_run_id(connection),
        )

    @app.get("/nights/{night_start}")
    def night_detail(
        night_start: str, request: Request, connection: Db, session: CurrentSession
    ) -> Response:
        night = connection.execute(
            "SELECT * FROM sleep_nights WHERE start_ts = ?", (night_start,)
        ).fetchone()
        if night is None:
            raise HTTPException(status_code=404, detail="Night not found")
        feature = next(
            (item for item in get_features(connection) if item["night_start"] == night_start),
            None,
        )
        if feature is None:
            raise HTTPException(status_code=404, detail="Run analysis first")
        samples = connection.execute(
            """
            SELECT start_ts, end_ts, value, unit FROM samples
            WHERE metric LIKE '%spo2%' AND start_ts >= ? AND start_ts < ?
            ORDER BY start_ts LIMIT 10000
            """,
            (night_start, night["end_ts"]),
        ).fetchall()
        anomalies = [
            item for item in get_anomalies(connection) if item["night_start"] == night_start
        ]
        values = [float(sample["value"]) for sample in samples if 50 <= sample["value"] <= 100]
        return render(
            request,
            "night_detail.html",
            session,
            night=night,
            feature=feature,
            samples=samples[:500],
            anomalies=anomalies,
            spo2_chart=line_chart(values, "SpO₂ pendant la nuit"),
        )

    @app.get("/journal")
    def journal_page(
        request: Request,
        connection: Db,
        session: CurrentSession,
        day: str | None = None,
        saved: bool = False,
    ) -> Response:
        try:
            selected_day = validate_day(day or _today(config, connection))
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Invalid date") from error
        return render(
            request,
            "journal.html",
            session,
            log=get_log(connection, selected_day),
            saved=saved,
        )

    @app.post("/journal")
    async def journal_save(request: Request, connection: Db, session: CurrentSession) -> Response:
        form = await validated_form(request, session)
        day = str(form.get("day", ""))
        try:
            save_log(connection, day, form)
        except ValueError as error:
            return render(
                request,
                "journal.html",
                session,
                log=get_log(connection, _today(config, connection)),
                error=str(error),
                status_code=400,
            )
        return RedirectResponse(f"/journal?day={day}&saved=true", status_code=303)

    @app.get("/import")
    def import_page(request: Request, connection: Db, session: AdminSession) -> Response:
        return render(request, "import.html", session, batches=_batches(connection))

    @app.post("/import")
    async def import_upload(request: Request, connection: Db, session: AdminSession) -> Response:
        form = await validated_form(request, session)
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise HTTPException(status_code=400, detail="CSV or ZIP file required")
        content = await upload.read(MAX_IMPORT_BYTES + 1)
        filename = Path(upload.filename or "upload.csv").name
        try:
            result = import_bytes(
                connection,
                filename,
                content,
                config.raw_dir,
                get_settings(connection, config)["timezone"],
            )
        except ImportValidationError as error:
            return render(
                request,
                "import.html",
                session,
                batches=_batches(connection),
                error=str(error),
                status_code=400,
            )
        return render(request, "import.html", session, batches=_batches(connection), result=result)

    @app.post("/analyze")
    async def run_analysis(request: Request, connection: Db, session: CurrentSession) -> Response:
        await validated_form(request, session)
        try:
            run_id = analyze(connection, analysis_params(connection, config))
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return RedirectResponse(f"/?analyzed={run_id}", status_code=303)

    @app.get("/stats")
    def stats_page(request: Request, connection: Db, session: CurrentSession) -> Response:
        return render(
            request,
            "stats.html",
            session,
            report=analyze_interventions(connection, config),
        )

    @app.get("/weather")
    def weather_page(request: Request, connection: Db, session: AdminSession) -> Response:
        summary = connection.execute(
            """
            SELECT COUNT(*) AS count, MIN(timestamp) AS first, MAX(timestamp) AS last
            FROM weather_hourly
            """
        ).fetchone()
        return render(
            request,
            "weather.html",
            session,
            summary=summary,
            settings=get_settings(connection, config),
        )

    @app.post("/weather/sync")
    async def weather_sync(request: Request, connection: Db, session: AdminSession) -> Response:
        form = await validated_form(request, session)
        try:
            days = int(str(form.get("days", "30")))
            with httpx.Client(timeout=30, follow_redirects=True) as client:
                count = sync_weather(connection, config, client, days=days)
        except (ValueError, WeatherError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return RedirectResponse(f"/weather?synced={count}", status_code=303)

    @app.get("/admin")
    def admin_page(request: Request, connection: Db, session: AdminSession) -> Response:
        users = connection.execute(
            "SELECT id, username, role, created_at FROM users ORDER BY username"
        ).fetchall()
        return render(
            request,
            "admin.html",
            session,
            settings=get_settings(connection, config),
            users=users,
        )

    @app.post("/admin/settings")
    async def admin_settings(request: Request, connection: Db, session: AdminSession) -> Response:
        form = await validated_form(request, session)
        try:
            values = validate_settings(form)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        save_settings(connection, values)
        return RedirectResponse("/admin?saved=true", status_code=303)

    @app.post("/admin/users")
    async def admin_create_user(
        request: Request, connection: Db, session: AdminSession
    ) -> Response:
        form = await validated_form(request, session)
        try:
            create_user(
                connection,
                str(form.get("username", "")),
                str(form.get("password", "")),
                str(form.get("role", "user")),
            )
        except (ValueError, sqlite3.IntegrityError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return RedirectResponse("/admin?user_created=true", status_code=303)

    return app
