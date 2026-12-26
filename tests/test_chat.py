"""Exercise the JSON chat endpoint with offline model, database, and storage doubles."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage

from app.agents import orchestrator
from app.agents.tools.web_search import _web_search_graph
from app.agents.types import AgentRoute
from app.services import chat as service

CONVERSATION = "550e8400-e29b-41d4-a716-446655440000"
ENDPOINT = "/api/v1/chat"


@pytest.fixture
def chat_client(monkeypatch, api_client, pool, owner):
    mocks = {
        "get_history": AsyncMock(return_value=[]),
        "get_conversation_has_documents": AsyncMock(return_value=False),
        "get_user_by_id": AsyncMock(return_value={"memory_enabled": True}),
        "run_orchestrator": AsyncMock(return_value=(AgentRoute.GENERAL, "Hello")),
        "save_chat_turn": AsyncMock(return_value="message-id"),
        "auto_generate_title": AsyncMock(),
        "store_memories": MagicMock(),
        "retrieve_memories": MagicMock(return_value="Saved context"),
        "upload_images_to_s3": AsyncMock(return_value=["https://example.com/image"]),
        "attach_message_image_urls": AsyncMock(),
    }
    for name, mock in mocks.items():
        monkeypatch.setattr(service, name, mock)
    mocks["verify_conversation_ownership"] = owner
    mocks["pool"] = pool
    return api_client, mocks


async def test_chat_returns_one_saved_message(chat_client):
    client, mocks = chat_client
    response = await client.post(
        ENDPOINT,
        json={"conversation_id": CONVERSATION, "message": " Hello "},
        headers={"X-User-Timezone": "Asia/Kolkata"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"role": "assistant", "content": "Hello", "images": [], "metadata": {"route": "general"}}
    assert mocks["run_orchestrator"].await_args.kwargs["user_tz"] == "Asia/Kolkata"
    mocks["retrieve_memories"].assert_called_once_with("user-1", "Hello")
    assert mocks["run_orchestrator"].await_args.kwargs["memory_context"] == "Saved context"
    mocks["save_chat_turn"].assert_awaited_once_with(mocks["pool"], CONVERSATION, "Hello", "Hello", {}, {"route": "general"})
    mocks["auto_generate_title"].assert_awaited_once_with(mocks["pool"], CONVERSATION, "Hello")
    mocks["store_memories"].assert_called_once_with("user-1", "Hello", "Hello")
    assert (await client.post(ENDPOINT + "/stream")).status_code == 404


async def test_validation_and_ownership_precede_generation(chat_client):
    client, mocks = chat_client
    body = {"conversation_id": CONVERSATION, "message": " "}
    assert (await client.post(ENDPOINT, json=body)).status_code == 400
    mocks["verify_conversation_ownership"].assert_not_awaited()
    mocks["verify_conversation_ownership"].return_value = False
    body["message"] = "Hello"
    assert (await client.post(ENDPOINT, json=body)).status_code == 404
    mocks["get_history"].assert_not_awaited()
    mocks["run_orchestrator"].assert_not_awaited()


async def test_image_only_turn_and_document_memory_isolation(chat_client):
    client, mocks = chat_client
    mocks["get_conversation_has_documents"].return_value = True
    mocks["run_orchestrator"].return_value = (AgentRoute.VISION, "Diagram.\n\nDetails.")
    images = ["data:image/png;base64,abc"]
    response = await client.post(ENDPOINT, json={"conversation_id": CONVERSATION, "images": images})
    assert response.status_code == 200
    assert response.json()["metadata"]["image_summaries"] == ["Diagram."]
    assert mocks["run_orchestrator"].await_args.kwargs["query"] == "Describe and analyze the attached image(s)."
    assert mocks["save_chat_turn"].await_args.args[4] == {"image_count": 1}
    mocks["attach_message_image_urls"].assert_awaited_once_with(mocks["pool"], "message-id", ["https://example.com/image"])
    mocks["store_memories"].assert_not_called()


async def test_generation_failure_and_retry(chat_client):
    client, mocks = chat_client
    mocks["get_user_by_id"].return_value = {"memory_enabled": False}
    mocks["run_orchestrator"].side_effect = [
        RuntimeError("private"),
        (AgentRoute.GENERAL, " "),
        (AgentRoute.GENERAL, "OK"),
    ]
    body = {"conversation_id": CONVERSATION, "message": "Help"}
    for _ in range(2):
        response = await client.post(ENDPOINT, json=body)
        assert response.status_code == 502
        assert "private" not in response.text
        mocks["save_chat_turn"].assert_not_awaited()
        mocks["auto_generate_title"].assert_not_awaited()
    assert (await client.post(ENDPOINT, json=body)).status_code == 200
    mocks["save_chat_turn"].assert_awaited_once()
    mocks["retrieve_memories"].assert_not_called()
    assert mocks["run_orchestrator"].await_args.kwargs["memory_context"] == ""
    mocks["store_memories"].assert_not_called()


def test_image_summary():
    assert service._extract_image_summary("") == ""
    assert service._extract_image_summary("First paragraph.\n\nSecond paragraph.") == "First paragraph."
    assert service._extract_image_summary("A" * 250) == "A" * 200 + "..."


async def test_multimodal_turn_uses_files_then_web_and_returns_only_final_text(monkeypatch):
    documents = AsyncMock(return_value="Document evidence")
    monkeypatch.setattr("app.agents.routing.retrieve_document_evidence", documents)
    search = AsyncMock(return_value={"formatted_output": "Web evidence"})
    monkeypatch.setattr(_web_search_graph, "ainvoke", search)
    model = MagicMock()
    agent = model.bind_tools.return_value
    agent.ainvoke = AsyncMock(side_effect=[
        AIMessage(content="", tool_calls=[{"name": "knowledge_base_search", "args": {"query": "terms"}, "id": "1"}]),
        AIMessage(content="Checking", tool_calls=[{"name": "web_search", "args": {"query": "rates"}, "id": "2"}]),
        AIMessage(content=[{"type": "text", "text": "Final"}, " answer"]),
    ])
    monkeypatch.setattr(orchestrator, "get_chat_llm", lambda **kwargs: model)
    result = await orchestrator.run_orchestrator("Compare them", [], "user-1", CONVERSATION, True, images=["abc"])
    assert result == (AgentRoute.VISION, "Final answer")
    documents.assert_awaited_once_with("terms", "user-1", CONVERSATION, [])
    search.assert_awaited_once_with({"query": "rates"})
    messages = agent.ainvoke.await_args.args[0]
    assert messages[1].content[1]["type"] == "image_url"
    assert [m.tool_call_id for m in messages if m.type == "tool"] == ["1", "2"]


async def test_image_upload_failure_does_not_block_other_tasks(chat_client):
    client, mocks = chat_client
    mocks["upload_images_to_s3"].side_effect = RuntimeError("Storage unavailable")
    mocks["run_orchestrator"].return_value = (AgentRoute.VISION, "Diagram")
    response = await client.post(ENDPOINT, json={"conversation_id": CONVERSATION, "images": ["abc"]})
    assert response.status_code == 200
    mocks["attach_message_image_urls"].assert_not_awaited()
    mocks["auto_generate_title"].assert_awaited_once()
    mocks["store_memories"].assert_called_once()
