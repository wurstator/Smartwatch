import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from smartwatch.auth import (
    authenticate,
    create_session,
    create_user,
    delete_session,
    get_session,
    hash_password,
    verify_password,
)


def test_password_and_authentication(connection: sqlite3.Connection) -> None:
    password_hash = hash_password("correct-horse-42")
    assert password_hash != "correct-horse-42"
    assert verify_password(password_hash, "correct-horse-42")
    assert not verify_password(password_hash, "wrong-password")

    create_user(connection, "alice", "correct-horse-42", "user")
    assert authenticate(connection, "ALICE", "correct-horse-42") is not None
    assert authenticate(connection, "alice", "wrong-password") is None


def test_password_policy(connection: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="at least 12"):
        create_user(connection, "alice", "short", "user")


def test_password_max_length_is_enforced() -> None:
    with pytest.raises(ValueError, match="at most 256"):
        hash_password("x" * 257)


def test_unknown_user_performs_dummy_verification(
    connection: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = False

    def fake_verify(password_hash: str, password: str) -> bool:
        nonlocal called
        called = True
        return False

    monkeypatch.setattr("smartwatch.auth.verify_password", fake_verify)
    assert authenticate(connection, "missing", "correct-horse-42") is None
    assert called is True


def test_session_token_is_hashed_and_can_be_deleted(connection: sqlite3.Connection) -> None:
    user = create_user(connection, "alice", "correct-horse-42", "user")
    token, session = create_session(connection, user.id)

    assert session.user.username == "alice"
    assert get_session(connection, token) == session
    assert get_session(connection, "tampered") is None
    stored = connection.execute("SELECT token_hash FROM sessions").fetchone()[0]
    assert stored != token

    delete_session(connection, token)
    assert get_session(connection, token) is None


def test_expired_session_is_rejected(connection: sqlite3.Connection) -> None:
    user = create_user(connection, "alice", "correct-horse-42", "user")
    token, _ = create_session(connection, user.id)
    expired = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    connection.execute("UPDATE sessions SET expires_at = ?", (expired,))

    assert get_session(connection, token) is None
