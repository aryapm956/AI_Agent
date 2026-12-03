# AgentPass Backend

**AgentPass** is an identity, authorization, spending-control, human-approval, and real-time audit monitoring system for AI agents.

It sits as a mandatory security and policy enforcement layer between an AI shopping agent and a sandbox online store. The AI agent and frontend dashboard are never trusted to calculate budgets, enforce permissions, or declare purchases approved—the backend is the single source of truth.

---

## 1. What AgentPass Solves

Autonomous AI agents given API access or payment capabilities introduce real risks:
- **Unbounded spending** or prompt-injection-induced purchases.
- **Over-privileged credentials** without granular scopes or short-lived expiry.
- **No kill switch** when an agent misbehaves or is no longer needed.
- **Lack of human-in-the-loop oversight** for high-value actions.
- **Missing audit trails** and opaque decision making.

AgentPass solves these with signed JWT agent identities, database-backed revocation, scope-based access control, integer-paise budget enforcement with pending-fund reservation, threshold-based human approvals, isolated per-agent memory, and live Server-Sent Events (SSE) audit streaming.

---

## 2. Backend Architecture

```mermaid
flowchart LR
    Frontend["Owner Dashboard (React + Vite)"] -->|"X-Admin-Key"| AdminAPI["Admin Routers (/agents, /approvals, /audit, /sandbox)"]
    Frontend -->|"EventSource + Single-Use Ticket"| SSE["GET /audit/stream (SSE)"]
    AIAgent["AI Shopping Agent (Gemini)"] -->|"GET /.well-known/agent.json"| Manifest["Agent Manifest"]
    AIAgent -->|"Authorization: Bearer JWT"| StoreAPI["Store & Memory Routers (/store/*, /memory/*)"]

    AdminAPI --> Services["Services Layer (token, approval, audit)"]
    StoreAPI --> AuthDep["JWT + DB Revocation + Scope Check"]
    AuthDep --> Policy["Core Policy Engine"]
    Policy --> PurchaseSvc["Purchase & Ledger Service"]
    PurchaseSvc --> SQLite[("SQLite (Integer Paise Ledger)")]
    Services --> SQLite
    PurchaseSvc -->|"Post-Commit"| Broadcaster["AuditBroadcaster"]
    Services -->|"Post-Commit"| Broadcaster
    Broadcaster --> SSE
```

---

## 3. Technology Stack

- **Python 3.11+** (tested on Python 3.14)
- **FastAPI** — REST API, OpenAPI/Swagger docs, CORS, dependency injection
- **SQLite + SQLAlchemy 2.x** — relational persistence with `BEGIN IMMEDIATE` write serialization
- **Pydantic v2** — strict request/response validation
- **PyJWT** — HS256 signed JWT authentication with `jti`, `sub`, `scopes`, `exp`, `iat`
- **Uvicorn** — ASGI server
- **Pytest + HTTPX** — automated unit, concurrency, and API integration tests
- **python-dotenv** — environment variable loading
- **Server-Sent Events (SSE)** — via FastAPI `StreamingResponse` + asyncio subscriber queues

---

## 4. Folder Structure

```text
backend/
├── app/
│   ├── main.py                  # FastAPI app, CORS, lifespan, /.well-known/agent.json
│   ├── config.py                # Env configuration, supported scopes, defaults
│   ├── database.py              # SQLite engine, WAL/FK pragmas, UTCDateTime, BEGIN IMMEDIATE
│   ├── models.py                # SQLAlchemy ORM models
│   ├── schemas.py               # Pydantic schemas & rupees <-> integer paise converters
│   ├── security.py              # JWT creation/verification, admin key check, SSE tickets
│   ├── dependencies.py          # AuthN/AuthZ FastAPI dependencies + denial auditing
│   ├── routers/
│   │   ├── agents.py            # POST/GET /agents, revoke, admin agent memory view
│   │   ├── store.py             # GET /store/items, POST /store/buy
│   │   ├── approvals.py         # GET /approvals, POST /approvals/{id}/decision
│   │   ├── memory.py            # GET/PUT /memory/{key}
│   │   ├── audit.py             # GET /audit, POST /audit/stream-ticket, GET /audit/stream
│   │   └── sandbox.py           # POST /sandbox/run
│   ├── services/
│   │   ├── policy_engine.py     # 5-rule deterministic policy evaluator
│   │   ├── token_service.py     # Agent creation, budget summary, revocation
│   │   ├── audit_service.py     # Audit persistence & post-commit SSE broadcaster
│   │   ├── purchase_service.py  # Server-side pricing, stock check, sandbox ledger
│   │   └── approval_service.py  # Atomic human approval/denial & budget release
│   └── utils/
│       └── exceptions.py        # Typed domain exceptions & consistent JSON error responses
├── scripts/
│   └── seed_data.py             # Idempotent catalog seeder
├── tests/
│   ├── conftest.py
│   ├── test_agents.py
│   ├── test_policy_engine.py
│   ├── test_store.py
│   ├── test_approvals.py
│   ├── test_memory.py
│   └── test_audit.py
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
└── run.py
```

