"""Demo store routes protected by AgentPass JWT and scopes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import AuthenticatedAgent, require_scope
from app.schemas import PurchaseRequest, PurchaseResponse, StoreItemResponse
from app.services import purchase_service

router = APIRouter(prefix="/store", tags=["Demo Store"])


@router.get(
    "/items",
    response_model=list[StoreItemResponse],
    summary="List available demo store products",
)
def list_items_endpoint(
    auth: AuthenticatedAgent = Depends(require_scope("shop:read")),
    db: Session = Depends(get_db),
) -> list[StoreItemResponse]:
    """Return available products for agents authorized with `shop:read`."""
    return purchase_service.list_store_items(db, agent=auth.agent)


@router.post(
    "/buy",
    response_model=PurchaseResponse,
    summary="Request a sandbox purchase through the AgentPass policy engine",
)
def buy_item_endpoint(
    payload: PurchaseRequest,
    auth: AuthenticatedAgent = Depends(require_scope("shop:buy")),
    db: Session = Depends(get_db),
) -> PurchaseResponse:
    """Evaluate a purchase request using server-side pricing and the policy engine."""
    return purchase_service.execute_purchase(
        db,
        agent_id=auth.agent.id,
        token_jti=auth.token_payload.jti,
        payload=payload,
    )
