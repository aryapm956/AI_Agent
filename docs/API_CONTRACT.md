# AgentPass API Contract

Single source of truth between the **Frontend**, **Backend**, and **Demo Agent**.
All backend endpoints and frontend mock/real API layers MUST match these paths, methods, headers, and JSON shapes exactly.

- **Base URL:** `http://localhost:8000`
- **Content-Type:** `application/json` (except SSE stream `text/event-stream`)
- **Currency:** Sandbox Rupees (`Rs.`), simulated in-memory / SQLite ledger (no real money).

---

## Authentication

- **Owner Dashboard Endpoints** (`/agents*`, `/approvals*`, `/audit*`, `/memory?agent_id=...`, `/sandbox/run`, `/.well-known/agent.json`):
  No auth required (hackathon simplification).
- **Agent Endpoints** (`/store/*`, `/memory/{key}`):
  Require HTTP header:
  ```http
  Authorization: Bearer <agent_token>
  ```

---

## Policy Engine Evaluation Order

For every agent purchase request (`POST /store/buy`), the backend policy engine evaluates in this exact order:

1. **Token valid** — Signature valid and JWT decodable (`401` if invalid)
2. **Not revoked / expired** — Agent status is `active` and `now < expires_at` (`401` if revoked or expired)
3. **Scope allowed** — Required scope (`shop:buy`) is in token/agent scopes (`403` if missing)
4. **Budget not exceeded** — `amount <= remaining_budget` (otherwise `result: "denied"`, reason `"over budget"`)
5. **Human approval threshold** — `amount > 300` returns `result: "pending_approval"` and creates a pending approval record (otherwise `result: "approved"` and deducts from `remaining_budget`)

---

## Error Format

All `4xx` / `5xx` responses return JSON in this format:

```json
{
  "error": "Descriptive error message"
}
```

### Standard HTTP Status Codes

| Code | Meaning | When used |
| :--- | :--- | :--- |
| `400` | Bad Request | Validation error (e.g., missing required field, invalid quantity/budget, invalid decision) |
| `401` | Unauthorized | Missing, malformed, invalid, expired, or revoked `Authorization: Bearer <agent_token>` |
| `403` | Forbidden | Token is valid & active, but lacks the required scope (e.g., missing `shop:read`, `shop:buy`, or `memory:rw`) |
| `404` | Not Found | Agent ID, item ID, approval ID, or memory key does not exist |

---

## Endpoints

### 1) Create Agent
- **Method & Path:** `POST /agents`
- **Auth:** None (Owner)
- **Request Body:**
```json
{
  "name": "Shopping Assistant",
  "scopes": ["shop:read", "shop:buy"],
  "budget": 1000,
  "expires_in_hours": 24
}
```
- **Response (`201 Created` or `200 OK`):**
```json
{
  "id": "agt_123",
  "name": "Shopping Assistant",
  "scopes": ["shop:read", "shop:buy"],
  "budget": 1000,
  "spent": 0,
  "remaining": 1000,
  "status": "active",
  "expires_at": "2026-12-04T10:00:00Z",
  "token": "<jwt, shown only once>"
}
```

---

### 2) List Agents
- **Method & Path:** `GET /agents`
- **Auth:** None (Owner)
- **Response (`200 OK`):**
```json
[
  {
    "id": "agt_123",
    "name": "Shopping Assistant",
    "scopes": ["shop:read", "shop:buy"],
    "budget": 1000,
    "spent": 200,
    "remaining": 800,
    "status": "active",
    "expires_at": "2026-12-04T10:00:00Z",
    "created_at": "2026-12-03T10:00:00Z"
  }
]
```
`status` is one of: `"active" | "revoked" | "expired"`.

---

### 3) Revoke Agent
- **Method & Path:** `POST /agents/{id}/revoke`
- **Auth:** None (Owner)
- **Response (`200 OK`):**
```json
{
  "id": "agt_123",
  "status": "revoked"
}
```
- **Errors:** `404` if agent not found.

---

### 4) Agent Discovery Manifest
- **Method & Path:** `GET /.well-known/agent.json`
- **Auth:** None
- **Response (`200 OK`):**
```json
{
  "name": "AgentPass Demo Store",
  "version": "1.0",
  "auth": "bearer_jwt",
  "tools": [
    {
      "name": "list_items",
      "method": "GET",
      "path": "/store/items",
      "scope": "shop:read",
      "description": "List products"
    },
    {
      "name": "buy_item",
      "method": "POST",
      "path": "/store/buy",
      "scope": "shop:buy",
      "description": "Buy an item",
      "body": {
        "item_id": "string",
        "quantity": "number"
      }
    },
    {
      "name": "memory_get",
      "method": "GET",
      "path": "/memory/{key}",
      "scope": "memory:rw"
    },
    {
      "name": "memory_put",
      "method": "PUT",
      "path": "/memory/{key}",
      "scope": "memory:rw"
    }
  ]
}
```

---