---

## 5. Database Design

All monetary columns (`total_budget`, `spent_amount`, `approval_threshold`, `price`, `total_amount`, `amount`) are stored as **integer paise** (`1 INR = 100 paise`) to prevent floating-point rounding drift. API inputs and outputs convert cleanly to/from rupees (`INR`).

- **`agents`**: Agent UUID, name, JSON scopes, `total_budget`, `spent_amount`, `approval_threshold` (default ₹300 = `30000` paise), `expires_at`, `revoked`, `revoked_at`, unique `token_jti`.
- **`items`**: Demo store catalog (`id`, unique `name`, `description`, `price`, `category`, `available_stock`).
- **`purchases`**: Sandbox ledger (`id`, `agent_id`, `item_id`, `quantity`, `total_amount`, `status`: `approved` | `denied` | `pending_approval`).
- **`approvals`**: Human approval queue linked 1:1 with pending purchases (`status`: `pending` | `approved` | `denied`, `decision`, `reason`, `decided_at`).
- **`audit_logs`**: Immutable log of every auth, policy, purchase, memory, revocation, and approval decision (`agent_id`, `agent_name`, `action`, `amount`, `result`, `reason`, `timestamp`, `metadata`).
- **`agent_memory`**: Isolated key-value store with `UniqueConstraint("agent_id", "key")` so keys are scoped per agent.

---

## 6. API Contract & Endpoints

### Authentication Headers

| Caller Type | Header / Auth Mechanism | Used On |
|---|---|---|
| **Owner Dashboard (Admin)** | `X-Admin-Key: <ADMIN_API_KEY>` | `/agents*`, `/approvals*`, `/audit`, `/audit/stream-ticket`, `/sandbox/run` |
| **SSE EventSource** | `?ticket=<single_use_ticket>` (or `X-Admin-Key` header) | `/audit/stream` |
| **AI Agent** | `Authorization: Bearer <AGENT_JWT>` | `/store/*`, `/memory/*` |
| **Public** | None | `/health`, `/.well-known/agent.json`, `/docs`, `/redoc`, `/openapi.json` |

> [!WARNING]
> **Hackathon Security Note**: Passing `ADMIN_API_KEY` from a browser frontend (`VITE_ADMIN_API_KEY`) is strictly for hackathon/demo convenience. Before production deployment, replace the static `ADMIN_API_KEY` with proper owner authentication (OAuth/OIDC + HttpOnly session cookies or short-lived user JWTs).

### Endpoint Summary

#### Public & Discovery
- `GET /health` → `{"status": "ok", "service": "agentpass"}`
- `GET /.well-known/agent.json` → Machine-readable store manifest for AI agents (`list_items`, `buy_item`, `get_memory`, `set_memory`).

#### Agents (Admin: `X-Admin-Key`)
- `POST /agents` → Create agent & return single-use JWT (`201 Created`)
  - Request:
    ```json
    {
      "name": "Shopping Assistant",
      "scopes": ["shop:read", "shop:buy"],
      "budget": 1000,
      "expires_in_hours": 24,
      "approval_threshold": 300
    }
    ```
  - Supported scopes: `shop:read`, `shop:buy`, `memory:read`, `memory:write`.
  - Response includes `id`, `name`, `scopes`, `total_budget`, `spent_amount`, `reserved_pending_amount`, `remaining_budget`, `approval_threshold`, `created_at`, `expires_at`, `revoked`, `status`, and `token` (returned **only** on creation).
