"""Human approval workflow service with atomic state transitions and budget accounting."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.database import begin_immediate_write, utc_now
from app.models import Agent, Approval, Item, Purchase
from app.schemas import (
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    ApprovalItemResponse,
    paise_to_rupees,
)
from app.services.audit_service import record_audit_log
from app.utils.exceptions import ConflictError, NotFoundError


def list_approvals(
    db: Session, *, status_filter: str | None = "pending"
) -> list[ApprovalItemResponse]:
    """List approval requests (defaults to pending) with agent and product details."""
    stmt = (
        select(Approval)
        .options(
            joinedload(Approval.agent),
            joinedload(Approval.purchase).joinedload(Purchase.item),
        )
        .order_by(Approval.created_at.desc())
    )
    if status_filter and status_filter != "all":
        stmt = stmt.where(Approval.status == status_filter)

    approvals = list(db.scalars(stmt).all())
    results: list[ApprovalItemResponse] = []
    for appr in approvals:
        purchase = appr.purchase
        item = purchase.item if purchase else None
        agent = appr.agent
        results.append(
            ApprovalItemResponse(
                id=appr.id,
                purchase_id=appr.purchase_id,
                agent_id=appr.agent_id,
                agent_name=agent.name if agent else "Unknown Agent",
                item_id=purchase.item_id if purchase else "",
                item_name=item.name if item else "Unknown Item",
                quantity=purchase.quantity if purchase else 1,
                amount=paise_to_rupees(appr.amount) or 0.0,
                status=appr.status,  # type: ignore[arg-type]
                decision=appr.decision,  # type: ignore[arg-type]
                reason=appr.reason,
                created_at=appr.created_at,
                decided_at=appr.decided_at,
            )
        )
    return results


def decide_approval(
    db: Session,
    *,
    approval_id: str,
    payload: ApprovalDecisionRequest,
    broadcast: bool = True,
) -> ApprovalDecisionResponse:
    """Approve or deny a pending purchase atomically with full agent & fund re-checks."""
    begin_immediate_write(db)

    approval = db.scalar(
        select(Approval).where(Approval.id == approval_id).execution_options(populate_existing=True)
    )
    if approval is None:
        db.rollback()
        raise NotFoundError(f"Approval '{approval_id}' not found", error_code="approval_not_found")

    if approval.status != "pending":
        db.rollback()
        raise ConflictError(
            f"Approval '{approval_id}' has already been decided ({approval.status})",
            error_code="approval_already_decided",
        )

    purchase = db.scalar(
        select(Purchase).where(Purchase.id == approval.purchase_id).execution_options(populate_existing=True)
    )
    agent = db.scalar(
        select(Agent).where(Agent.id == approval.agent_id).execution_options(populate_existing=True)
    )
    if purchase is None or agent is None:
        db.rollback()
        raise NotFoundError("Associated purchase or agent not found", error_code="not_found")

    item = db.scalar(
        select(Item).where(Item.id == purchase.item_id).execution_options(populate_existing=True)
    )
    now = utc_now()

    # Compute reserved funds EXCLUDING this purchase (to verify reserved backing)
    other_reserved_paise = int(
        db.scalar(
            select(func.coalesce(func.sum(Purchase.total_amount), 0)).where(
                Purchase.agent_id == agent.id,
                Purchase.status == "pending_approval",
                Purchase.id != purchase.id,
            )
        )
        or 0
    )

    if payload.decision == "deny":
        decision_reason = payload.reason or "Purchase denied by owner"
        approval.status = "denied"
        approval.decision = "deny"
        approval.reason = decision_reason
        approval.decided_at = now
        purchase.status = "denied"
        purchase.updated_at = now

        remaining_after = max(0, agent.total_budget - agent.spent_amount - other_reserved_paise)
        audit_event = record_audit_log(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action="approval:deny",
            amount_paise=approval.amount,
            result="denied",
            reason=decision_reason,
            metadata={"approval_id": approval.id, "purchase_id": purchase.id},
            broadcast=broadcast,
        )
        db.commit()
        audit_event.publish()

        return ApprovalDecisionResponse(
            approval_id=approval.id,
            purchase_id=purchase.id,
            agent_id=agent.id,
            status="denied",
            decision="deny",
            amount=paise_to_rupees(approval.amount) or 0.0,
            remaining_budget=paise_to_rupees(remaining_after) or 0.0,
            reason=decision_reason,
            decided_at=now,
            message="Purchase denied and reserved budget released",
        )

    # Approving: re-verify agent is still active, unexpired, has funds, and item has stock
    if agent.revoked:
        db.rollback()
        audit_event = record_audit_log(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action="approval:approve",
            amount_paise=approval.amount,
            result="denied",
            reason="Cannot approve purchase: agent has been revoked",
            metadata={"approval_id": approval.id, "purchase_id": purchase.id},
            broadcast=broadcast,
        )
        db.commit()
        audit_event.publish()
        raise ConflictError(
            "Cannot approve purchase because the agent has been revoked",
            error_code="agent_revoked",
        )

    if agent.expires_at <= now:
        db.rollback()
        audit_event = record_audit_log(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action="approval:approve",
            amount_paise=approval.amount,
            result="denied",
            reason="Cannot approve purchase: agent access has expired",
            metadata={"approval_id": approval.id, "purchase_id": purchase.id},
            broadcast=broadcast,
        )
        db.commit()
        audit_event.publish()
        raise ConflictError(
            "Cannot approve purchase because the agent has expired",
            error_code="agent_expired",
        )

    available_including_this = agent.total_budget - agent.spent_amount - other_reserved_paise
    if purchase.total_amount > available_including_this or purchase.status != "pending_approval":
        db.rollback()
        raise ConflictError(
            "Insufficient reserved funds to complete approval",
            error_code="insufficient_reserved_funds",
        )

    if item is not None and item.available_stock < purchase.quantity:
        db.rollback()
        raise ConflictError(
            f"Insufficient stock for item '{item.name}' to approve purchase",
            error_code="insufficient_stock",
        )

    decision_reason = payload.reason or "Purchase authorized by owner"
    approval.status = "approved"
    approval.decision = "approve"
    approval.reason = decision_reason
    approval.decided_at = now
    purchase.status = "approved"
    purchase.updated_at = now
    agent.spent_amount += purchase.total_amount
    if item is not None:
        item.available_stock -= purchase.quantity

    remaining_after = max(0, agent.total_budget - agent.spent_amount - other_reserved_paise)
    audit_event = record_audit_log(
        db,
        agent_id=agent.id,
        agent_name=agent.name,
        action="approval:approve",
        amount_paise=approval.amount,
        result="approved",
        reason=decision_reason,
        metadata={"approval_id": approval.id, "purchase_id": purchase.id},
        broadcast=broadcast,
    )
    db.commit()
    audit_event.publish()

    return ApprovalDecisionResponse(
        approval_id=approval.id,
        purchase_id=purchase.id,
        agent_id=agent.id,
        status="approved",
        decision="approve",
        amount=paise_to_rupees(approval.amount) or 0.0,
        remaining_budget=paise_to_rupees(remaining_after) or 0.0,
        reason=decision_reason,
        decided_at=now,
        message="Purchase approved and charged",
    )
