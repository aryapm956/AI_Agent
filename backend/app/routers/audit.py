"""Audit log query and live Server-Sent Events (SSE) stream routes."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import SSE_HEARTBEAT_SECONDS
from app.database import get_db, utc_now
from app.dependencies import require_admin, require_admin_or_stream_ticket
from app.schemas import AuditLogListResponse, StreamTicketResponse
from app.security import stream_ticket_store
from app.services.audit_service import audit_broadcaster, query_audit_logs

router = APIRouter(prefix="/audit", tags=["Audit Logs"])


@router.get(
    "",
    response_model=AuditLogListResponse,
    dependencies=[Depends(require_admin)],
    summary="Query audit log history ordered newest-first",
)
def list_audit_logs_endpoint(
    agent_id: str | None = Query(default=None, description="Filter by agent ID"),
    result: str | None = Query(
        default=None, description="Filter by decision result (approved, denied, pending_approval)"
    ),
    action: str | None = Query(default=None, description="Filter by action name"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    """Return filtered audit log entries sorted newest first."""
    return query_audit_logs(
        db,
        agent_id=agent_id,
        result=result,
        action=action,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/stream-ticket",
    response_model=StreamTicketResponse,
    dependencies=[Depends(require_admin)],
    summary="Issue a short-lived single-use ticket for SSE EventSource authentication",
)
def create_stream_ticket_endpoint() -> StreamTicketResponse:
    """Generate a single-use ticket so browser EventSource avoids exposing ADMIN_API_KEY in URLs."""
    ticket, ttl = stream_ticket_store.issue()
    return StreamTicketResponse(ticket=ticket, expires_in_seconds=ttl)


@router.get(
    "/stream",
    dependencies=[Depends(require_admin_or_stream_ticket)],
    summary="Subscribe to live post-commit audit events over Server-Sent Events (SSE)",
)
async def stream_audit_logs_endpoint(request: Request) -> StreamingResponse:
    """Stream committed audit log decisions in real time using `text/event-stream`."""
    loop = asyncio.get_running_loop()
    sub_id, queue = audit_broadcaster.subscribe(loop)

    async def event_generator():
        try:
            connected_payload = json.dumps(
                {
                    "message": "Connected to AgentPass live audit stream",
                    "timestamp": utc_now().isoformat(),
                }
            )
            yield f"event: connected\ndata: {connected_payload}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    event_data = await asyncio.wait_for(
                        queue.get(), timeout=SSE_HEARTBEAT_SECONDS
                    )
                    event_id = event_data.get("id", "")
                    serialized = json.dumps(event_data)
                    yield f"event: audit\nid: {event_id}\ndata: {serialized}\n\n"
                except asyncio.TimeoutError:
                    heartbeat_payload = json.dumps({"timestamp": utc_now().isoformat()})
                    yield f"event: heartbeat\ndata: {heartbeat_payload}\n\n"
        except asyncio.CancelledError:
            raise
        finally:
            audit_broadcaster.unsubscribe(sub_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