- `GET /agents` → List all agents with live `spent_amount`, `reserved_pending_amount`, `remaining_budget`, and computed `status` (`active` | `expired` | `revoked`). Never returns tokens.
- `POST /agents/{agent_id}/revoke` → Immediately revoke agent, invalidate JWT in DB, block future requests & pending approvals, and log revocation.
- `GET /agents/{agent_id}/memory` → List all memory entries for `{agent_id}` (`agent_id`, `agent_name`, `entries`).

#### Demo Store (Agent JWT)
- `GET /store/items` (requires `shop:read`) → List store products (`id`, `name`, `description`, `price`, `category`, `available_stock`).
- `POST /store/buy` (requires `shop:buy`) → Request sandbox purchase (`{"item_id": "...", "quantity": 1}`).
  - Server always computes `amount = db_item.price * quantity`.
  - Possible responses (`200 OK`):
    - Approved: `{"status": "approved", "purchase_id": "...", "amount": 200.0, "remaining_budget": 800.0, "message": "Purchase approved successfully"}`
    - Denied: `{"status": "denied", "purchase_id": "...", "amount": 900.0, "remaining_budget": 800.0, "reason": "Insufficient remaining budget", "message": "Purchase denied"}`
    - Pending: `{"status": "pending_approval", "purchase_id": "...", "amount": 400.0, "remaining_budget": 400.0, "message": "Human approval required"}`

#### Human Approvals (Admin: `X-Admin-Key`)
- `GET /approvals?status=pending` → List approvals (`pending` by default; supports `approved`, `denied`, `all`).
- `POST /approvals/{approval_id}/decision` → `{"decision": "approve" | "deny", "reason": "..."}`.
  - Can be decided only once (`409 Conflict` on duplicate decision).
  - Approving re-verifies agent is active, unexpired, has sufficient reserved funds, and item has stock, then charges `spent_amount`.
  - Denying marks the purchase `denied` and releases reserved funds immediately.

#### Per-Agent Memory (Agent JWT)
- `GET /memory/{key}` → Fetch isolated memory entry for the authenticated agent (`404` if missing).
- `PUT /memory/{key}` → Upsert `{"value": ...}` (JSON-serializable, max 16 KB, key `^[A-Za-z0-9_.:-]{1,128}$`).

#### Audit Logs & Live SSE (Admin: `X-Admin-Key` or Stream Ticket)
- `GET /audit` → Query audit history newest-first (`agent_id`, `result`, `action`, `limit`, `offset`).
- `POST /audit/stream-ticket` → Returns `{"ticket": "...", "expires_in_seconds": 60}` for safe browser `EventSource` usage.
- `GET /audit/stream?ticket=...` → `text/event-stream` emitting `connected`, `audit`, and `heartbeat` (every 15s) events.

#### Sandbox Testing (Admin: `X-Admin-Key`)
- `POST /sandbox/run` → Executes the 3 core policy scenarios (`In-budget ₹200`, `Over-budget ₹1100`, `Threshold ₹400 > ₹300`) inside isolated in-memory SQLite databases without modifying live data.

### Error Format
All domain and auth errors return consistent JSON:
```json
{
  "detail": "Human-readable error message",
  "error_code": "machine_readable_code"
}
```

---

## 7. JWT Authentication & Policy Engine

### JWT Claims
Each agent token is signed with `JWT_SECRET_KEY` (`HS256`) and carries:
- `sub`: Agent UUID
- `name`: Agent name
- `scopes`: Allowed scopes list
- `budget`: Total budget in INR
- `exp`: Expiration Unix timestamp
- `jti`: Unique token ID stored in SQLite
- `iat`: Issued-at Unix timestamp

Every protected agent request validates the JWT signature and expiry **and** queries SQLite to verify the agent exists, `token_jti` matches, `revoked` is `false`, and `expires_at` is in the future. Raw JWTs are never logged.

