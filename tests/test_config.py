from pathlib import Path

import pytest

from smartwatch.config import Config


def test_invalid_timezone_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="timezone"):
        Config(data_dir=tmp_path, timezone="Mars/Olympus")


def test_invalid_coordinates_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="latitude"):
        Config(data_dir=tmp_path, latitude=91)
    with pytest.raises(ValueError, match="longitude"):
        Config(data_dir=tmp_path, longitude=float("nan"))


def test_invalid_session_duration_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="session_days"):
        Config(data_dir=tmp_path, session_days=0)


def test_cookie_secure_environment_value_must_be_explicit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTWATCH_COOKIE_SECURE", "perhaps")
    with pytest.raises(ValueError, match="SMARTWATCH_COOKIE_SECURE"):
        Config.from_env()
