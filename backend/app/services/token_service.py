"""Agent identity creation, listing, and revocation service."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.database import begin_immediate_write, utc_now
from app.models import Agent, AuditLog, Purchase
from app.schemas import (
    AgentCreateRequest,
    AgentCreateResponse,
    AgentDeleteResponse,
    AgentRevokeResponse,
    AgentSummaryResponse,
    paise_to_rupees,
    rupees_to_paise,
)
from app.security import compute_expiry, create_agent_jwt
from app.services.audit_service import record_audit_log
from app.utils.exceptions import ConflictError, NotFoundError


def compute_agent_status(agent: Agent, now: datetime | None = None) -> str:
    """Compute effective agent status from database revocation and expiry state."""
    current = now or utc_now()
    if agent.revoked:
        return "revoked"
    if agent.expires_at <= current:
        return "expired"
    return "active"


def get_reserved_pending_paise(db: Session, agent_id: str) -> int:
    """Return total paise currently reserved by pending_approval purchases for an agent."""
    stmt = select(func.coalesce(func.sum(Purchase.total_amount), 0)).where(
        Purchase.agent_id == agent_id,
        Purchase.status == "pending_approval",
    )
    return int(db.scalar(stmt) or 0)


def get_reserved_pending_map(db: Session) -> dict[str, int]:
    """Return a mapping of agent_id -> reserved pending paise across all agents."""
    stmt = (
        select(Purchase.agent_id, func.coalesce(func.sum(Purchase.total_amount), 0))
        .where(Purchase.status == "pending_approval")
        .group_by(Purchase.agent_id)
    )
    return {agent_id: int(total) for agent_id, total in db.execute(stmt).all()}


def build_agent_summary(agent: Agent, reserved_paise: int) -> AgentSummaryResponse:
    """Convert an Agent ORM row and reserved amount into an API summary."""
    remaining_paise = max(0, agent.total_budget - agent.spent_amount - reserved_paise)
    total_rupees = paise_to_rupees(agent.total_budget) or 0.0
    spent_rupees = paise_to_rupees(agent.spent_amount) or 0.0
    reserved_rupees = paise_to_rupees(reserved_paise) or 0.0
    remaining_rupees = paise_to_rupees(remaining_paise) or 0.0
    return AgentSummaryResponse(
        id=agent.id,
        name=agent.name,
        scopes=list(agent.scopes),
        budget=total_rupees,
        spent=spent_rupees,
        remaining=remaining_rupees,
        total_budget=total_rupees,
        spent_amount=spent_rupees,
        reserved_pending_amount=reserved_rupees,
        remaining_budget=remaining_rupees,
        approval_threshold=paise_to_rupees(agent.approval_threshold) or 0.0,
        created_at=agent.created_at,
        expires_at=agent.expires_at,
        revoked=agent.revoked,
        revoked_at=agent.revoked_at,
        status=compute_agent_status(agent),  # type: ignore[arg-type]
    )


def create_agent(db: Session, payload: AgentCreateRequest) -> AgentCreateResponse:
    """Create an agent in SQLite, mint its JWT once, and log creation."""
    agent_id = str(uuid.uuid4())
    token_jti = str(uuid.uuid4())
    expires_at = compute_expiry(payload.expires_in_hours)
    total_budget_paise = rupees_to_paise(payload.budget)
    threshold_paise = rupees_to_paise(payload.approval_threshold)

    agent = Agent(
        id=agent_id,
        name=payload.name,
        scopes=payload.scopes,
        total_budget=total_budget_paise,
        spent_amount=0,
        approval_threshold=threshold_paise,
        created_at=utc_now(),
        expires_at=expires_at,
        revoked=False,
        revoked_at=None,
        token_jti=token_jti,
    )
    db.add(agent)
    db.flush()

    token, _ = create_agent_jwt(
        agent_id=agent.id,
        name=agent.name,
        scopes=agent.scopes,
        budget_rupees=payload.budget,
        expires_at=expires_at,
        jti=token_jti,
    )

    audit_entry = record_audit_log(
        db,
        agent_id=agent.id,
        agent_name=agent.name,
        action="agent:create",
        amount_paise=total_budget_paise,
        result="approved",
        reason="Agent created and JWT issued",
        metadata={"scopes": agent.scopes, "expires_at": expires_at.isoformat()},
    )
    db.commit()
    db.refresh(agent)
    audit_entry.publish()

    total_rupees = paise_to_rupees(agent.total_budget) or 0.0
    return AgentCreateResponse(
        id=agent.id,
        name=agent.name,
        scopes=list(agent.scopes),
        budget=total_rupees,
        spent=0.0,
        remaining=total_rupees,
        total_budget=total_rupees,
        spent_amount=0.0,
        reserved_pending_amount=0.0,
        remaining_budget=total_rupees,
        approval_threshold=paise_to_rupees(agent.approval_threshold) or 0.0,
        created_at=agent.created_at,
        expires_at=agent.expires_at,
        revoked=agent.revoked,
        revoked_at=agent.revoked_at,
        status=compute_agent_status(agent),  # type: ignore[arg-type]
        token=token,
    )


def list_agents(db: Session) -> list[AgentSummaryResponse]:
    """List all registered agents with live budget calculations."""
    agents = list(db.scalars(select(Agent).order_by(Agent.created_at.desc())).all())
    reserved_map = get_reserved_pending_map(db)
    return [build_agent_summary(agent, reserved_map.get(agent.id, 0)) for agent in agents]


def revoke_agent(db: Session, agent_id: str) -> AgentRevokeResponse:
    """Immediately revoke an agent, invalidating its JWT and blocking pending approvals."""
    begin_immediate_write(db)
    agent = db.scalar(select(Agent).where(Agent.id == agent_id))
    if agent is None:
        db.rollback()
        raise NotFoundError(f"Agent '{agent_id}' not found", error_code="agent_not_found")
    if agent.revoked:
        db.rollback()
        raise ConflictError(f"Agent '{agent_id}' is already revoked", error_code="already_revoked")

    now = datetime.now(timezone.utc)
    agent.revoked = True
    agent.revoked_at = now

    audit_entry = record_audit_log(
        db,
        agent_id=agent.id,
        agent_name=agent.name,
        action="agent:revoke",
        amount_paise=None,
        result="approved",
        reason="Agent revoked by owner",
        metadata={"revoked_at": now.isoformat()},
    )
    db.commit()
    db.refresh(agent)
    audit_entry.publish()

    return AgentRevokeResponse(
        id=agent.id,
        name=agent.name,
        revoked=agent.revoked,
        revoked_at=agent.revoked_at or now,
        status="revoked",
        message="Agent revoked successfully",
    )


def delete_agent(db: Session, agent_id: str) -> AgentDeleteResponse:
    """Delete an agent and its purchases/memory while preserving audit history."""
    begin_immediate_write(db)
    agent = db.scalar(
        select(Agent).where(Agent.id == agent_id).execution_options(populate_existing=True)
    )
    if agent is None:
        db.rollback()
        raise NotFoundError(f"Agent '{agent_id}' not found", error_code="agent_not_found")

    agent_name = agent.name
    previous_status = compute_agent_status(agent)

    # Preserve historical audit entries before deleting the agent record.
    db.execute(
        update(AuditLog).where(AuditLog.agent_id == agent.id).values(agent_id=None)
    )

    audit_entry = record_audit_log(
        db,
        agent_id=None,
        agent_name=agent_name,
        action="agent:delete",
        amount_paise=None,
        result="approved",
        reason="Agent deleted by owner",
        metadata={"deleted_agent_id": agent.id, "previous_status": previous_status},
    )
    db.delete(agent)
    db.commit()
    audit_entry.publish()

    return AgentDeleteResponse(
        id=agent_id,
        name=agent_name,
        deleted=True,
        message="Agent deleted successfully",
    )
