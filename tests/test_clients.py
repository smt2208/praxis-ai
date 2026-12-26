"""Unit tests for shared lazy client factories (LLM, HTTP client, vector store)."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import BaseModel

from app import lifespan
from app.core.http_client import close_http_client, get_http_client
from app.core.llm import clear_llm_caches, get_chat_llm, get_fast_llm, get_structured_llm
from app.integrations.vector_store import build_conversation_filter, check_qdrant_health


class _DummySchema(BaseModel):
    label: str


class TestLLMFactories:
    def test_get_chat_llm_caches_identical_configs(self) -> None:
        clear_llm_caches()
        with patch("app.core.llm.ChatOpenAI") as mock_cls:
            mock_cls.side_effect = lambda **kw: MagicMock(kwargs=kw)
            first = get_chat_llm(temperature=0.2)
            second = get_chat_llm(temperature=0.2)
            third = get_chat_llm(temperature=0.7)

            assert first is second
            assert first is not third
            assert mock_cls.call_count == 2
        clear_llm_caches()

    def test_get_fast_and_structured_llm_delegate_cleanly(self) -> None:
        clear_llm_caches()
        with patch("app.core.llm.ChatOpenAI") as mock_cls:
            instance = MagicMock()
            instance.with_structured_output.return_value = MagicMock(name="structured")
            mock_cls.return_value = instance

            _ = get_fast_llm()
            structured = get_structured_llm(_DummySchema)
            assert structured is instance.with_structured_output.return_value
            instance.with_structured_output.assert_called_once_with(_DummySchema)
        clear_llm_caches()


class TestHttpClient:
    async def test_get_and_close_http_client_lifecycle(self) -> None:
        client1 = get_http_client()
        client2 = get_http_client()
        assert client1 is client2
        assert not client2.is_closed

        await close_http_client()
        assert client1.is_closed

        # Calling get_http_client again after close recreates a fresh client
        client3 = get_http_client()
        assert client3 is not client1
        assert not client3.is_closed
        await close_http_client()


class TestVectorStoreHelpers:
    def test_build_conversation_filter_handles_with_and_without_user_id(self) -> None:
        conv_only = build_conversation_filter("conv-1")
        assert conv_only.should is not None
        assert len(conv_only.should) == 2

        scoped = build_conversation_filter("conv-1", user_id="user-1")
        assert scoped.should is not None
        assert len(scoped.should) == 2
        assert len(scoped.should[0].must) == 2

    async def test_check_qdrant_health_returns_ok_and_error(self) -> None:
        mock_client = MagicMock()
        with patch("app.integrations.vector_store.get_qdrant_client", return_value=mock_client):
            assert await check_qdrant_health() == "ok"

        mock_client.get_collections.side_effect = RuntimeError("connection refused")
        with patch("app.integrations.vector_store.get_qdrant_client", return_value=mock_client):
            result = await check_qdrant_health()
            assert result.startswith("error:")
            assert "connection refused" in result


async def test_failed_warmup_allows_startup_and_all_resources_are_released(monkeypatch, caplog):
    app = MagicMock()
    pool = AsyncMock()
    close_http = AsyncMock(side_effect=RuntimeError("shutdown failed"))
    close_vectors = MagicMock()
    memory = MagicMock(side_effect=RuntimeError("unavailable"))
    monkeypatch.setattr(lifespan, "init_db_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(lifespan, "get_sparse_embeddings", MagicMock())
    monkeypatch.setattr(lifespan, "get_qdrant_client", MagicMock())
    monkeypatch.setattr(lifespan, "get_memory_client", memory)
    monkeypatch.setattr(lifespan, "close_http_client", close_http)
    monkeypatch.setattr(lifespan, "close_vector_clients", close_vectors)
    with pytest.raises(RuntimeError, match="shutdown failed"):
        async with lifespan.lifespan(app):
            assert app.state.db_pool is pool
            assert "Could not warm up Mem0" in caplog.text
    close_http.assert_awaited_once()
    close_vectors.assert_called_once()
    memory.cache_clear.assert_called_once()
    pool.close.assert_awaited_once()