### 5) List Store Items
- **Method & Path:** `GET /store/items`
- **Auth:** `Authorization: Bearer <agent_token>`
- **Required Scope:** `shop:read`
- **Response (`200 OK`):**
```json
[
  { "id": "item_1", "name": "Notebook", "price": 200 },
  { "id": "item_2", "name": "Laptop", "price": 900 },
  { "id": "item_3", "name": "Keyboard", "price": 400 },
  { "id": "item_4", "name": "Pen Pack", "price": 50 }
]
```
- **Errors:** `401` (invalid/expired/revoked token), `403` (missing `shop:read`).

---

### 6) Buy Store Item
- **Method & Path:** `POST /store/buy`
- **Auth:** `Authorization: Bearer <agent_token>`
- **Required Scope:** `shop:buy`
- **Request Body:**
```json
{
  "item_id": "item_1",
  "quantity": 1
}
```
- **Response (`200 OK`):**
```json
{
  "result": "approved",
  "reason": "within budget",
  "amount": 200,
  "remaining_budget": 800,
  "approval_id": null
}
```
  - `result` is one of: `"approved" | "denied" | "pending_approval"`.
  - `approval_id` is `"apr_1"` (string) when `result === "pending_approval"`, otherwise `null`.
- **Errors:** `400` (invalid quantity), `401` (invalid/expired/revoked token), `403` (missing `shop:buy`), `404` (unknown `item_id`).

---

### 7) List Approvals
- **Method & Path:** `GET /approvals?status=pending`
- **Auth:** None (Owner)
- **Query Parameters:** `status` (optional, e.g. `pending`, `approved`, `denied`; defaults to returning matching or all if omitted)
- **Response (`200 OK`):**
```json
[
  {
    "id": "apr_1",
    "agent_id": "agt_123",
    "agent_name": "Shopping Assistant",
    "item_name": "Keyboard",
    "amount": 400,
    "status": "pending",
    "created_at": "2026-12-03T10:05:00Z"
  }
]
```

---

### 8) Decide Approval
- **Method & Path:** `POST /approvals/{id}/decision`
- **Auth:** None (Owner)
- **Request Body:**
```json
{
  "decision": "approve"
}
```
  - `decision` is `"approve" | "deny"`.
- **Response (`200 OK`):**
```json
{
  "id": "apr_1",
  "status": "approved"
}
```
  - `status` is `"approved" | "denied"`.
- **Side Effects:**
  - If `"approve"`: deducts `amount` from the agent's `remaining` (adds to `spent`) and records an audit entry.
  - If `"deny"`: records a denied audit entry without deducting budget.
- **Errors:** `400` (invalid decision or already decided), `404` (approval not found).

---

### 9) Agent Memory Get & Put
- **Auth:** `Authorization: Bearer <agent_token>`
- **Required Scope:** `memory:rw`

#### Get Key
- **Method & Path:** `GET /memory/{key}`
- **Response (`200 OK`):**
```json
{
  "key": "favorite_brand",
  "value": "Logitech"
}
```
- **Errors:** `401`, `403`, `404` (key not found).

#### Put Key
- **Method & Path:** `PUT /memory/{key}`
- **Request Body:**
```json
{
  "value": "any json"
}
```
- **Response (`200 OK`):**
```json
{
  "key": "favorite_brand",
  "value": "Logitech"
}
```
- **Errors:** `401`, `403`.

---

### 10) Owner Memory View
- **Method & Path:** `GET /memory?agent_id=agt_123`
- **Auth:** None (Owner)
- **Query Parameters:** `agent_id` (required)
- **Response (`200 OK`):**
```json
[
  {
    "key": "favorite_brand",
    "value": "Logitech",
    "updated_at": "2026-12-03T10:06:00Z"
  }
]
```

---

### 11) List Audit Log
- **Method & Path:** `GET /audit?limit=100`
- **Auth:** None (Owner)
- **Query Parameters:** `limit` (optional integer, default `100`)
- **Response (`200 OK`):**
```json
[
  {
    "id": 1,
    "timestamp": "2026-12-03T10:02:00Z",
    "agent_id": "agt_123",
    "agent_name": "Shopping Assistant",
    "action": "buy_item",
    "amount": 200,
    "result": "approved",
    "reason": "within budget"
  }
]
```
`result` is one of: `"approved" | "denied" | "pending_approval" | "revoked"`.

---

### 12) Live Audit Stream (SSE)
- **Method & Path:** `GET /audit/stream`
- **Auth:** None (Owner)
- **Content-Type:** `text/event-stream`
- **Event Payload:** Each SSE `data:` frame contains a single JSON-serialized audit entry matching the object shape in `GET /audit`:
```text
data: {"id": 2, "timestamp": "2026-12-03T10:03:00Z", "agent_id": "agt_123", "agent_name": "Shopping Assistant", "action": "buy_item", "amount": 900, "result": "denied", "reason": "over budget"}

```

---

### 13) Run Policy Sandbox Scenarios
- **Method & Path:** `POST /sandbox/run`
- **Auth:** None (Owner)
- **Response (`200 OK`):**
```json
{
  "scenarios": [
    {
      "name": "In-budget purchase",
      "expected": "approved",
      "actual": "approved",
      "passed": true
    },
    {
      "name": "Over-budget purchase",
      "expected": "denied",
      "actual": "denied",
      "passed": true
    },
    {
      "name": "Needs approval purchase",
      "expected": "pending_approval",
      "actual": "pending_approval",
      "passed": true
    }
  ]
}
```