### Policy Engine Evaluation Order (`app/services/policy_engine.py`)
1. **Token Validation**: Valid signature, claims, and active `token_jti` match.
2. **Revocation & Expiry**: Agent is not revoked and not expired in SQLite.
3. **Scope Validation**: Agent holds the required scope (`shop:read` or `shop:buy`).
4. **Budget Validation**: `amount <= total_budget - spent_amount - reserved_pending_amount`.
5. **Human Approval Threshold**: If `amount > approval_threshold`, status becomes `pending_approval` (funds reserved); otherwise `approved` (charged immediately).

---

## 8. Approval Workflow & Sandbox Payments

- **Pending Fund Reservation**: A `pending_approval` purchase reserves its `total_amount` so concurrent requests cannot double-spend the remaining budget.
- **SQLite Write Serialization**: Purchase and approval transactions acquire `BEGIN IMMEDIATE` locks before reading balances, preventing race conditions and double-charging.
- **Sandbox Ledger Only**: No real payment gateway is connected. All balances and purchases operate purely on internal paise accounting.

---

## 9. Audit Logging & Real-Time SSE

Every decision writes an `AuditLog` row inside the active transaction. Only **after** `db.commit()` succeeds does `PendingAuditEvent.publish()` push the serialized payload to `AuditBroadcaster`, which notifies all connected `GET /audit/stream` subscribers via thread-safe `loop.call_soon_threadsafe(...)` without polling SQLite.

---

## 10. Setup, Seeding, Running & Testing

### Prerequisites
- Python 3.11+

### 1. Create Virtual Environment & Install Dependencies
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables
```bash
# Copy example config and update secrets
cp .env.example .env
```
Edit `.env`:
```env
DATABASE_URL=sqlite:///./agentpass.db
JWT_SECRET_KEY=replace_with_strong_random_secret
JWT_ALGORITHM=HS256
ADMIN_API_KEY=replace_with_strong_admin_key
ACCESS_TOKEN_EXPIRE_MINUTES=1440
CORS_ORIGINS=http://localhost:5173
```

### 3. Seed Demo Catalog Products
```bash
python scripts/seed_data.py
```
This idempotently inserts:
- `Notebook` (`item-notebook`) — ₹200
- `Laptop` (`item-laptop`) — ₹900
- `Keyboard` (`item-keyboard`) — ₹400
- `Mouse` (`item-mouse`) — ₹250
- `Headphones` (`item-headphones`) — ₹500

### 4. Start the Backend Server
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Interactive OpenAPI docs:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- OpenAPI JSON: `http://localhost:8000/openapi.json`

### 5. Run Automated Pytest Suite
```bash
pytest -v
```

---

## 11. Frontend Integration Instructions

1. Configure `VITE_API_URL=http://localhost:8000` in the React frontend.
2. Add the frontend origin(s) (e.g., `http://localhost:5173` and your deployed URL) to `CORS_ORIGINS` in `.env` (comma-separated).
3. Send `X-Admin-Key` header on owner dashboard calls (`/agents`, `/approvals`, `/audit`, `/audit/stream-ticket`, `/sandbox/run`).
4. For live SSE updates in React:
   ```js
   const res = await fetch(`${VITE_API_URL}/audit/stream-ticket`, {
     method: "POST",
     headers: { "X-Admin-Key": adminKey },
   });
   const { ticket } = await res.json();
   const source = new EventSource(`${VITE_API_URL}/audit/stream?ticket=${encodeURIComponent(ticket)}`);
   source.addEventListener("audit", (event) => {
     const log = JSON.parse(event.data);
     // prepend log to dashboard state
   });
   ```

---

## 12. Deployment Preparation

- Set strong, unique `JWT_SECRET_KEY` and `ADMIN_API_KEY` secrets in the hosting environment (never commit `.env`).
- Set `CORS_ORIGINS` to your deployed frontend origin.
- Run `python scripts/seed_data.py` on startup or deploy release step.
- Start with `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Note: The in-process `AuditBroadcaster` and `StreamTicketStore` are designed for a single-worker deployment (`--workers 1`). For multi-worker production scaling, replace them with Redis Pub/Sub and move from SQLite to PostgreSQL.
