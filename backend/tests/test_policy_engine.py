"""Unit tests for the core Policy Engine rule evaluation order."""

from __future__ import annotations

from datetime import timedelta

from app.database import utc_now
from app.models import Agent
from app.schemas import rupees_to_paise
from app.services.policy_engine import evaluate_policy


def _make_agent(
    *,
    budget_rupees: float = 1000,
    spent_rupees: float = 0,
    threshold_rupees: float = 300,
    scopes: list[str] | None = None,
    revoked: bool = False,
    expired: bool = False,
    jti: str = "jti-123",
) -> Agent:
    now = utc_now()
    return Agent(
        id="agent-1",
        name="Policy Test Agent",
        scopes=scopes if scopes is not None else ["shop:read", "shop:buy"],
        total_budget=rupees_to_paise(budget_rupees),
        spent_amount=rupees_to_paise(spent_rupees),
        approval_threshold=rupees_to_paise(threshold_rupees),
        created_at=now,
        expires_at=now - timedelta(minutes=1) if expired else now + timedelta(hours=1),
        revoked=revoked,
        token_jti=jti,
    )


def test_policy_rule_1_token_validation() -> None:
    agent = _make_agent()
    res = evaluate_policy(
        agent=agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(100),
        token_valid=False,
        token_error_reason="Bad signature",
    )
    assert res.decision == "denied"
    assert res.rule_failed == "token_validation"

    res_jti = evaluate_policy(
        agent=agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(100),
        token_valid=True,
        token_jti="different-jti",
    )
    assert res_jti.decision == "denied"
    assert res_jti.rule_failed == "token_validation"


def test_policy_rule_2_revocation_and_expiry() -> None:
    revoked_agent = _make_agent(revoked=True)
    res_rev = evaluate_policy(
        agent=revoked_agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(100),
        token_jti="jti-123",
    )
    assert res_rev.decision == "denied"
    assert res_rev.rule_failed == "revocation"

    expired_agent = _make_agent(expired=True)
    res_exp = evaluate_policy(
        agent=expired_agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(100),
        token_jti="jti-123",
    )
    assert res_exp.decision == "denied"
    assert res_exp.rule_failed == "expiry"


def test_policy_rule_3_scope_validation() -> None:
    read_only_agent = _make_agent(scopes=["shop:read"])
    res = evaluate_policy(
        agent=read_only_agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(100),
        token_jti="jti-123",
    )
    assert res.decision == "denied"
    assert res.rule_failed == "scope"


def test_policy_rule_4_budget_validation_with_reserved_funds() -> None:
    agent = _make_agent(budget_rupees=1000, spent_rupees=200)
    # 1000 - 200 - 500 reserved = 300 available
    res = evaluate_policy(
        agent=agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(350),
        reserved_pending_paise=rupees_to_paise(500),
        token_jti="jti-123",
    )
    assert res.decision == "denied"
    assert res.rule_failed == "budget"
    assert res.remaining_budget_paise == rupees_to_paise(300)


def test_policy_rule_5_approval_threshold_and_auto_approval() -> None:
    agent = _make_agent(budget_rupees=1000, threshold_rupees=300)

    # Exactly at threshold (₹300) is auto-approved
    at_threshold = evaluate_policy(
        agent=agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(300),
        token_jti="jti-123",
    )
    assert at_threshold.decision == "approved"
    assert at_threshold.remaining_budget_paise == rupees_to_paise(700)

    # Above threshold (₹400) requires human approval
    above_threshold = evaluate_policy(
        agent=agent,
        action="store:buy",
        required_scope="shop:buy",
        amount_paise=rupees_to_paise(400),
        token_jti="jti-123",
    )
    assert above_threshold.decision == "pending_approval"
    assert above_threshold.remaining_budget_paise == rupees_to_paise(600)
