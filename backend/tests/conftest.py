"""Shared pytest fixtures using an isolated SQLite test database per test."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

# Ensure test secrets are configured before importing app modules.
os.environ["JWT_SECRET_KEY"] = "test-jwt-secret-key-for-pytest-only-32bytes"
os.environ["ADMIN_API_KEY"] = "test-admin-api-key-for-pytest-only"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "1440"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.database import Base, create_db_engine, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from scripts.seed_data import seed_items  # noqa: E402


@pytest.fixture()
def test_db_session_factory(tmp_path: Path):
    """Create a fresh SQLite test database and return its SessionLocal factory."""
    db_path = tmp_path / "test_agentpass.db"
    test_engine = create_db_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(bind=test_engine)
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, expire_on_commit=False
    )

    with TestingSessionLocal() as db:
        seed_items(db)

    try:
        yield TestingSessionLocal
    finally:
        test_engine.dispose()


@pytest.fixture()
def db_session(test_db_session_factory) -> Generator[Session, None, None]:
    """Provide a direct SQLAlchemy session for unit tests."""
    with test_db_session_factory() as db:
        yield db


@pytest.fixture()
def client(test_db_session_factory) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated SQLite test database."""
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        db = test_db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    """Headers required for owner/admin endpoints."""
    return {"X-Admin-Key": os.environ["ADMIN_API_KEY"]}
