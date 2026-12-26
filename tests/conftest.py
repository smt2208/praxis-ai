"""Offline settings and HTTP fixtures shared by the backend tests."""
import os
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.middleware.rate_limit import limiter
from app.routers import dependencies

_TEST_ENV_DEFAULTS: dict[str, str] = {
    "SECRET_KEY": "test-secret-key-not-for-production-use",
    "POSTGRES_USER": "test_user",
    "POSTGRES_PASSWORD": "test_password",
    "POSTGRES_HOST": "localhost",
    "POSTGRES_DB": "test_db",
    "QDRANT_URL": "http://localhost:6333",
    "OPENAI_API_KEY": "sk-test-placeholder-key",
}

# Test collection may import modules that read settings before fixtures run.
Settings.model_config["env_file"] = None
os.environ.update(_TEST_ENV_DEFAULTS, LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", RESEND_API_KEY="")


@pytest.fixture
def pool():
    return AsyncMock()


@pytest.fixture
def owner(monkeypatch):
    check = AsyncMock(return_value=True)
    monkeypatch.setattr(dependencies, "verify_conversation_ownership", check)
    return check


@pytest.fixture
async def api_client(monkeypatch, pool, owner):
    # Use the production routes without replacing pytest's logging handlers or starting the lifespan.
    with patch("app.core.logging.configure_logging"):
        from app.main import app

    monkeypatch.setitem(app.dependency_overrides, dependencies.get_current_user, lambda: {"id": "user-1"})
    monkeypatch.setitem(app.dependency_overrides, dependencies.get_pool, lambda: pool)
    monkeypatch.setattr(limiter, "enabled", False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
