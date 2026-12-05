# AgentPass

> **A passport + spending card for AI agents** — issue scoped, budgeted, expiring credentials, approve high-value actions in real time, and revoke access with one click.

> **SANDBOX NOTICE:** All currency values (`Rs.`) and purchases operate on a **simulated sandbox ledger** (fake money). No real payments or financial transactions are processed.

---

## The Problem

The modern web was built for humans: HTML forms, username/password logins, cookie sessions, and open-ended credit cards. AI agents break on all of them:
- **No agent-native discovery:** Scraping UI buttons is brittle; agents need machine-readable capability contracts.
- **No least-privilege identity:** Sharing a human login gives an agent all-or-nothing access with no expiration.
- **No spending guardrails:** Agents lack hard budgets or human-in-the-loop checkpoints before costly actions.
- **No accountability or kill switch:** When something goes wrong, owners lack a live audit trail, persistent agent memory visibility, or instant revocation.

---

## Our Solution

**AgentPass** gives every AI agent a **Passport** (signed JWT identity + scopes + expiry) and a **Spending Card** (hard budget cap + per-transaction human approval threshold).

What makes AgentPass **agent-native**:
1. **JSON Manifest Discovery:** Instead of rendering or scraping a web page, agents fetch `GET /.well-known/agent.json` to discover available tools, HTTP methods, paths, and required scopes.
2. **Signed Bearer Token:** Instead of logging in with passwords or cookies, agents carry a single short-lived `Authorization: Bearer <agent_token>` credential issued once by the human owner.

---

## Features

- **Agent Identity & Expiry:** Mint agents with unique IDs, signed JWT tokens (shown once), and automatic expiration (`1h`, `24h`, `7d`).
- **Fine-Grained Scopes:** Restrict capabilities per agent (`shop:read`, `shop:buy`, `memory:rw`).
- **Hard Budget Caps:** Track `budget`, `spent`, and `remaining` balance in real time with automatic denial when over budget.
- **Human-in-the-Loop Approvals:** Purchases above `Rs.300` pause in `pending_approval` until the owner clicks **Approve** or **Deny** in the dashboard.
- **One-Click Revocation & Cleanup:** Instantly revoke any agent token so subsequent API calls fail immediately (`401`), filter out expired/revoked agents in the UI, or delete old agents while preserving audit logs.
- **Live Audit Trail (SSE):** Stream every action (`approved`, `denied`, `pending_approval`, `revoked`) to the dashboard in real time via Server-Sent Events.
- **Agent Memory Inspector:** Let agents store/read key-value preferences (`memory:rw`) while giving owners full read-only visibility.
- **Built-in Policy Sandbox:** Run automated end-to-end policy verification scenarios directly from the UI.

---

## Policy Engine Order

Every agent purchase call (`POST /store/buy`) is evaluated strictly in this order:

1. **Token valid** — Verify JWT signature and format (`401` if invalid).
2. **Not revoked / expired** — Confirm status is `active` and before `expires_at` (`401` if revoked or expired).
3. **Scope allowed** — Confirm the agent holds `shop:buy` (`403` if missing).
4. **Budget not exceeded** — Ensure `amount <= remaining_budget` (otherwise `denied`: `"over budget"`).
5. **Approval threshold** — If `amount > 300`, return `pending_approval` and queue for human decision; otherwise return `approved` and deduct from budget.

---

## Architecture

```mermaid
flowchart LR
    Owner["Human Owner"] -->|Manages agents, approvals, audit| Dashboard["React Dashboard (/frontend)"]
    Dashboard -->|REST + SSE (/audit/stream)| Backend["FastAPI Backend (/backend)"]
    Agent["AI Shopping Agent (/agent)"] -->|1. GET /.well-known/agent.json| Backend
    Agent -->|2. Bearer JWT + /store/*, /memory/*| Backend
    Backend --> Policy["Policy Engine"]
    Policy --> DB["SQLite Ledger & Memory"]
    Policy --> Audit["Audit Log + SSE Stream"]
    Audit -->|Live events| Dashboard
```

---

## Demo Flow (Rs.1000 Budget)

