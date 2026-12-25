import math
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be an explicit boolean")


@dataclass(frozen=True, slots=True)
class Config:
    data_dir: Path = Path("var")
    timezone: str = "Europe/Paris"
    latitude: float = 48.8566
    longitude: float = 2.3522
    cookie_secure: bool = False
    session_days: int = 7

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError(f"Invalid timezone: {self.timezone}") from error
        if not math.isfinite(self.latitude) or not -90 <= self.latitude <= 90:
            raise ValueError("latitude must be between -90 and 90")
        if not math.isfinite(self.longitude) or not -180 <= self.longitude <= 180:
            raise ValueError("longitude must be between -180 and 180")
        if not 1 <= self.session_days <= 365:
            raise ValueError("session_days must be between 1 and 365")

    @property
    def database_path(self) -> Path:
        return self.data_dir / "smartwatch.db"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            data_dir=Path(os.environ.get("SMARTWATCH_DATA_DIR", "var")),
            timezone=os.environ.get("SMARTWATCH_TIMEZONE", "Europe/Paris"),
            latitude=float(os.environ.get("SMARTWATCH_LATITUDE", "48.8566")),
            longitude=float(os.environ.get("SMARTWATCH_LONGITUDE", "2.3522")),
            cookie_secure=_env_bool("SMARTWATCH_COOKIE_SECURE", False),
            session_days=int(os.environ.get("SMARTWATCH_SESSION_DAYS", "7")),
        )

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.raw_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            self.data_dir.chmod(0o700)
            self.raw_dir.chmod(0o700)
