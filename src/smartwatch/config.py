import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Config:
    data_dir: Path = Path("var")
    timezone: str = "Europe/Paris"
    latitude: float = 48.8566
    longitude: float = 2.3522
    cookie_secure: bool = False
    session_days: int = 7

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
            cookie_secure=os.environ.get("SMARTWATCH_COOKIE_SECURE", "false").lower()
            in {"1", "true", "yes"},
            session_days=int(os.environ.get("SMARTWATCH_SESSION_DAYS", "7")),
        )

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
