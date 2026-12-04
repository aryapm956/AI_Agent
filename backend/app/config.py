"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_ROOT / ".env")

SUPPORTED_SCOPES: tuple[str, ...] = (
    "shop:read",
    "shop:buy",
    "memory:rw",
    "memory:read",
    "memory:write",
)
DEFAULT_APPROVAL_THRESHOLD_RUPEES: float = 300.0
DEFAULT_APPROVAL_THRESHOLD_PAISE: int = 30_000
SSE_HEARTBEAT_SECONDS: int = 15
STREAM_TICKET_TTL_SECONDS: int = 60


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for AgentPass."""

    database_url: str
    jwt_secret_key: str
    jwt_algorithm: str
    admin_api_key: str
    access_token_expire_minutes: int
    cors_origins: list[str]
    app_name: str = "AgentPass API"
    app_version: str = "1.0.0"


def _parse_cors_origins(raw: str) -> list[str]:
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:5173"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and validate application settings from environment variables."""
    load_dotenv(BACKEND_ROOT / ".env")

    database_url = os.getenv("DATABASE_URL", "sqlite:///./agentpass.db").strip()
    jwt_secret_key = os.getenv("JWT_SECRET_KEY", "").strip()
    jwt_algorithm = os.getenv("JWT_ALGORITHM", "HS256").strip() or "HS256"
    admin_api_key = os.getenv("ADMIN_API_KEY", "").strip()
    expire_raw = os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440").strip()
    cors_raw = os.getenv("CORS_ORIGINS", "http://localhost:5173").strip()

    if not jwt_secret_key:
        raise RuntimeError(
            "JWT_SECRET_KEY is not set. Copy .env.example to .env and configure a strong secret."
        )
    if not admin_api_key:
        raise RuntimeError(
            "ADMIN_API_KEY is not set. Copy .env.example to .env and configure an admin API key."
        )

    try:
        access_token_expire_minutes = int(expire_raw)
    except ValueError as exc:
        raise RuntimeError("ACCESS_TOKEN_EXPIRE_MINUTES must be an integer.") from exc

    if access_token_expire_minutes <= 0:
        raise RuntimeError("ACCESS_TOKEN_EXPIRE_MINUTES must be greater than zero.")

    return Settings(
        database_url=database_url,
        jwt_secret_key=jwt_secret_key,
        jwt_algorithm=jwt_algorithm,
        admin_api_key=admin_api_key,
        access_token_expire_minutes=access_token_expire_minutes,
        cors_origins=_parse_cors_origins(cors_raw),
    )
