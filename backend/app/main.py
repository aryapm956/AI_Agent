"""FastAPI application entrypoint, CORS configuration, and agent manifest."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db
from app.routers import agents, approvals, audit, memory, sandbox, store
from app.utils.exceptions import register_exception_handlers


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite tables on application startup."""
    init_db()
    yield


def create_app() -> FastAPI:
    """Create and configure the AgentPass FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "AgentPass is an identity, authorization, spending-control, human-approval, "
            "and real-time audit monitoring backend for AI agents."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(agents.router)
    app.include_router(store.router)
    app.include_router(approvals.router)
    app.include_router(memory.router)
    app.include_router(audit.router)
    app.include_router(sandbox.router)

    @app.get("/health", tags=["Health"], summary="Health check endpoint")
    def health_check() -> dict[str, str]:
        return {"status": "ok", "service": "agentpass"}

    @app.get(
        "/.well-known/agent.json",
        tags=["Agent Manifest"],
        summary="Machine-readable AI agent manifest for the demo store",
    )
    def agent_manifest() -> dict[str, Any]:
        """Describe the demo store endpoints, authentication, and schemas for AI agents."""
        return {
            "name": "AgentPass Demo Store",
            "description": "A sandbox store protected by AgentPass",
            "version": "1.0",
            "currency": "INR",
            "auth": "bearer_jwt",
            "authentication": {
                "type": "Bearer",
                "header": "Authorization",
                "format": "Authorization: Bearer <AGENT_JWT>",
            },
            "tools": [
                {
                    "name": "list_items",
                    "method": "GET",
                    "path": "/store/items",
                    "endpoint": "/store/items",
                    "scope": "shop:read",
                    "required_scope": "shop:read",
                    "description": "List available store products and their prices in INR",
                    "response_example": [
                        {
                            "id": "item_1",
                            "name": "Notebook",
                            "description": "Hardcover ruled notebook",
                            "price": 200.0,
                            "category": "stationery",
                            "available_stock": 100,
                        }
                    ],
                },
                {
                    "name": "buy_item",
                    "method": "POST",
                    "path": "/store/buy",
                    "endpoint": "/store/buy",
                    "scope": "shop:buy",
                    "required_scope": "shop:buy",
                    "description": "Request a sandbox purchase evaluated by the AgentPass policy engine",
                    "body": {
                        "item_id": "string",
                        "quantity": "number",
                    },
                    "request_schema": {
                        "type": "object",
                        "required": ["item_id", "quantity"],
                        "properties": {
                            "item_id": {"type": "string"},
                            "quantity": {"type": "integer", "minimum": 1},
                        },
                    },
                    "request_example": {
                        "item_id": "item_1",
                        "quantity": 1,
                    },
                },
                {
                    "name": "memory_get",
                    "method": "GET",
                    "path": "/memory/{key}",
                    "endpoint": "/memory/{key}",
                    "scope": "memory:rw",
                    "required_scope": "memory:rw",
                    "description": "Read a key-value entry from this agent's isolated memory",
                },
                {
                    "name": "memory_put",
                    "method": "PUT",
                    "path": "/memory/{key}",
                    "endpoint": "/memory/{key}",
                    "scope": "memory:rw",
                    "required_scope": "memory:rw",
                    "description": "Create or update a key-value entry in this agent's isolated memory",
                    "request_example": {
                        "value": "Preferred category: stationery",
                    },
                },
            ],
        }

    return app


app = create_app()
