"""Tests for audit logging, SSE live updates, stream tickets, and sandbox execution."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.services.audit_service import audit_broadcaster


def test_audit_log_creation_filtering_and_ordering(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    agent = client.post(
        "/agents",
        json={
            "name": "Audit Agent",
            "scopes": ["shop:read", "shop:buy"],
            "budget": 500,
            "expires_in_hours": 24,
            "approval_threshold": 300,
        },
        headers=admin_headers,
    ).json()
    headers = {"Authorization": f"Bearer {agent['token']}"}

    client.get("/store/items", headers=headers)
    client.post("/store/buy", json={"item_id": "item-notebook", "quantity": 1}, headers=headers)
    client.post("/store/buy", json={"item_id": "item-laptop", "quantity": 1}, headers=headers)

    all_logs = client.get(
        "/audit", params={"agent_id": agent["id"]}, headers=admin_headers
    ).json()
    assert all_logs["total"] == 4
    # Newest first: laptop (denied) -> notebook (approved) -> items (approved) -> create (approved)
    assert all_logs["items"][0]["result"] == "denied"
    assert all_logs["items"][0]["amount"] == 900.0
    assert all_logs["items"][-1]["action"] == "agent:create"

    denied_only = client.get(
        "/audit",
        params={"agent_id": agent["id"], "result": "denied"},
        headers=admin_headers,
    ).json()
    assert denied_only["total"] == 1
    assert denied_only["items"][0]["action"] == "store:buy"


def test_sse_stream_ticket_single_use_and_broadcaster(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # Request short-lived single-use ticket
    ticket_resp = client.post("/audit/stream-ticket", headers=admin_headers)
    assert ticket_resp.status_code == 200
    ticket = ticket_resp.json()["ticket"]

    # Reject unauthenticated stream access
    assert client.get("/audit/stream").status_code == 401
    assert client.get("/audit/stream?ticket=invalid").status_code == 401

    # Verify broadcaster delivers published events to subscribed asyncio queues
    async def _verify_pubsub() -> dict:
        loop = asyncio.get_running_loop()
        sub_id, queue = audit_broadcaster.subscribe(loop)
        try:
            audit_broadcaster.publish({"id": "evt-1", "action": "store:buy", "result": "approved"})
            return await asyncio.wait_for(queue.get(), timeout=1.0)
        finally:
            audit_broadcaster.unsubscribe(sub_id)

    received = asyncio.run(_verify_pubsub())
    assert received["id"] == "evt-1"

    # Verify single-use ticket consumption via consume()
    from app.security import stream_ticket_store

    assert stream_ticket_store.consume(ticket) is True
    assert stream_ticket_store.consume(ticket) is False


def test_sandbox_run_executes_real_policy_scenarios_without_side_effects(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # Create a real agent before running sandbox
    real_agent = client.post(
        "/agents",
        json={
            "name": "Real Production Agent",
            "scopes": ["shop:read", "shop:buy"],
            "budget": 1000,
            "expires_in_hours": 24,
        },
        headers=admin_headers,
    ).json()
    before_audit_count = client.get("/audit", headers=admin_headers).json()["total"]

    sandbox_resp = client.post("/sandbox/run", headers=admin_headers)
    assert sandbox_resp.status_code == 200
    data = sandbox_resp.json()

    assert data["overall_status"] == "passed"
    assert data["total_tests"] == 3
    assert data["passed"] == 3
    assert data["failed"] == 0
    assert [r["actual"] for r in data["results"]] == [
        "approved",
        "denied",
        "pending_approval",
    ]

    # Ensure real agent budget and audit logs were completely untouched
    agents = client.get("/agents", headers=admin_headers).json()
    assert len(agents) == 1
    assert agents[0]["id"] == real_agent["id"]
    assert agents[0]["remaining_budget"] == 1000.0
    after_audit_count = client.get("/audit", headers=admin_headers).json()["total"]
    assert after_audit_count == before_audit_count
