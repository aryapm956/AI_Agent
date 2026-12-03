"""JWT authentication, admin key validation, and short-lived SSE stream ticket security."""

from __future__ import annotations

import hmac
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from app.config import STREAM_TICKET_TTL_SECONDS, get_settings
from app.utils.exceptions import AuthenticationError


@dataclass(frozen=True)
class TokenPayload:
    """Validated JWT claims extracted from an agent bearer token."""

    sub: str
    name: str
    scopes: list[str]
    budget: float
    jti: str
    exp: datetime
    iat: datetime


def create_agent_jwt(
    *,
    agent_id: str,
    name: str,
    scopes: list[str],
    budget_rupees: float,
    expires_at: datetime,
    jti: str | None = None,
) -> tuple[str, str]:
    """Create a signed JWT for an agent and return `(token, jti)`."""
    settings = get_settings()
    token_jti = jti or str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    claims: dict[str, Any] = {
        "sub": agent_id,
        "name": name,
        "scopes": scopes,
        "budget": budget_rupees,
        "exp": int(expires_at.timestamp()),
        "jti": token_jti,
        "iat": int(now.timestamp()),
    }
    encoded = jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, token_jti


def decode_agent_jwt(token: str) -> TokenPayload:
    """Verify JWT signature, expiry, and required claims. Never logs the raw token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "name", "scopes", "budget", "exp", "jti", "iat"]},
        )
    except ExpiredSignatureError as exc:
        raise AuthenticationError("Agent token has expired", error_code="token_expired") from exc
    except InvalidTokenError as exc:
        raise AuthenticationError("Invalid agent token", error_code="invalid_token") from exc

    sub = payload.get("sub")
    jti = payload.get("jti")
    name = payload.get("name")
    scopes = payload.get("scopes")
    budget = payload.get("budget")
    exp_ts = payload.get("exp")
    iat_ts = payload.get("iat")

    if not isinstance(sub, str) or not sub or not isinstance(jti, str) or not jti:
        raise AuthenticationError("Malformed token subject or identifier", error_code="invalid_token")
    if not isinstance(name, str) or not isinstance(scopes, list):
        raise AuthenticationError("Malformed token claims", error_code="invalid_token")

    return TokenPayload(
        sub=sub,
        name=name,
        scopes=[str(s) for s in scopes],
        budget=float(budget),
        jti=jti,
        exp=datetime.fromtimestamp(int(exp_ts), tz=timezone.utc),
        iat=datetime.fromtimestamp(int(iat_ts), tz=timezone.utc),
    )


def verify_admin_api_key(provided_key: str | None) -> None:
    """Validate the owner/admin API key using constant-time comparison."""
    if not provided_key:
        raise AuthenticationError("Admin API key is required", error_code="admin_auth_required")
    expected = get_settings().admin_api_key
    if not hmac.compare_digest(provided_key, expected):
        raise AuthenticationError("Invalid admin API key", error_code="invalid_admin_key")


class StreamTicketStore:
    """In-memory single-use, short-lived ticket registry for EventSource SSE auth."""

    def __init__(self, ttl_seconds: int = STREAM_TICKET_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._tickets: dict[str, float] = {}
        self._lock = threading.Lock()

    def issue(self) -> tuple[str, int]:
        """Issue a new single-use stream ticket."""
        now = time.monotonic()
        ticket = secrets.token_urlsafe(32)
        with self._lock:
            self._prune_locked(now)
            self._tickets[ticket] = now + self._ttl_seconds
        return ticket, self._ttl_seconds

    def consume(self, ticket: str | None) -> bool:
        """Consume a single-use ticket if valid and unexpired."""
        if not ticket:
            return False
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            expires_at = self._tickets.pop(ticket, None)
            if expires_at is None:
                return False
            return expires_at >= now

    def _prune_locked(self, now: float) -> None:
        expired = [key for key, exp in self._tickets.items() if exp < now]
        for key in expired:
            del self._tickets[key]


stream_ticket_store = StreamTicketStore()


def compute_expiry(expires_in_hours: float) -> datetime:
    """Calculate UTC expiry timestamp from hours duration."""
    return datetime.now(timezone.utc) + timedelta(hours=expires_in_hours)