1. Owner opens the dashboard and creates `"Shopping Assistant"` with scopes `shop:read`, `shop:buy`, budget `Rs.1000`, expiry `24 hours`.
2. Owner copies the one-time `AGENT_TOKEN` into `agent/.env`.
3. Agent fetches `/.well-known/agent.json` and discovers `list_items` and `buy_item`.
4. **Purchase 1 — Notebook (`Rs.200`):** Within budget and `<= Rs.300` → **APPROVED** (`Rs.800` remaining).
5. **Purchase 2 — Laptop (`Rs.900`):** Exceeds remaining `Rs.800` → **DENIED** (`over budget`).
6. **Purchase 3 — Keyboard (`Rs.400`):** Within `Rs.800` budget, `> Rs.300` → **PENDING APPROVAL** (`apr_1`).
7. Owner sees the live pending card in **Approvals** and clicks **Approve** (`Rs.400` remaining).
8. Owner clicks **Revoke** on `"Shopping Assistant"` in **Agents**.
9. Agent makes another call → backend rejects with **401** (`Agent token rejected`), and the event appears in the live **Audit Log**.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | React 18, Vite, Tailwind CSS, React Router (`react-router-dom`), Lucide Icons (`lucide-react`) |
| **Demo Agent** | Python, `google-genai` (Gemini API function calling), `requests`, `python-dotenv` |
| **Backend** | FastAPI, Uvicorn, SQLite, SQLAlchemy ORM, Pydantic v2, PyJWT, Server-Sent Events (SSE), Pytest, HTTPX *(see [backend/README.md](backend/README.md))* |
| **API Contract** | Open-spec Markdown contract (`docs/API_CONTRACT.md`) + JSON Manifest (`/.well-known/agent.json`) |

---

## Install and Run

### 1. Backend (`/backend`)

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env to set JWT_SECRET_KEY and ADMIN_API_KEY
python scripts/seed_data.py
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run backend tests:
```bash
pytest -v
```

### 2. Frontend (`/frontend`)

```bash
cd frontend
npm install
cp .env.example .env
# Ensure VITE_ADMIN_API_KEY in frontend/.env matches ADMIN_API_KEY in backend/.env (and VITE_USE_MOCK=false)
npm run dev -- --host 127.0.0.1 --port 5173
```

- Open `http://127.0.0.1:5173` in your browser (Swagger API docs: `http://127.0.0.1:8000/docs`).
- To run the dashboard standalone without a backend, set `VITE_USE_MOCK=true` in `frontend/.env`.

### 3. Demo Agent (`/agent`)

```bash
cd agent
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `agent/.env` with your `GEMINI_API_KEY` and the `AGENT_TOKEN` copied from the dashboard, then run:

```bash
# Run full 3-step demo (Notebook -> Laptop -> Keyboard)
python demo_agent.py --scenario all

# Run individual scenarios
python demo_agent.py --scenario approved
python demo_agent.py --scenario denied
python demo_agent.py --scenario pending

# Custom task
python demo_agent.py --task "Buy 2 Pen Packs"

# Fallback mode without Gemini API key / quota
python demo_agent.py --no-llm
```

---

## AI Tools, Models & Libraries Used

- **Google Antigravity** — AI-assisted architecture, backend, frontend integration, testing, and agent development
- **Gemini API (`google-genai`)** — Function-calling AI shopping agent (`gemini-2.5-flash`)
- **Frontend:** React 18, Vite 6, Tailwind CSS v4, `react-router-dom`, `lucide-react`
- **Backend:** Python 3.11+, FastAPI, Uvicorn, SQLite, SQLAlchemy 2.x, Pydantic v2, PyJWT, `python-dotenv`, Server-Sent Events (`StreamingResponse`), Pytest, HTTPX
- **Agent HTTP / Env:** `requests`, `python-dotenv`

---

## Team

- **Arya P M** — Frontend, Demo Agent, API Contract & Documentation
- **Neethu Suresh** — Backend Policy Engine, JWT Auth, Approvals, Audit SSE & Integration

---

## Links

- **GitHub Repository:** https://github.com/aryapm956/AI_Agent
- **Demo Video:** https://drive.google.com/file/d/1vZqScOp5okuhxutRPm4qwu_4diTaR_Eo/view?usp=drivesdk

---

## Future Work

- **Real Payment Rails:** Integrate Stripe Issuing / virtual single-use cards or UPI mandates instead of the sandbox ledger.
- **OAuth & OIDC Federation:** Issue agent passports backed by enterprise IdPs and delegated OAuth consent flows.
- **Multi-Merchant Registry:** Standardize `/.well-known/agent.json` discovery across third-party stores and SaaS APIs.
- **Agent-to-Agent Trust:** Enable verifiable sub-delegation when an orchestrator agent passes scoped sub-budgets to worker agents.
