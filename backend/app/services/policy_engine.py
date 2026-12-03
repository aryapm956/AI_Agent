"""Core Policy Engine: enforces identity, revocation, expiry, scope, budget, and thresholds."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.database import utc_now
from app.models import Agent


@dataclass(frozen=True)
class PolicyEvaluationResult:
    """Structured decision returned by the policy engine."""

    decision: Literal["approved", "denied", "pending_approval"]
    reason: str
    rule_failed: str | None = None
    remaining_budget_paise: int = 0


def evaluate_policy(
    *,
    agent: Agent | None,
    action: str,
    required_scope: str | None,
    amount_paise: int,
    reserved_pending_paise: int = 0,
    token_valid: bool = True,
    token_jti: str | None = None,
    token_error_reason: str | None = None,
    now: datetime | None = None,
) -> PolicyEvaluationResult:
    """Evaluate all AgentPass security and spending rules in strict priority order.

    Rule order:
    1. Token validation (signature, structure, active JTI match)
    2. Revocation and expiry (database-backed state)
    3. Scope validation
    4. Budget validation (total_budget - spent_amount - reserved_pending_paise)
    5. Human approval threshold check
    """
    current_time = now or utc_now()

    # Rule 1: Token validation
    if not token_valid or agent is None:
        return PolicyEvaluationResult(
            decision="denied",
            reason=token_error_reason or "Invalid or missing agent authentication token",
            rule_failed="token_validation",
            remaining_budget_paise=0,
        )

    if token_jti is not None and agent.token_jti != token_jti:
        return PolicyEvaluationResult(
            decision="denied",
            reason="Token identifier does not match active agent session",
            rule_failed="token_validation",
            remaining_budget_paise=0,
        )

    available_paise = max(0, agent.total_budget - agent.spent_amount - reserved_pending_paise)

    # Rule 2: Revocation and expiry
    if agent.revoked:
        return PolicyEvaluationResult(
            decision="denied",
            reason="Agent has been revoked",
            rule_failed="revocation",
            remaining_budget_paise=available_paise,
        )

    if agent.expires_at <= current_time:
        return PolicyEvaluationResult(
            decision="denied",
            reason="Agent access has expired",
            rule_failed="expiry",
            remaining_budget_paise=available_paise,
        )

    # Rule 3: Scope validation
    agent_scopes = set(agent.scopes or [])
    if required_scope and required_scope not in agent_scopes:
        return PolicyEvaluationResult(
            decision="denied",
            reason=f"Agent lacks required scope '{required_scope}' for action '{action}'",
            rule_failed="scope",
            remaining_budget_paise=available_paise,
        )

    # Rule 4: Budget validation
    if amount_paise < 0:
        return PolicyEvaluationResult(
            decision="denied",
            reason="Purchase amount must be non-negative",
            rule_failed="budget",
            remaining_budget_paise=available_paise,
        )

    if amount_paise > available_paise:
        return PolicyEvaluationResult(
            decision="denied",
            reason="Insufficient remaining budget",
            rule_failed="budget",
            remaining_budget_paise=available_paise,
        )

    # Rule 5: Human approval threshold
    remaining_after_paise = available_paise - amount_paise
    if amount_paise > agent.approval_threshold:
        return PolicyEvaluationResult(
            decision="pending_approval",
            reason="Purchase exceeds approval threshold and requires human approval",
            rule_failed=None,
            remaining_budget_paise=remaining_after_paise,
        )

    return PolicyEvaluationResult(
        decision="approved",
        reason="Purchase approved within budget and threshold limits",
        rule_failed=None,
        remaining_budget_paise=remaining_after_paise,
    )
