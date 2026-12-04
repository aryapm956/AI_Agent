"""Isolated sandbox policy verification route."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, create_db_engine, utc_now
from app.dependencies import require_admin
from app.models import Agent, Item
from app.schemas import (
    PurchaseRequest,
    SandboxRunResponse,
    SandboxScenarioResult,
    rupees_to_paise,
)
from app.services.purchase_service import execute_purchase

router = APIRouter(prefix="/sandbox", tags=["Sandbox"], dependencies=[Depends(require_admin)])


def _run_scenario(
    *,
    scenario_name: str,
    budget_rupees: float,
    threshold_rupees: float,
    item_price_rupees: float,
    expected_decision: str,
) -> SandboxScenarioResult:
    """Execute a real policy + purchase cycle inside an isolated in-memory SQLite database."""
    sandbox_engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=sandbox_engine)
    SandboxSession = sessionmaker(
        autocommit=False, autoflush=False, bind=sandbox_engine, expire_on_commit=False
    )

    try:
        with SandboxSession() as db:  # type: Session
            now = utc_now()
            agent_id = str(uuid.uuid4())
            token_jti = str(uuid.uuid4())
            item_id = f"sandbox-item-{uuid.uuid4().hex[:8]}"

            agent = Agent(
                id=agent_id,
                name="Sandbox Test Agent",
                scopes=["shop:read", "shop:buy"],
                total_budget=rupees_to_paise(budget_rupees),
                spent_amount=0,
                approval_threshold=rupees_to_paise(threshold_rupees),
                created_at=now,
                expires_at=now + timedelta(hours=1),
                revoked=False,
                token_jti=token_jti,
            )
            item = Item(
                id=item_id,
                name=f"Sandbox Item ({item_price_rupees})",
                description="Isolated sandbox test item",
                price=rupees_to_paise(item_price_rupees),
                category="sandbox",
                available_stock=100,
                created_at=now,
            )
            db.add_all([agent, item])
            db.commit()

            response = execute_purchase(
                db,
                agent_id=agent_id,
                token_jti=token_jti,
                payload=PurchaseRequest(item_id=item_id, quantity=1),
                broadcast=False,
            )
            passed = response.status == expected_decision
            return SandboxScenarioResult(
                scenario=scenario_name,
                name=scenario_name,
                expected=expected_decision,
                actual=response.status,
                status="passed" if passed else "failed",
                passed=passed,
                reason=response.reason or response.message,
            )
    finally:
        sandbox_engine.dispose()


@router.post(
    "/run",
    response_model=SandboxRunResponse,
    summary="Execute isolated sandbox policy scenarios using the real policy engine",
)
def run_sandbox_tests_endpoint() -> SandboxRunResponse:
    """Run the 3 core policy scenarios in isolated temporary databases without touching live state."""
    scenarios = [
        _run_scenario(
            scenario_name="In-budget purchase",
            budget_rupees=1000,
            threshold_rupees=300,
            item_price_rupees=200,
            expected_decision="approved",
        ),
        _run_scenario(
            scenario_name="Over-budget purchase",
            budget_rupees=1000,
            threshold_rupees=300,
            item_price_rupees=1100,
            expected_decision="denied",
        ),
        _run_scenario(
            scenario_name="Human approval required",
            budget_rupees=1000,
            threshold_rupees=300,
            item_price_rupees=400,
            expected_decision="pending_approval",
        ),
    ]

    passed_count = sum(1 for s in scenarios if s.status == "passed")
    failed_count = len(scenarios) - passed_count

    return SandboxRunResponse(
        overall_status="passed" if failed_count == 0 else "failed",
        total_tests=len(scenarios),
        passed=passed_count,
        failed=failed_count,
        results=scenarios,
        scenarios=scenarios,
    )
