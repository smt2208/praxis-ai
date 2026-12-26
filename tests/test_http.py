"""Public HTTP contracts, middleware and memory controls."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.middleware.rate_limit import rate_limit_handler
from app.routers import health, memory
from app.routers.dependencies import get_current_user


async def test_operation_inventory(api_client):
    schema = await api_client.get("/openapi.json")
    paths = schema.json()["paths"]
    operations = {(method, path) for path, methods in paths.items() for method in methods}
    expected = {
        ("get", "/health"),
        ("get", "/api/v1/auth/me"),
        ("patch", "/api/v1/auth/profile"),
        ("post", "/api/v1/chat"),
        ("get", "/api/v1/conversations"),
        ("post", "/api/v1/conversations"),
        ("get", "/api/v1/conversations/{conversation_id}/messages"),
        ("get", "/api/v1/conversations/{conversation_id}/documents"),
        ("delete", "/api/v1/conversations/{conversation_id}"),
        ("post", "/api/v1/ingest"),
        ("post", "/api/v1/ingest/file"),
        ("patch", "/api/v1/memory/toggle"),
        ("delete", "/api/v1/memory"),
    }
    for action in ("register", "login", "logout", "refresh", "verify-email", "forgot-password", "reset-password"):
        expected.add(("post", f"/api/v1/auth/{action}"))
    assert operations == expected


@pytest.mark.parametrize(("qdrant", "status"), [("ok", 200), ("error: unavailable", 503)])
async def test_health_and_request_id(api_client, monkeypatch, qdrant, status):
    monkeypatch.setattr(health, "check_qdrant_health", AsyncMock(return_value=qdrant))
    response = await api_client.get("/health", headers={"X-Request-ID": "test-id"})
    assert response.headers["X-Request-ID"] == "test-id"
    assert response.status_code == status
    assert response.json() == {"database": "ok", "qdrant": qdrant, "status": "healthy" if status == 200 else "degraded"}


async def test_invalid_credentials(api_client, monkeypatch):
    from app.main import app

    monkeypatch.delitem(app.dependency_overrides, get_current_user)
    response = await api_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid-token"})
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired token."}


def test_rate_limit_response():
    response = rate_limit_handler(MagicMock(), MagicMock())
    assert response.status_code == 429
    assert response.headers["content-type"] == "application/json"
    assert b'"detail"' in bytes(response.body)


async def test_memory_operations_are_user_scoped(api_client, monkeypatch, pool):
    toggle, clear = AsyncMock(), MagicMock()
    monkeypatch.setattr(memory, "set_memory_enabled", toggle)
    monkeypatch.setattr(memory, "delete_all_memories", clear)
    response = await api_client.patch("/api/v1/memory/toggle", json={"enabled": False})
    assert response.json()["memory_enabled"] is False
    toggle.assert_awaited_once_with(pool, "user-1", False)
    assert (await api_client.delete("/api/v1/memory")).status_code == 200
    clear.assert_called_once_with("user-1")
