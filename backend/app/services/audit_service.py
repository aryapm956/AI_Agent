"""Audit logging service and thread-safe SSE event broadcaster."""

from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import utc_now
from app.models import AuditLog
from app.schemas import AuditLogListResponse, AuditLogResponse, paise_to_rupees


class AuditBroadcaster:
    """In-process publish/subscribe hub for post-commit SSE audit events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[int, tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = {}
        self._next_id = 1

    def subscribe(
        self, loop: asyncio.AbstractEventLoop, max_queue_size: int = 100
    ) -> tuple[int, asyncio.Queue[dict[str, Any]]]:
        """Register a connected SSE client queue bound to its event loop."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=max_queue_size)
        with self._lock:
            sub_id = self._next_id
            self._next_id += 1
            self._subscribers[sub_id] = (loop, queue)
        return sub_id, queue

    def unsubscribe(self, sub_id: int) -> None:
        """Remove an SSE subscriber when the client disconnects."""
        with self._lock:
            self._subscribers.pop(sub_id, None)

    def publish(self, event_payload: dict[str, Any]) -> None:
        """Broadcast a committed audit event to all active SSE subscribers."""
        with self._lock:
            targets = list(self._subscribers.items())

        for sub_id, (loop, queue) in targets:
            if loop.is_closed():
                self.unsubscribe(sub_id)
                continue
            try:
                loop.call_soon_threadsafe(self._enqueue_nonblocking, queue, event_payload)
            except RuntimeError:
                self.unsubscribe(sub_id)

    @staticmethod
    def _enqueue_nonblocking(queue: asyncio.Queue[dict[str, Any]], payload: dict[str, Any]) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            pass


audit_broadcaster = AuditBroadcaster()


@dataclass(frozen=True)
class PendingAuditEvent:
    """Audit event staged in DB; broadcast via SSE only after transaction commit."""

    log_id: str
    payload: dict[str, Any]
    broadcast_enabled: bool = True

    def publish(self) -> None:
        """Emit the audit event to connected SSE listeners after DB commit."""
        if self.broadcast_enabled:
            audit_broadcaster.publish(self.payload)


def serialize_audit_log(entry: AuditLog) -> AuditLogResponse:
    """Convert an AuditLog ORM model to the API response schema."""
    return AuditLogResponse(
        id=entry.id,
        agent_id=entry.agent_id,
        agent_name=entry.agent_name,
        action=entry.action,
        amount=paise_to_rupees(entry.amount),
        result=entry.result,
        reason=entry.reason,
        timestamp=entry.timestamp,
        metadata=entry.metadata_json,
    )


def record_audit_log(
    db: Session,
    *,
    agent_id: str | None,
    agent_name: str,
    action: str,
    amount_paise: int | None,
    result: str,
    reason: str,
    metadata: dict[str, Any] | None = None,
    broadcast: bool = True,
) -> PendingAuditEvent:
    """Insert an AuditLog row in the active transaction and stage its SSE payload."""
    entry = AuditLog(
        agent_id=agent_id,
        agent_name=agent_name,
        action=action,
        amount=amount_paise,
        result=result,
        reason=reason,
        timestamp=utc_now(),
        metadata_json=metadata,
    )
    db.add(entry)
    db.flush()

    response_model = serialize_audit_log(entry)
    payload = json.loads(response_model.model_dump_json())
    return PendingAuditEvent(log_id=entry.id, payload=payload, broadcast_enabled=broadcast)


def query_audit_logs(
    db: Session,
    *,
    agent_id: str | None = None,
    result: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditLogListResponse:
    """Query audit log records ordered newest-first with optional filters."""
    conditions = []
    if agent_id:
        conditions.append(AuditLog.agent_id == agent_id)
    if result:
        conditions.append(AuditLog.result == result)
    if action:
        conditions.append(AuditLog.action == action)

    count_stmt = select(func.count(AuditLog.id))
    rows_stmt = select(AuditLog)
    if conditions:
        count_stmt = count_stmt.where(*conditions)
        rows_stmt = rows_stmt.where(*conditions)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            rows_stmt.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )

    return AuditLogListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[serialize_audit_log(row) for row in rows],
    )
