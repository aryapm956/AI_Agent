"""Store catalog and transactional sandbox purchase execution service."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import begin_immediate_write, utc_now
from app.models import Agent, Approval, Item, Purchase
from app.schemas import PurchaseRequest, PurchaseResponse, StoreItemResponse, paise_to_rupees
from app.services.audit_service import record_audit_log
from app.services.policy_engine import evaluate_policy
from app.services.token_service import get_reserved_pending_paise
from app.utils.exceptions import NotFoundError


def list_store_items(db: Session, *, agent: Agent, broadcast: bool = True) -> list[StoreItemResponse]:
    """Return available store products and log the read decision."""
    items = list(db.scalars(select(Item).order_by(Item.name.asc())).all())
    audit_event = record_audit_log(
        db,
        agent_id=agent.id,
        agent_name=agent.name,
        action="store:read",
        amount_paise=None,
        result="approved",
        reason="Listed store catalog items",
        metadata={"item_count": len(items)},
        broadcast=broadcast,
    )
    db.commit()
    audit_event.publish()

    return [
        StoreItemResponse(
            id=item.id,
            name=item.name,
            description=item.description,
            price=paise_to_rupees(item.price) or 0.0,
            category=item.category,
            available_stock=item.available_stock,
        )
        for item in items
    ]


def execute_purchase(
    db: Session,
    *,
    agent_id: str,
    token_jti: str | None,
    payload: PurchaseRequest,
    broadcast: bool = True,
) -> PurchaseResponse:
    """Process a purchase atomically inside a serialized database write transaction."""
    begin_immediate_write(db)

    agent = db.scalar(
        select(Agent).where(Agent.id == agent_id).execution_options(populate_existing=True)
    )
    item = db.scalar(
        select(Item).where(Item.id == payload.item_id).execution_options(populate_existing=True)
    )

    if item is None:
        db.rollback()
        if agent is not None:
            audit_event = record_audit_log(
                db,
                agent_id=agent.id,
                agent_name=agent.name,
                action="store:buy",
                amount_paise=None,
                result="denied",
                reason=f"Store item '{payload.item_id}' not found",
                metadata={"item_id": payload.item_id, "quantity": payload.quantity},
                broadcast=broadcast,
            )
            db.commit()
            audit_event.publish()
        raise NotFoundError(f"Item '{payload.item_id}' not found", error_code="item_not_found")

    # Server-side price calculation (never trust any client-supplied price)
    total_amount_paise = item.price * payload.quantity
    total_amount_rupees = paise_to_rupees(total_amount_paise) or 0.0

    if agent is None:
        db.rollback()
        raise NotFoundError("Authenticated agent not found", error_code="agent_not_found")

    reserved_paise = get_reserved_pending_paise(db, agent.id)

    # Stock availability check before policy approval
    if item.available_stock < payload.quantity:
        purchase = Purchase(
            agent_id=agent.id,
            item_id=item.id,
            quantity=payload.quantity,
            total_amount=total_amount_paise,
            status="denied",
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        db.add(purchase)
        audit_event = record_audit_log(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action="store:buy",
            amount_paise=total_amount_paise,
            result="denied",
            reason=f"Insufficient stock for '{item.name}' (requested {payload.quantity}, available {item.available_stock})",
            metadata={"item_id": item.id, "item_name": item.name, "quantity": payload.quantity},
            broadcast=broadcast,
        )
        db.commit()
        audit_event.publish()
        return PurchaseResponse(
            status="denied",
            result="denied",
            purchase_id=purchase.id,
            approval_id=None,
            amount=total_amount_rupees,
            remaining_budget=paise_to_rupees(
                max(0, agent.total_budget - agent.spent_amount - reserved_paise)
            ),
            reason="Product is out of stock",
            message="Purchase denied",
        )

    evaluation = evaluate_policy(
        agent=agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=total_amount_paise,
        reserved_pending_paise=reserved_paise,
        token_valid=True,
        token_jti=token_jti,
    )

    now = utc_now()
    purchase = Purchase(
        agent_id=agent.id,
        item_id=item.id,
        quantity=payload.quantity,
        total_amount=total_amount_paise,
        status=evaluation.decision,
        created_at=now,
        updated_at=now,
    )
    db.add(purchase)
    db.flush()

    metadata = {
        "purchase_id": purchase.id,
        "item_id": item.id,
        "item_name": item.name,
        "quantity": payload.quantity,
        "unit_price_rupees": paise_to_rupees(item.price),
    }

    if evaluation.decision == "approved":
        agent.spent_amount += total_amount_paise
        item.available_stock -= payload.quantity
        audit_event = record_audit_log(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action="store:buy",
            amount_paise=total_amount_paise,
            result="approved",
            reason=evaluation.reason,
            metadata=metadata,
            broadcast=broadcast,
        )
        db.commit()
        audit_event.publish()
        return PurchaseResponse(
            status="approved",
            result="approved",
            purchase_id=purchase.id,
            approval_id=None,
            amount=total_amount_rupees,
            remaining_budget=paise_to_rupees(evaluation.remaining_budget_paise),
            reason=evaluation.reason,
            message="Purchase approved successfully",
        )

    if evaluation.decision == "pending_approval":
        approval = Approval(
            purchase_id=purchase.id,
            agent_id=agent.id,
            amount=total_amount_paise,
            status="pending",
            created_at=now,
        )
        db.add(approval)
        db.flush()
        metadata["approval_id"] = approval.id

        audit_event = record_audit_log(
            db,
            agent_id=agent.id,
            agent_name=agent.name,
            action="store:buy",
            amount_paise=total_amount_paise,
            result="pending_approval",
            reason=evaluation.reason,
            metadata=metadata,
            broadcast=broadcast,
        )
        db.commit()
        audit_event.publish()
        return PurchaseResponse(
            status="pending_approval",
            result="pending_approval",
            purchase_id=purchase.id,
            approval_id=approval.id,
            amount=total_amount_rupees,
            remaining_budget=paise_to_rupees(evaluation.remaining_budget_paise),
            reason=evaluation.reason,
            message="Human approval required",
        )

    # Denied by policy engine
    audit_event = record_audit_log(
        db,
        agent_id=agent.id,
        agent_name=agent.name,
        action="store:buy",
        amount_paise=total_amount_paise,
        result="denied",
        reason=evaluation.reason,
        metadata=metadata,
        broadcast=broadcast,
    )
    db.commit()
    audit_event.publish()
    return PurchaseResponse(
        status="denied",
        result="denied",
        purchase_id=purchase.id,
        approval_id=None,
        amount=total_amount_rupees,
        remaining_budget=paise_to_rupees(evaluation.remaining_budget_paise),
        reason=evaluation.reason,
        message="Purchase denied",
    )
