"""Per-agent isolated memory routes."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import begin_immediate_write, get_db, utc_now
from app.dependencies import AuthenticatedAgent, get_current_agent
from app.models import AgentMemory
from app.schemas import MemoryEntryResponse, MemoryUpsertRequest
from app.services.audit_service import record_audit_log
from app.utils.exceptions import NotFoundError, ValidationError

router = APIRouter(prefix="/memory", tags=["Agent Memory"])

KEY_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def _validate_memory_key(key: str) -> str:
    cleaned = key.strip()
    if not cleaned or len(cleaned) > 128 or not KEY_PATTERN.match(cleaned):
        raise ValidationError(
            "Memory key must be 1-128 characters using letters, numbers, '_', '.', ':', or '-'",
            error_code="invalid_memory_key",
        )
    return cleaned


@router.get(
    "/{key}",
    response_model=MemoryEntryResponse,
    summary="Retrieve a memory value for the authenticated agent",
)
def get_memory_endpoint(
    key: str,
    auth: AuthenticatedAgent = Depends(get_current_agent),
    db: Session = Depends(get_db),
) -> MemoryEntryResponse:
    """Read an isolated key-value memory entry scoped strictly to the authenticated agent."""
    validated_key = _validate_memory_key(key)
    entry = db.scalar(
        select(AgentMemory).where(
            AgentMemory.agent_id == auth.agent.id,
            AgentMemory.key == validated_key,
        )
    )
    if entry is None:
        audit_event = record_audit_log(
            db,
            agent_id=auth.agent.id,
            agent_name=auth.agent.name,
            action="memory:read",
            amount_paise=None,
            result="denied",
            reason=f"Memory key '{validated_key}' not found",
            metadata={"key": validated_key},
        )
        db.commit()
        audit_event.publish()
        raise NotFoundError(
            f"Memory key '{validated_key}' not found",
            error_code="memory_key_not_found",
        )

    audit_event = record_audit_log(
        db,
        agent_id=auth.agent.id,
        agent_name=auth.agent.name,
        action="memory:read",
        amount_paise=None,
        result="approved",
        reason=f"Read memory key '{validated_key}'",
        metadata={"key": validated_key},
    )
    db.commit()
    audit_event.publish()

    return MemoryEntryResponse(
        agent_id=entry.agent_id,
        key=entry.key,
        value=entry.value,
        updated_at=entry.updated_at,
    )


@router.put(
    "/{key}",
    response_model=MemoryEntryResponse,
    summary="Create or update a memory value for the authenticated agent",
)
def upsert_memory_endpoint(
    key: str,
    payload: MemoryUpsertRequest,
    auth: AuthenticatedAgent = Depends(get_current_agent),
    db: Session = Depends(get_db),
) -> MemoryEntryResponse:
    """Create or update an agent-isolated memory key-value pair."""
    validated_key = _validate_memory_key(key)
    begin_immediate_write(db)

    now = utc_now()
    entry = db.scalar(
        select(AgentMemory).where(
            AgentMemory.agent_id == auth.agent.id,
            AgentMemory.key == validated_key,
        )
    )
    is_update = entry is not None
    if entry is None:
        entry = AgentMemory(
            agent_id=auth.agent.id,
            key=validated_key,
            value=payload.value,
            updated_at=now,
        )
        db.add(entry)
    else:
        entry.value = payload.value
        entry.updated_at = now

    audit_event = record_audit_log(
        db,
        agent_id=auth.agent.id,
        agent_name=auth.agent.name,
        action="memory:write",
        amount_paise=None,
        result="approved",
        reason=f"{'Updated' if is_update else 'Created'} memory key '{validated_key}'",
        metadata={"key": validated_key},
    )
    db.commit()
    db.refresh(entry)
    audit_event.publish()

    return MemoryEntryResponse(
        agent_id=entry.agent_id,
        key=entry.key,
        value=entry.value,
        updated_at=entry.updated_at,
    )
