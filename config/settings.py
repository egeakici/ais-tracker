"""Typed application settings loaded from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """Application settings.

    Attributes:
        database_url: PostgreSQL connection URL.
        aisstream_api_key: AISStream.io API key.
        batch_size: Number of records per position batch.
        batch_flush_interval_seconds: Maximum seconds between batch flushes.
        aisstream_open_timeout_seconds: Maximum seconds allowed for websocket handshake.
        voyage_timeout_minutes: Minutes without positions before a voyage is closed.
        log_level: Structlog/Python logging level.
    """

    database_url: str
    aisstream_api_key: str
    batch_size: int = 1000
    batch_flush_interval_seconds: int = 5
    aisstream_open_timeout_seconds: int = 60
    voyage_timeout_minutes: int = 30
    log_level: str = "INFO"


def load_settings() -> Settings:
    """Load settings from `.env` and process environment variables."""

    load_dotenv()
    return Settings(
        database_url=os.getenv("DATABASE_URL", "postgresql://postgres:password@localhost:5432/ais_tracker"),
        aisstream_api_key=os.getenv("AISSTREAM_API_KEY", ""),
        batch_size=int(os.getenv("BATCH_SIZE", "1000")),
        batch_flush_interval_seconds=int(os.getenv("BATCH_FLUSH_INTERVAL_SECONDS", "5")),
        aisstream_open_timeout_seconds=int(os.getenv("AISSTREAM_OPEN_TIMEOUT_SECONDS", "60")),
        voyage_timeout_minutes=int(os.getenv("VOYAGE_TIMEOUT_MINUTES", "30")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )
