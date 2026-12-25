import hashlib
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from smartwatch.db import utc_now

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 256
SESSION_COOKIE = "smartwatch_session"
LOGIN_CSRF_COOKIE = "smartwatch_login_csrf"

_password_hasher = PasswordHasher()
_DUMMY_PASSWORD_HASH = _password_hasher.hash(secrets.token_urlsafe(32))


@dataclass(frozen=True, slots=True)
class User:
    id: int
    username: str
    role: str


@dataclass(frozen=True, slots=True)
class SessionData:
    user: User
    csrf_token: str
    expires_at: str


def hash_password(password: str) -> str:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must contain at least {PASSWORD_MIN_LENGTH} characters")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"Password must contain at most {PASSWORD_MAX_LENGTH} characters")
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if len(password) > PASSWORD_MAX_LENGTH:
        return False
    try:
        return _password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_user(connection: sqlite3.Connection, username: str, password: str, role: str) -> User:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", username):
        raise ValueError("Username must contain 1-64 letters, digits, dots, dashes or underscores")
    if role not in {"admin", "user"}:
        raise ValueError("Role must be admin or user")
    cursor = connection.execute(
        "INSERT INTO users(username, role, password_hash, created_at) VALUES (?, ?, ?, ?)",
        (username, role, hash_password(password), utc_now()),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("Could not create user")
    return User(cursor.lastrowid, username, role)


def authenticate(connection: sqlite3.Connection, username: str, password: str) -> User | None:
    row = connection.execute(
        "SELECT id, username, role, password_hash FROM users WHERE username = ? COLLATE NOCASE",
        (username,),
    ).fetchone()
    if row is None:
        verify_password(_DUMMY_PASSWORD_HASH, password)
        return None
    if not verify_password(row["password_hash"], password):
        return None
    if _password_hasher.check_needs_rehash(row["password_hash"]):
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (_password_hasher.hash(password), row["id"]),
        )
    return User(row["id"], row["username"], row["role"])


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(
    connection: sqlite3.Connection, user_id: int, session_days: int = 7
) -> tuple[str, SessionData]:
    if not 1 <= session_days <= 365:
        raise ValueError("session_days must be between 1 and 365")
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    created_at = datetime.now(UTC)
    expires_at = (created_at + timedelta(days=session_days)).isoformat()
    user_row = connection.execute(
        "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if user_row is None:
        raise ValueError("Unknown user")
    with connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (utc_now(),))
        connection.execute(
            """
            INSERT INTO sessions(token_hash, user_id, csrf_token, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (_token_hash(token), user_id, csrf_token, created_at.isoformat(), expires_at),
        )
    user = User(user_row["id"], user_row["username"], user_row["role"])
    return token, SessionData(user, csrf_token, expires_at)


def get_session(connection: sqlite3.Connection, token: str | None) -> SessionData | None:
    if not token:
        return None
    row = connection.execute(
        """
        SELECT u.id, u.username, u.role, s.csrf_token, s.expires_at
        FROM sessions s JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ? AND s.expires_at > ?
        """,
        (_token_hash(token), utc_now()),
    ).fetchone()
    if row is None:
        return None
    return SessionData(
        User(row["id"], row["username"], row["role"]), row["csrf_token"], row["expires_at"]
    )


def delete_session(connection: sqlite3.Connection, token: str | None) -> None:
    if token:
        connection.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
