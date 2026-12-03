"""Tests for human approvals, budget reservation, budget release, and duplicate guards."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _setup_pending_keyboard(
    client: TestClient, admin_headers: dict[str, str], *, budget: float = 1000
) -> tuple[dict, str]:
    agent = client.post(
        "/agents",
        json={
            "name": "Approval Test Agent",
            "scopes": ["shop:read", "shop:buy"],
            "budget": budget,
            "expires_in_hours": 24,
            "approval_threshold": 300,
        },
        headers=admin_headers,
    ).json()
    agent_headers = {"Authorization": f"Bearer {agent['token']}"}

    buy = client.post(
        "/store/buy",
        json={"item_id": "item-keyboard", "quantity": 1},  # ₹400
        headers=agent_headers,
    )
    assert buy.status_code == 200
    assert buy.json()["status"] == "pending_approval"

    approvals = client.get("/approvals", headers=admin_headers).json()
    assert len(approvals) == 1
    return agent, approvals[0]["id"]


def test_budget_reserved_while_pending_prevents_overspend(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # Budget ₹600 -> pending Keyboard ₹400 reserves ₹400, leaving only ₹200
    agent, _approval_id = _setup_pending_keyboard(client, admin_headers, budget=600)
    agent_headers = {"Authorization": f"Bearer {agent['token']}"}

    agents_list = client.get("/agents", headers=admin_headers).json()
    assert agents_list[0]["reserved_pending_amount"] == 400.0
    assert agents_list[0]["remaining_budget"] == 200.0

    # Attempting to buy ₹250 mouse must be denied because ₹400 is reserved
    buy_mouse = client.post(
        "/store/buy",
        json={"item_id": "item-mouse", "quantity": 1},
        headers=agent_headers,
    )
    assert buy_mouse.status_code == 200
    assert buy_mouse.json()["status"] == "denied"
    assert "budget" in buy_mouse.json()["reason"].lower()


def test_human_denial_releases_reserved_budget(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    agent, approval_id = _setup_pending_keyboard(client, admin_headers, budget=600)
    agent_headers = {"Authorization": f"Bearer {agent['token']}"}

    deny_resp = client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "deny", "reason": "Not needed right now"},
        headers=admin_headers,
    )
    assert deny_resp.status_code == 200
    data = deny_resp.json()
    assert data["status"] == "denied"
    assert data["remaining_budget"] == 600.0

    # Now ₹600 is available again, so ₹250 mouse succeeds!
    buy_mouse = client.post(
        "/store/buy",
        json={"item_id": "item-mouse", "quantity": 1},
        headers=agent_headers,
    )
    assert buy_mouse.status_code == 200
    assert buy_mouse.json()["status"] == "approved"
    assert buy_mouse.json()["remaining_budget"] == 350.0


def test_duplicate_approval_decision_prevented(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    _agent, approval_id = _setup_pending_keyboard(client, admin_headers, budget=1000)

    first = client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "Looks good"},
        headers=admin_headers,
    )
    assert first.status_code == 200

    second = client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "Try double charge"},
        headers=admin_headers,
    )
    assert second.status_code == 409

    # Verify agent was charged exactly once (₹400, not ₹800)
    agents_list = client.get("/agents", headers=admin_headers).json()
    assert agents_list[0]["spent_amount"] == 400.0
    assert agents_list[0]["remaining_budget"] == 600.0


def test_revoked_agent_cannot_have_pending_purchase_approved(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    agent, approval_id = _setup_pending_keyboard(client, admin_headers, budget=1000)

    revoke_resp = client.post(f"/agents/{agent['id']}/revoke", headers=admin_headers)
    assert revoke_resp.status_code == 200

    approve_resp = client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "Try approving revoked agent"},
        headers=admin_headers,
    )
    assert approve_resp.status_code == 409
    assert "revoked" in approve_resp.json()["detail"].lower()


def test_expired_agent_cannot_have_pending_purchase_approved(
    client: TestClient, admin_headers: dict[str, str], test_db_session_factory
) -> None:
    from datetime import timedelta
    from sqlalchemy import select
    from app.database import utc_now
    from app.models import Agent

    agent, approval_id = _setup_pending_keyboard(client, admin_headers, budget=1000)

    # Simulate agent expiry in DB
    with test_db_session_factory() as db:
        db_agent = db.scalar(select(Agent).where(Agent.id == agent["id"]))
        assert db_agent is not None
        db_agent.expires_at = utc_now() - timedelta(minutes=1)
        db.commit()

    approve_resp = client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "Try approving expired agent"},
        headers=admin_headers,
    )
    assert approve_resp.status_code == 409
    assert "expired" in approve_resp.json()["detail"].lower()
