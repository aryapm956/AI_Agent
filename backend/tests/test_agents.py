"""Tests for agent creation, JWT lifecycle, validation, listing, and revocation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.config import get_settings
from app.security import create_agent_jwt, decode_agent_jwt


def test_create_agent_and_jwt_generation(client: TestClient, admin_headers: dict[str, str]) -> None:
    response = client.post(
        "/agents",
        json={
            "name": "Shopping Assistant",
            "scopes": ["shop:read", "shop:buy"],
            "budget": 1000,
            "expires_in_hours": 24,
            "approval_threshold": 300,
        },
        headers=admin_headers,
    )
    assert response.status_code == 201
    data = response.json()

    assert data["name"] == "Shopping Assistant"
    assert data["scopes"] == ["shop:read", "shop:buy"]
    assert data["total_budget"] == 1000.0
    assert data["spent_amount"] == 0.0
    assert data["reserved_pending_amount"] == 0.0
    assert data["remaining_budget"] == 1000.0
    assert data["approval_threshold"] == 300.0
    assert data["status"] == "active"
    assert data["revoked"] is False
    assert isinstance(data["token"], str) and len(data["token"]) > 20

    # Verify generated JWT claims
    decoded = decode_agent_jwt(data["token"])
    assert decoded.sub == data["id"]
    assert decoded.name == "Shopping Assistant"
    assert decoded.scopes == ["shop:read", "shop:buy"]
    assert decoded.budget == 1000.0
    assert decoded.jti


def test_list_agents_never_exposes_tokens(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    client.post(
        "/agents",
        json={
            "name": "Agent One",
            "scopes": ["shop:read"],
            "budget": 500,
            "expires_in_hours": 12,
        },
        headers=admin_headers,
    )

    resp = client.get("/agents", headers=admin_headers)
    assert resp.status_code == 200
    agents = resp.json()
    assert len(agents) == 1
    assert "token" not in agents[0]
    assert "token_jti" not in agents[0]
    assert agents[0]["remaining_budget"] == 500.0


def test_agent_creation_validation_errors(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    bad_payloads = [
        {"name": "   ", "scopes": ["shop:read"], "budget": 100, "expires_in_hours": 1},
        {"name": "A", "scopes": ["admin:root"], "budget": 100, "expires_in_hours": 1},
        {"name": "A", "scopes": ["shop:read"], "budget": 0, "expires_in_hours": 1},
        {"name": "A", "scopes": ["shop:read"], "budget": 100, "expires_in_hours": -5},
        {
            "name": "A",
            "scopes": ["shop:read"],
            "budget": 100,
            "expires_in_hours": 1,
            "approval_threshold": -10,
        },
    ]
    for payload in bad_payloads:
        resp = client.post("/agents", json=payload, headers=admin_headers)
        assert resp.status_code == 422


def test_invalid_expired_and_revoked_tokens_rejected(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # 1. Invalid token
    resp = client.get("/store/items", headers={"Authorization": "Bearer not.a.valid.jwt"})
    assert resp.status_code == 401

    # 2. Tampered signature
    created = client.post(
        "/agents",
        json={
            "name": "Temp Agent",
            "scopes": ["shop:read", "shop:buy"],
            "budget": 1000,
            "expires_in_hours": 24,
        },
        headers=admin_headers,
    ).json()

    tampered = jwt.encode(
        {"sub": created["id"], "name": "Temp Agent", "scopes": ["shop:read"], "budget": 1000},
        "wrong-secret-key-at-least-32-bytes-long",
        algorithm="HS256",
    )
    assert client.get("/store/items", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    # 3. Expired token
    settings = get_settings()
    expired_token, _ = create_agent_jwt(
        agent_id=created["id"],
        name="Temp Agent",
        scopes=["shop:read"],
        budget_rupees=1000,
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    # Ensure JWT exp is definitely in the past
    assert settings.jwt_algorithm == "HS256"
    assert (
        client.get("/store/items", headers={"Authorization": f"Bearer {expired_token}"}).status_code
        == 401
    )

    # 4. Revoked agent rejection
    revoke_resp = client.post(f"/agents/{created['id']}/revoke", headers=admin_headers)
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["revoked"] is True

    after_revoke = client.get(
        "/store/items", headers={"Authorization": f"Bearer {created['token']}"}
    )
    assert after_revoke.status_code == 401
    assert "revoked" in after_revoke.json()["detail"].lower()


def test_admin_endpoints_require_valid_admin_key(client: TestClient) -> None:
    assert client.get("/agents").status_code == 401
    assert client.get("/agents", headers={"X-Admin-Key": "wrong-key"}).status_code == 401
    assert client.get("/approvals").status_code == 401
    assert client.get("/audit").status_code == 401
    assert client.post("/sandbox/run").status_code == 401


def test_delete_agent_removes_agent_and_preserves_audit_history(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    created = client.post(
        "/agents",
        json={
            "name": "Disposable Agent",
            "scopes": ["shop:read", "shop:buy", "memory:rw"],
            "budget": 1000,
            "expires_in_hours": 24,
        },
        headers=admin_headers,
    ).json()
    agent_id = created["id"]
    agent_headers = {"Authorization": f"Bearer {created['token']}"}

    # Generate purchase, memory, and revocation before deletion
    assert (
        client.post(
            "/store/buy",
            json={"item_id": "item_1", "quantity": 1},
            headers=agent_headers,
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/memory/note",
            json={"value": "hello"},
            headers=agent_headers,
        ).status_code
        == 200
    )
    assert client.post(f"/agents/{agent_id}/revoke", headers=admin_headers).status_code == 200

    delete_resp = client.delete(f"/agents/{agent_id}", headers=admin_headers)
    assert delete_resp.status_code == 200
    assert delete_resp.json()["deleted"] is True
    assert delete_resp.json()["id"] == agent_id

    # Agent no longer listed, and second delete returns 404
    assert all(a["id"] != agent_id for a in client.get("/agents", headers=admin_headers).json())
    assert client.delete(f"/agents/{agent_id}", headers=admin_headers).status_code == 404

    # Audit logs are preserved with agent_name + new agent:delete entry
    audit = client.get("/audit", headers=admin_headers).json()
    actions = [row["action"] for row in audit["items"]]
    assert "agent:delete" in actions
    assert "agent:revoke" in actions
    assert "store:buy" in actions
    assert any(
        row["action"] == "agent:delete" and row["agent_name"] == "Disposable Agent"
        for row in audit["items"]
    )
