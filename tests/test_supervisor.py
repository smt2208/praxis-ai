"""
tests/test_supervisor.py

Unit tests for the Unified Multimodal Tool-Calling Supervisor:
  - Python hard gate on `knowledge_search` when `has_documents` is False/True
  - Multimodal HumanMessage construction with images
  - Tool execution lifecycle (`tool.start` -> `tool.done` / `tool.error`)
  - Fast-path greeting bypass (`FOLLOW_UP`)
"""
from __future__ import annotations

from typing import Any
from unittest.mock import patch

from langchain_core.messages import AIMessageChunk
from langchain_core.tools import tool
import pytest

from app.agents.supervisor import (
    _build_user_message,
    _execute_single_tool_call,
    build_supervisor_tools,
    run_supervisor_turn,
)
from app.agents.types import AgentRoute
from app.core.stream_context import (
    StreamEmitter,
    bind_stream_emitter,
    reset_stream_emitter,
)


def test_build_supervisor_tools_enforces_document_hard_gate() -> None:
    tools_without_docs = build_supervisor_tools(
        user_id="u1",
        conversation_id="c1",
        has_documents=False,
        history=[],
    )
    names_without = {t.name for t in tools_without_docs}
    assert "knowledge_search" not in names_without
    assert "web_search" in names_without
    assert "deep_research" in names_without

    tools_with_docs = build_supervisor_tools(
        user_id="u1",
        conversation_id="c1",
        has_documents=True,
        history=[],
    )
    names_with = {t.name for t in tools_with_docs}
    assert "knowledge_search" in names_with


def test_build_user_message_handles_text_and_multimodal_images() -> None:
    plain = _build_user_message("Hello there")
    assert plain.content == "Hello there"

    multimodal = _build_user_message("What is in this chart?", images=["abc123base64"])
    assert isinstance(multimodal.content, list)
    assert multimodal.content[0] == {"type": "text", "text": "What is in this chart?"}
    assert multimodal.content[1] == {
        "type": "image_url",
        "image_url": {"url": "data:image/png;base64,abc123base64"},
    }


@pytest.mark.asyncio
async def test_execute_single_tool_call_emits_done_and_error() -> None:
    @tool
    async def ok_tool(query: str) -> str:
        """Return a mock result."""
        return f"Result for {query}"

    @tool
    async def failing_tool(query: str) -> str:
        """Always fail."""
        raise RuntimeError(f"boom:{query}")

    emitter = StreamEmitter(conversation_id="c1", user_id="u1", run_id="r1")
    tok = bind_stream_emitter(emitter)
    try:
        tools_map = {"ok_tool": ok_tool, "failing_tool": failing_tool}

        name1, msg1 = await _execute_single_tool_call(
            {"id": "call-ok", "name": "ok_tool", "args": {"query": "alpha"}},
            tools_map,
        )
        assert name1 == "ok_tool"
        assert "Result for alpha" in str(msg1.content)

        name2, msg2 = await _execute_single_tool_call(
            {"id": "call-fail", "name": "failing_tool", "args": {"query": "beta"}},
            tools_map,
        )
        assert name2 == "failing_tool"
        assert "boom:beta" in str(msg2.content)
    finally:
        reset_stream_emitter(tok)

    event_types = [e["event"] for e in emitter.events]
    assert event_types == ["tool.start", "tool.done", "tool.start", "tool.error"]


class _FakeStreamingLLM:
    async def astream(self, _messages: list[Any]) -> Any:
        for part in ("Hi ", "there!"):
            yield AIMessageChunk(content=part)


@pytest.mark.asyncio
async def test_run_supervisor_turn_fast_path_greeting() -> None:
    emitter = StreamEmitter(conversation_id="c-fast", user_id="u1", run_id="r-fast")
    tok = bind_stream_emitter(emitter)
    try:
        with patch("app.agents.supervisor.get_chat_llm", return_value=_FakeStreamingLLM()):
            result = await run_supervisor_turn(
                query="hi",
                user_id="u1",
                conversation_id="c-fast",
                has_documents=False,
                history=[],
            )
    finally:
        reset_stream_emitter(tok)

    assert result["route"] == AgentRoute.FOLLOW_UP.value
    assert result["full_text"] == "Hi there!"
    assert emitter.get_full_text() == "Hi there!"
