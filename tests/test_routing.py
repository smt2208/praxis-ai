"""Tool availability, turn limits and stable metadata labels."""
from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage

from app.agents import orchestrator
from app.agents.routing import build_turn_tools, is_direct_follow_up, primary_route
from app.agents.types import AgentRoute


def test_only_unambiguous_followups_skip_tools():
    assert is_direct_follow_up("Hi!", has_history=False, has_documents=False)
    assert is_direct_follow_up("Make it shorter", has_history=True, has_documents=False)
    assert not is_direct_follow_up("Make it shorter and check the news", has_history=True, has_documents=False)
    assert not is_direct_follow_up("Summarize this", has_history=True, has_documents=True)


def test_tool_scope_and_history_labels():
    tools = build_turn_tools(
        user_id="u", conversation_id="c", has_documents=False, history=[], user_tz=None,
    )
    assert "knowledge_base_search" not in tools
    assert {"web_search", "deep_research", "arxiv_search", "pubmed_search", "wikipedia_search"} <= tools.keys()
    assert primary_route({"deep_research"}, False) == AgentRoute.RESEARCH
    assert primary_route({"knowledge_base_search", "web_search"}, False) == AgentRoute.KNOWLEDGE


async def test_calls_in_one_batch_respect_budget_and_reject_extra_scope(monkeypatch):
    model = MagicMock()
    calls = [
        {"name": "web_search", "args": {"query": "one", "user_id": "other"}, "id": "1"},
        {"name": "web_search", "args": {"query": "two"}, "id": "2"},
        {"name": "web_search", "args": {"query": "three"}, "id": "3"},
    ]
    model.bind_tools.return_value.ainvoke = AsyncMock(return_value=AIMessage(content="", tool_calls=calls))
    model.ainvoke = AsyncMock(return_value=AIMessage(content="Done"))
    monkeypatch.setattr(orchestrator, "get_chat_llm", lambda **kwargs: model)
    monkeypatch.setattr(orchestrator, "get_settings", lambda: MagicMock(max_tool_calls_per_turn=2, max_context_chars=1000))
    search = MagicMock(ainvoke=AsyncMock(return_value="Evidence"))
    messages: list = []
    result = await orchestrator._answer_with_tools(messages, {"web_search": search}, has_images=False)
    assert result == (AgentRoute.GENERAL, "Done")
    search.ainvoke.assert_awaited_once_with({"query": "two"})
    assert [m.tool_call_id for m in messages[1:]] == ["1", "2", "3"]
