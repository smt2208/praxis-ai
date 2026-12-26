"""Conversation access and asset cleanup."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.routers import conversations
from app.services.conversations import delete_conversation_with_assets


class TestConversationCleanupService:
    async def test_delete_conversation_with_assets_runs_all_cleanups(self) -> None:
        pool = MagicMock()
        with (
            patch("app.services.conversations.delete_conversation_chunks", new=AsyncMock()) as mock_qdrant,
            patch("app.services.conversations.delete_conversation_s3_images") as mock_s3,
            patch("app.services.conversations.delete_conversation", new=AsyncMock(return_value=True)) as mock_db,
        ):
            deleted = await delete_conversation_with_assets(pool, "conv-1", "user-1")

        assert deleted is True
        mock_qdrant.assert_awaited_once_with("conv-1")
        mock_s3.assert_called_once_with("conv-1")
        mock_db.assert_awaited_once_with(pool, "conv-1", "user-1")


@pytest.mark.parametrize(("method", "suffix"), [("GET", "/messages"), ("GET", "/documents"), ("DELETE", "")])
async def test_unowned_conversation_is_hidden(api_client, owner, method, suffix, pool):
    owner.return_value = False
    response = await api_client.request(method, f"/api/v1/conversations/other{suffix}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Conversation not found."}
    owner.assert_awaited_once_with(pool, "other", "user-1")
    assert not pool.mock_calls


async def test_history_exposes_persisted_images(api_client, pool, monkeypatch):
    urls = ["https://example.com/a.png"]
    history = AsyncMock(return_value=[
        {"role": "user", "content": "Describe", "metadata": {"image_urls": urls}},
        {"role": "assistant", "content": "Answer", "metadata": {"route": "vision_agent"}},
    ])
    monkeypatch.setattr(conversations, "get_history", history)
    response = await api_client.get("/api/v1/conversations/c1/messages")
    history.assert_awaited_once_with(pool, "c1", limit=50)
    assert [message["images"] for message in response.json()] == [urls, []]
    assert response.json()[1]["metadata"]["route"] == "vision_agent"
