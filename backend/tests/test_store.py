"""Tests for manifest, demo store items, purchases, price tampering, and concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient


def _create_agent(
    client: TestClient,
    admin_headers: dict[str, str],
    *,
    scopes: list[str] | None = None,
    budget: float = 1000,
    threshold: float = 300,
) -> dict:
    resp = client.post(
        "/agents",
        json={
            "name": "Store Test Agent",
            "scopes": scopes if scopes is not None else ["shop:read", "shop:buy"],
            "budget": budget,
            "expires_in_hours": 24,
            "approval_threshold": threshold,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201
    return resp.json()


def test_well_known_agent_manifest(client: TestClient) -> None:
    resp = client.get("/.well-known/agent.json")
    assert resp.status_code == 200
    manifest = resp.json()
    assert manifest["name"] == "AgentPass Demo Store"
    endpoints = {tool["endpoint"] for tool in manifest["tools"]}
    assert "/store/items" in endpoints
    assert "/store/buy" in endpoints


def test_openapi_docs_and_health_endpoints(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/store/buy" in openapi.json()["paths"]


def test_scope_validation_on_store_endpoints(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    read_only = _create_agent(client, admin_headers, scopes=["shop:read"])
    headers = {"Authorization": f"Bearer {read_only['token']}"}

    items_resp = client.get("/store/items", headers=headers)
    assert items_resp.status_code == 200
    assert len(items_resp.json()) == 6

    buy_resp = client.post(
        "/store/buy",
        json={"item_id": "item_1", "quantity": 1},
        headers=headers,
    )
    assert buy_resp.status_code == 403
    assert "shop:buy" in buy_resp.json()["detail"]


def test_demo_sequence_200_900_400_and_revoke(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # 1. Create agent with ₹1,000 budget & ₹300 threshold
    agent = _create_agent(client, admin_headers, budget=1000, threshold=300)
    agent_headers = {"Authorization": f"Bearer {agent['token']}"}

    # 2-3. Buy ₹200 Notebook -> approved
    buy_notebook = client.post(
        "/store/buy",
        json={"item_id": "item_1", "quantity": 1},
        headers=agent_headers,
    )
    assert buy_notebook.status_code == 200
    nb_data = buy_notebook.json()
    assert nb_data["status"] == "approved"
    assert nb_data["result"] == "approved"
    assert nb_data["amount"] == 200.0
    assert nb_data["remaining_budget"] == 800.0

    # 4-5. Attempt ₹900 Laptop -> denied (only ₹800 remains)
    buy_laptop = client.post(
        "/store/buy",
        json={"item_id": "item_2", "quantity": 1},
        headers=agent_headers,
    )
    assert buy_laptop.status_code == 200
    lp_data = buy_laptop.json()
    assert lp_data["status"] == "denied"
    assert lp_data["result"] == "denied"
    assert lp_data["amount"] == 900.0
    assert "budget" in lp_data["reason"].lower()

    # 6-7. Attempt ₹400 Keyboard -> pending_approval (exceeds ₹300 threshold, <= ₹800 remaining)
    buy_keyboard = client.post(
        "/store/buy",
        json={"item_id": "item_3", "quantity": 1},
        headers=agent_headers,
    )
    assert buy_keyboard.status_code == 200
    kb_data = buy_keyboard.json()
    assert kb_data["status"] == "pending_approval"
    assert kb_data["result"] == "pending_approval"
    assert kb_data["approval_id"] is not None
    assert kb_data["amount"] == 400.0

    # 8. Owner approves the pending keyboard purchase
    approvals = client.get("/approvals", headers=admin_headers).json()
    assert len(approvals) == 1
    approval_id = approvals[0]["id"]
    assert approval_id == kb_data["approval_id"]
    decision_resp = client.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "Approved for workstation setup"},
        headers=admin_headers,
    )
    assert decision_resp.status_code == 200
    assert decision_resp.json()["status"] == "approved"
    assert decision_resp.json()["remaining_budget"] == 400.0

    # 9. Audit log records complete sequence
    audit = client.get(
        "/audit", params={"agent_id": agent["id"]}, headers=admin_headers
    ).json()
    actions_and_results = [(row["action"], row["result"]) for row in audit["items"]]
    assert ("approval:approve", "approved") in actions_and_results
    assert ("store:buy", "pending_approval") in actions_and_results
    assert ("store:buy", "denied") in actions_and_results
    assert ("store:buy", "approved") in actions_and_results

    # 10-12. Owner revokes agent -> next purchase denied (401 per API contract)
    revoke = client.post(f"/agents/{agent['id']}/revoke", headers=admin_headers)
    assert revoke.status_code == 200

    after_revoke = client.post(
        "/store/buy",
        json={"item_id": "item_1", "quantity": 1},
        headers=agent_headers,
    )
    assert after_revoke.status_code == 401
    assert "revoked" in after_revoke.json()["detail"].lower()


def test_price_tampering_prevented(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    agent = _create_agent(client, admin_headers, budget=1000, threshold=1000)
    headers = {"Authorization": f"Bearer {agent['token']}"}

    # Client sends fake price=1 in body; backend must calculate 900 * 1 from DB
    resp = client.post(
        "/store/buy",
        json={"item_id": "item_2", "quantity": 1, "price": 1, "amount": 1},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["amount"] == 900.0
    assert data["remaining_budget"] == 100.0


def test_concurrent_purchases_cannot_exceed_budget(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # Budget ₹500, Mouse costs ₹250 -> at most 2 purchases can succeed across 5 concurrent calls
    agent = _create_agent(client, admin_headers, budget=500, threshold=500)
    headers = {"Authorization": f"Bearer {agent['token']}"}

    def _buy_once(_idx: int) -> str:
        r = client.post(
            "/store/buy",
            json={"item_id": "item_5", "quantity": 1},
            headers=headers,
        )
        assert r.status_code == 200
        return r.json()["status"]

    with ThreadPoolExecutor(max_workers=5) as pool:
        statuses = list(pool.map(_buy_once, range(5)))

    assert statuses.count("approved") == 2
    assert statuses.count("denied") == 3

    agents = client.get("/agents", headers=admin_headers).json()
    assert agents[0]["spent_amount"] == 500.0
    assert agents[0]["remaining_budget"] == 0.0
