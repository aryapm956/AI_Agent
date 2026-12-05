"""Agent management routes (admin/owner protected)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_admin
from app.models import Agent, AgentMemory
from app.schemas import (
    AgentCreateRequest,
    AgentCreateResponse,
    AgentDeleteResponse,
    AgentMemoryListResponse,
    AgentRevokeResponse,
    AgentSummaryResponse,
    MemoryEntryResponse,
)
from app.services import token_service
from app.utils.exceptions import NotFoundError

router = APIRouter(prefix="/agents", tags=["Agents"], dependencies=[Depends(require_admin)])


@router.post(
    "",
    response_model=AgentCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new AI agent and issue its JWT once",
)
def create_agent_endpoint(
    payload: AgentCreateRequest,
    db: Session = Depends(get_db),
) -> AgentCreateResponse:
    """Register an agent, persist its budget/scopes/threshold, and return a one-time JWT."""
    return token_service.create_agent(db, payload)


@router.get(
    "",
    response_model=list[AgentSummaryResponse],
    summary="List all registered agents and live remaining budgets",
)
def list_agents_endpoint(db: Session = Depends(get_db)) -> list[AgentSummaryResponse]:
    """Return all registered agents with spent, reserved, and remaining budget figures."""
    return token_service.list_agents(db)


@router.post(
    "/{agent_id}/revoke",
    response_model=AgentRevokeResponse,
    summary="Immediately revoke an agent's access",
)
def revoke_agent_endpoint(
    agent_id: str,
    db: Session = Depends(get_db),
) -> AgentRevokeResponse:
    """Revoke an agent in the database, invalidating its JWT and blocking pending approvals."""
    return token_service.revoke_agent(db, agent_id)


@router.delete(
    "/{agent_id}",
    response_model=AgentDeleteResponse,
    summary="Delete an agent record while preserving audit history",
)
def delete_agent_endpoint(
    agent_id: str,
    db: Session = Depends(get_db),
) -> AgentDeleteResponse:
    """Delete an agent and its purchases/memory while keeping audit logs intact."""
    return token_service.delete_agent(db, agent_id)


@router.get(
    "/{agent_id}/memory",
    response_model=AgentMemoryListResponse,
    summary="List all memory entries belonging to a specific agent",
)
def get_agent_memory_admin_endpoint(
    agent_id: str,
    db: Session = Depends(get_db),
) -> AgentMemoryListResponse:
    """Owner/dashboard view of an agent's isolated key-value memory store."""
    agent = db.scalar(select(Agent).where(Agent.id == agent_id))
    if agent is None:
        raise NotFoundError(f"Agent '{agent_id}' not found", error_code="agent_not_found")

    rows = list(
        db.scalars(
            select(AgentMemory)
            .where(AgentMemory.agent_id == agent.id)
            .order_by(AgentMemory.updated_at.desc())
        ).all()
    )
    return AgentMemoryListResponse(
        agent_id=agent.id,
        agent_name=agent.name,
        entries=[
            MemoryEntryResponse(
                agent_id=row.agent_id,
                key=row.key,
                value=row.value,
                updated_at=row.updated_at,
            )
            for row in rows
        ],
    )
