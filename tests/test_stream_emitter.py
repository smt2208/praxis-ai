"""
tests/test_stream_emitter.py

Unit tests for StreamEmitter block accumulation, ContextVar call_id propagation,
mid-stream replay (subscribe after_seq), and RunRegistry tenant isolation.
"""
from __future__ import annotations

import pytest

from app.core.stream_context import (
    StreamEmitter,
    bind_stream_emitter,
    bind_tool_call_id,
    emit_stream_event,
    reset_stream_emitter,
    reset_tool_call_id,
)
from app.services.run_registry import (
    clear_run_registry,
    create_run,
    get_active_run_for_conversation,
    get_run,
)


def test_stream_emitter_accumulates_blocks_and_dedupes_sources() -> None:
    emitter = StreamEmitter(conversation_id="conv-1", user_id="user-1", run_id="run-1")
    e_tok = bind_stream_emitter(emitter)
    try:
        ev1 = emit_stream_event("thinking", {"summary": "Analyzing request..."})
        assert ev1 is not None and ev1["seq"] == 1

        ev2 = emit_stream_event(
            "tool.start",
            {"call_id": "call-1", "tool": "web_search", "label": "Searching the web", "query": "FastAPI"},
        )
        assert ev2 is not None and ev2["seq"] == 2

        # Nested tool.progress without explicit call_id should inherit ContextVar call_id
        c_tok = bind_tool_call_id("call-1")
        try:
            emit_stream_event(
                "tool.progress",
                {
                    "tool": "web_search",
                    "message": "Found 2 sources",
                    "sources": [
                        {"title": "FastAPI Docs", "url": "https://fastapi.tiangolo.com", "domain": "fastapi.tiangolo.com"},
                        {"title": "Duplicate", "url": "https://fastapi.tiangolo.com", "domain": "fastapi.tiangolo.com"},
                    ],
                },
            )
        finally:
            reset_tool_call_id(c_tok)

        emit_stream_event(
            "tool.done",
            {"call_id": "call-1", "tool": "web_search", "summary": "Retrieved docs", "duration_ms": 140},
        )
        emit_stream_event("text.delta", {"text": "Hello "})
        emit_stream_event("text.delta", {"text": "world!"})
        emitter.close()
    finally:
        reset_stream_emitter(e_tok)

    blocks = emitter.get_persisted_blocks()
    assert len(blocks) == 3
    assert blocks[0]["type"] == "thinking"
    assert blocks[0]["status"] == "done"

    tool_block = blocks[1]
    assert tool_block["type"] == "tool"
    assert tool_block["call_id"] == "call-1"
    assert tool_block["status"] == "done"
    assert tool_block["duration_ms"] == 140
    assert tool_block["logs"] == ["Found 2 sources"]
    # Duplicate URL should be deduped
    assert len(tool_block["sources"]) == 1
    assert tool_block["sources"][0]["url"] == "https://fastapi.tiangolo.com"

    text_block = blocks[2]
    assert text_block["type"] == "text"
    assert text_block["content"] == "Hello world!"
    assert emitter.get_full_text() == "Hello world!"


@pytest.mark.asyncio
async def test_stream_emitter_replay_and_live_subscription() -> None:
    emitter = StreamEmitter(conversation_id="conv-2", user_id="user-1", run_id="run-2")
    emitter.emit("run.started", {"conversation_id": "conv-2"})
    emitter.emit("text.delta", {"text": "Part 1 "})

    # Reconnect starting after seq 1 should receive seq 2 in missed, then live seq 3
    missed, queue = emitter.subscribe(after_seq=1)
    assert [e["seq"] for e in missed] == [2]

    emitter.emit("text.delta", {"text": "Part 2"})
    emitter.close()

    live_item = await queue.get()
    assert live_item is not None
    assert live_item["seq"] == 3
    assert live_item["data"]["text"] == "Part 2"

    sentinel = await queue.get()
    assert sentinel is None
    emitter.unsubscribe(queue)


def test_run_registry_enforces_user_isolation() -> None:
    clear_run_registry()
    try:
        emitter = create_run(conversation_id="conv-shared", user_id="user-a")
        assert get_run(emitter.run_id, "user-a") is emitter
        assert get_run(emitter.run_id, "user-b") is None

        assert get_active_run_for_conversation("conv-shared", "user-a") is emitter
        assert get_active_run_for_conversation("conv-shared", "user-b") is None

        emitter.close()
        # Once completed, active-run lookup returns None, while get_run still allows late drain
        assert get_active_run_for_conversation("conv-shared", "user-a") is None
        assert get_run(emitter.run_id, "user-a") is emitter
    finally:
        clear_run_registry()
