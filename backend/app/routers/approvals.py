"""Human approval workflow routes (admin/owner protected)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_admin
from app.schemas import (
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    ApprovalItemResponse,
)
from app.services import approval_service

router = APIRouter(prefix="/approvals", tags=["Approvals"], dependencies=[Depends(require_admin)])


@router.get(
    "",
    response_model=list[ApprovalItemResponse],
    summary="List approval requests (defaults to pending)",
)
def list_approvals_endpoint(
    status: Literal["pending", "approved", "denied", "all"] = Query(
        default="pending",
        description="Filter approvals by status (`pending`, `approved`, `denied`, or `all`).",
    ),
    db: Session = Depends(get_db),
) -> list[ApprovalItemResponse]:
    """Return pending or historical approval requests for the owner dashboard."""
    return approval_service.list_approvals(db, status_filter=status)


@router.post(
    "/{approval_id}/decision",
    response_model=ApprovalDecisionResponse,
    summary="Approve or deny a pending purchase",
)
def decide_approval_endpoint(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
) -> ApprovalDecisionResponse:
    """Atomically approve (charge) or deny (release reserved funds) a pending purchase."""
    return approval_service.decide_approval(db, approval_id=approval_id, payload=payload)
