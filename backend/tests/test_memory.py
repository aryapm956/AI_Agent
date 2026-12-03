"""Tests for per-agent isolated memory storage."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _create_agent(client: TestClient, admin_headers: dict[str, str], name: str) -> dict:
    resp = client.post(
        "/agents",
        json={
            "name": name,
            "scopes": ["shop:read", "shop:buy"],
            "budget": 500,
            "expires_in_hours": 24,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201
    return resp.json()


def test_memory_crud_and_isolation_between_agents(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    agent_a = _create_agent(client, admin_headers, "Agent Alpha")
    agent_b = _create_agent(client, admin_headers, "Agent Beta")

    headers_a = {"Authorization": f"Bearer {agent_a['token']}"}
    headers_b = {"Authorization": f"Bearer {agent_b['token']}"}

    # Missing key returns 404
    assert client.get("/memory/preferred_category", headers=headers_a).status_code == 404

    # Agent A creates key
    put_a = client.put(
        "/memory/preferred_category",
        json={"value": "Preferred category: stationery"},
        headers=headers_a,
    )
    assert put_a.status_code == 200
    assert put_a.json()["value"] == "Preferred category: stationery"

    # Agent B cannot read Agent A's key under same key name
    assert client.get("/memory/preferred_category", headers=headers_b).status_code == 404

    # Agent B sets same key with its own value without overwriting Agent A
    put_b = client.put(
        "/memory/preferred_category",
        json={"value": "Preferred category: electronics"},
        headers=headers_b,
    )
    assert put_b.status_code == 200

    assert (
        client.get("/memory/preferred_category", headers=headers_a).json()["value"]
        == "Preferred category: stationery"
    )
    assert (
        client.get("/memory/preferred_category", headers=headers_b).json()["value"]
        == "Preferred category: electronics"
    )

    # Agent A updates its own key
    update_a = client.put(
        "/memory/preferred_category",
        json={"value": "Preferred category: books"},
        headers=headers_a,
    )
    assert update_a.status_code == 200
    assert (
        client.get("/memory/preferred_category", headers=headers_a).json()["value"]
        == "Preferred category: books"
    )

    # Admin dashboard can list memory entries for a specific agent
    admin_view = client.get(f"/agents/{agent_a['id']}/memory", headers=admin_headers)
    assert admin_view.status_code == 200
    assert admin_view.json()["agent_id"] == agent_a["id"]
    assert len(admin_view.json()["entries"]) == 1
    assert admin_view.json()["entries"][0]["value"] == "Preferred category: books"


def test_memory_key_and_size_validation(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    agent = _create_agent(client, admin_headers, "Validation Agent")
    headers = {"Authorization": f"Bearer {agent['token']}"}

    # Invalid characters in key
    bad_key = client.put(
        "/memory/bad key!",
        json={"value": "test"},
        headers=headers,
    )
    assert bad_key.status_code == 422

    # Value exceeding 16 KB
    oversized = client.put(
        "/memory/large_entry",
        json={"value": "x" * 20_000},
        headers=headers,
    )
    assert oversized.status_code == 422
