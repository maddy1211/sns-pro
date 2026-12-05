"""Centralized configuration loader for SENTINEL X."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Application settings loaded strictly from environment variables."""

    port: int
    host: str
    debug: bool
    gemini_api_key: str | None
    gemini_model: str
    firebase_credentials_path: str | None
    data_dir: Path
    history_limit: int

    @property
    def has_gemini_key(self) -> bool:
        if not self.gemini_api_key:
            return False
        lowered = self.gemini_api_key.strip().lower()
        return bool(lowered) and not lowered.startswith("your_") and lowered != "changeme"


def load_settings() -> Settings:
    """Build immutable Settings instance from the current environment."""
    data_dir = Path(os.getenv("SENTINEL_DATA_DIR", str(BASE_DIR / "data")))
    data_dir.mkdir(parents=True, exist_ok=True)

    return Settings(
        port=int(os.getenv("PORT", "8080")),
        host=os.getenv("HOST", "0.0.0.0"),
        debug=os.getenv("FLASK_DEBUG", "false").strip().lower() in {"1", "true", "yes"},
        gemini_api_key=os.getenv("GEMINI_API_KEY"),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        firebase_credentials_path=os.getenv("FIREBASE_CREDENTIALS_PATH"),
        data_dir=data_dir,
        history_limit=int(os.getenv("TELEMETRY_HISTORY_LIMIT", "120")),
    )
