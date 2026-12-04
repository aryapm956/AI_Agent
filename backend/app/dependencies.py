"""FastAPI authentication and authorization dependencies for agents and admins."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db, utc_now
from app.models import Agent
from app.security import (
    TokenPayload,
    decode_agent_jwt,
    stream_ticket_store,
    verify_admin_api_key,
)
from app.services.audit_service import record_audit_log
from app.utils.exceptions import AuthenticationError, AuthorizationError

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedAgent:
    """Verified agent database record paired with its decoded JWT claims."""

    agent: Agent
    token_payload: TokenPayload


def _infer_action_from_request(request: Request) -> str:
    path = request.url.path
    if path.startswith("/store/buy"):
        return "store:buy"
    if path.startswith("/store/items"):
        return "store:read"
    if path.startswith("/memory"):
        return "memory:write" if request.method in {"PUT", "POST", "DELETE"} else "memory:read"
    return f"{request.method.lower()}:{path}"


def _log_auth_denial(
    db: Session,
    *,
    agent_id: str | None,
    agent_name: str,
    action: str,
    reason: str,
) -> None:
    """Persist and publish an audit entry for denied auth/authz attempts."""
    audit_event = record_audit_log(
        db,
        agent_id=agent_id,
        agent_name=agent_name,
        action=action,
        amount_paise=None,
        result="denied",
        reason=reason,
    )
    db.commit()
    audit_event.publish()


def get_current_agent(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthenticatedAgent:
    """Verify JWT signature, expiry, DB existence, revocation, and token JTI."""
    action = _infer_action_from_request(request)

    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        _log_auth_denial(
            db,
            agent_id=None,
            agent_name="Unknown",
            action=action,
            reason="Missing Bearer token",
        )
        raise AuthenticationError("Bearer token is required", error_code="missing_token")

    try:
        token_payload = decode_agent_jwt(credentials.credentials)
    except AuthenticationError as exc:
        _log_auth_denial(
            db,
            agent_id=None,
            agent_name="Unknown",
            action=action,
            reason=exc.message,
        )
        raise

    agent = db.scalar(select(Agent).where(Agent.id == token_payload.sub))
    if agent is None:
        _log_auth_denial(
            db,
            agent_id=None,
            agent_name=token_payload.name,
            action=action,
            reason="Agent not found in database",
        )
        raise AuthenticationError("Agent does not exist", error_code="agent_not_found")

    if agent.token_jti != token_payload.jti:
        _log_auth_denial(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action=action,
            reason="Token JTI does not match active agent session",
        )
        raise AuthenticationError("Token is no longer valid", error_code="token_invalidated")

    if agent.revoked:
        _log_auth_denial(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action=action,
            reason="Agent has been revoked",
        )
        raise AuthenticationError("Agent has been revoked", error_code="agent_revoked")

    if agent.expires_at <= utc_now():
        _log_auth_denial(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action=action,
            reason="Agent access has expired",
        )
        raise AuthenticationError("Agent access has expired", error_code="agent_expired")

    return AuthenticatedAgent(agent=agent, token_payload=token_payload)


def require_scope(required_scope: str) -> Callable[..., AuthenticatedAgent]:
    """Dependency factory enforcing that the authenticated agent possesses a scope."""
    return require_any_scope(required_scope)


def require_any_scope(*allowed_scopes: str) -> Callable[..., AuthenticatedAgent]:
    """Dependency factory enforcing that the agent holds at least one of `allowed_scopes`."""

    def _dependency(
        request: Request,
        auth: AuthenticatedAgent = Depends(get_current_agent),
        db: Session = Depends(get_db),
    ) -> AuthenticatedAgent:
        scopes = set(auth.agent.scopes or [])
        if not any(scope in scopes for scope in allowed_scopes):
            action = _infer_action_from_request(request)
            expected = " or ".join(f"'{s}'" for s in allowed_scopes)
            reason = f"Insufficient scope: requires {expected}"
            _log_auth_denial(
                db,
                agent_id=auth.agent.id,
                agent_name=auth.agent.name,
                action=action,
                reason=reason,
            )
            raise AuthorizationError(reason, error_code="insufficient_scope")
        return auth

    return _dependency


def require_admin(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Protect owner/dashboard routes with the configured ADMIN_API_KEY."""
    verify_admin_api_key(x_admin_key)


def require_admin_or_stream_ticket(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    ticket: str | None = Query(default=None, description="Short-lived single-use SSE stream ticket"),
) -> None:
    """Authenticate SSE stream via single-use ticket (for EventSource) or X-Admin-Key header."""
    if ticket is not None:
        if stream_ticket_store.consume(ticket):
            return
        raise AuthenticationError(
            "Invalid or expired audit stream ticket",
            error_code="invalid_stream_ticket",
        )
    verify_admin_api_key(x_admin_key)
