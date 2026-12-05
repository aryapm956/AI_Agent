"""Pydantic schemas and money conversion helpers for AgentPass."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import DEFAULT_APPROVAL_THRESHOLD_RUPEES, SUPPORTED_SCOPES


def rupees_to_paise(amount: float | int | Decimal) -> int:
    """Convert a rupee amount into integer paise without floating-point drift."""
    try:
        dec = Decimal(str(amount))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid monetary amount") from exc
    if not dec.is_finite():
        raise ValueError("Monetary amount must be finite")
    paise = (dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(paise)


def paise_to_rupees(paise: int | None) -> float | None:
    """Convert integer paise into a rupee float rounded to 2 decimal places."""
    if paise is None:
        return None
    return float((Decimal(paise) / Decimal("100")).quantize(Decimal("0.01")))


# ---------------------------------------------------------------------------
# Agents
# ---------------------------------------------------------------------------


class AgentCreateRequest(BaseModel):
    """Payload to register a new AI agent and mint its single-display JWT."""

    name: str = Field(..., min_length=1, max_length=120, examples=["Shopping Assistant"])
    scopes: list[str] = Field(..., examples=[["shop:read", "shop:buy"]])
    budget: float = Field(..., gt=0, examples=[1000])
    expires_in_hours: float = Field(..., gt=0, le=8760, examples=[24])
    approval_threshold: float = Field(
        default=DEFAULT_APPROVAL_THRESHOLD_RUPEES, ge=0, examples=[300]
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Agent name cannot be empty")
        return cleaned

    @field_validator("scopes")
    @classmethod
    def validate_scopes(cls, value: list[str]) -> list[str]:
        invalid = [s for s in value if s not in SUPPORTED_SCOPES]
        if invalid:
            raise ValueError(
                f"Unsupported scope(s): {', '.join(invalid)}. "
                f"Supported scopes: {', '.join(SUPPORTED_SCOPES)}"
            )
        # Preserve order while deduplicating
        return list(dict.fromkeys(value))


class AgentSummaryResponse(BaseModel):
    """Public/admin representation of a registered agent (never exposes token)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    scopes: list[str]
    budget: float
    spent: float
    remaining: float
    total_budget: float
    spent_amount: float
    reserved_pending_amount: float
    remaining_budget: float
    approval_threshold: float
    created_at: datetime
    expires_at: datetime
    revoked: bool
    revoked_at: datetime | None = None
    status: Literal["active", "expired", "revoked"]


class AgentCreateResponse(AgentSummaryResponse):
    """Response returned once at agent creation, including the signed JWT."""

    token: str


class AgentRevokeResponse(BaseModel):
    """Confirmation returned when an agent is revoked."""

    id: str
    name: str
    revoked: bool
    revoked_at: datetime
    status: Literal["revoked"]
    message: str


class AgentDeleteResponse(BaseModel):
    """Confirmation returned when an agent is deleted."""

    id: str
    name: str
    deleted: bool
    message: str


# ---------------------------------------------------------------------------
# Store & Purchases
# ---------------------------------------------------------------------------


class StoreItemResponse(BaseModel):
    """Public product information exposed to authenticated agents."""

    id: str
    name: str
    description: str
    price: float
    category: str
    available_stock: int


class PurchaseRequest(BaseModel):
    """Agent purchase request; price is always computed server-side."""

    item_id: str = Field(..., min_length=1, max_length=64, examples=["item-notebook"])
    quantity: int = Field(..., gt=0, le=1000, examples=[1])

    @field_validator("item_id")
    @classmethod
    def validate_item_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("item_id cannot be empty")
        return cleaned


class PurchaseResponse(BaseModel):
    """Structured outcome returned by POST /store/buy."""

    status: Literal["approved", "denied", "pending_approval"]
    result: Literal["approved", "denied", "pending_approval"]
    purchase_id: str | None = None
    approval_id: str | None = None
    amount: float
    remaining_budget: float | None = None
    reason: str | None = None
    message: str


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------


class ApprovalItemResponse(BaseModel):
    """Approval request details for the owner dashboard."""

    id: str
    purchase_id: str
    agent_id: str
    agent_name: str
    item_id: str
    item_name: str
    quantity: int
    amount: float
    status: Literal["pending", "approved", "denied"]
    decision: Literal["approve", "deny"] | None = None
    reason: str | None = None
    created_at: datetime
    decided_at: datetime | None = None


class ApprovalDecisionRequest(BaseModel):
    """Owner decision payload for a pending approval."""

    decision: Literal["approve", "deny"] = Field(..., examples=["approve"])
    reason: str = Field(
        default="",
        max_length=500,
        examples=["Purchase is authorized"],
    )

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return value.strip()


class ApprovalDecisionResponse(BaseModel):
    """Confirmation returned after deciding a pending approval."""

    approval_id: str
    purchase_id: str
    agent_id: str
    status: Literal["approved", "denied"]
    decision: Literal["approve", "deny"]
    amount: float
    remaining_budget: float
    reason: str
    decided_at: datetime
    message: str


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------


class MemoryUpsertRequest(BaseModel):
    """Payload to create or update an agent-isolated memory key."""

    value: Any = Field(..., examples=["Preferred category: stationery"])

    @field_validator("value")
    @classmethod
    def validate_value_size(cls, value: Any) -> Any:
        try:
            encoded = json.dumps(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Memory value must be JSON-serializable") from exc
        if len(encoded.encode("utf-8")) > 16_384:
            raise ValueError("Memory value exceeds maximum allowed size of 16 KB")
        return value


class MemoryEntryResponse(BaseModel):
    """Single key-value memory item."""

    agent_id: str
    key: str
    value: Any
    updated_at: datetime


class AgentMemoryListResponse(BaseModel):
    """List of memory entries for a specific agent (admin dashboard view)."""

    agent_id: str
    agent_name: str
    entries: list[MemoryEntryResponse]


# ---------------------------------------------------------------------------
# Audit & SSE
# ---------------------------------------------------------------------------


class AuditLogResponse(BaseModel):
    """Single audit log entry."""

    id: str
    agent_id: str | None
    agent_name: str
    action: str
    amount: float | None = None
    result: str
    reason: str
    timestamp: datetime
    metadata: dict[str, Any] | None = None


class AuditLogListResponse(BaseModel):
    """Paginated list of audit log entries."""

    total: int
    limit: int
    offset: int
    items: list[AuditLogResponse]


class StreamTicketResponse(BaseModel):
    """Short-lived single-use ticket for authenticating EventSource connections."""

    ticket: str
    expires_in_seconds: int


# ---------------------------------------------------------------------------
# Sandbox
# ---------------------------------------------------------------------------


class SandboxScenarioResult(BaseModel):
    """Result of a single policy scenario executed inside the sandbox."""

    scenario: str
    name: str
    expected: str
    actual: str
    status: Literal["passed", "failed"]
    passed: bool
    reason: str


class SandboxRunResponse(BaseModel):
    """Aggregate result returned by POST /sandbox/run."""

    overall_status: Literal["passed", "failed"]
    total_tests: int
    passed: int
    failed: int
    results: list[SandboxScenarioResult]
    scenarios: list[SandboxScenarioResult]
