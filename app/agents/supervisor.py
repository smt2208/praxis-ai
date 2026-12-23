"""
app/agents/supervisor.py

Unified Multimodal Tool-Calling Supervisor Agent.

Replaces single-route 1-of-5 dispatch with a clean, composable async tool-calling loop:
  - Preserves zero-latency fast-path bypass for trivial greetings & simple rewrites.
  - Supports multimodal image inputs WITH tools bound (cross-modal RAG + web search).
  - Enforces Python-level hard gates: `knowledge_search` is only bound when `has_documents=True`.
  - Emits structured real-time events (`thinking`, `tool.start`, `tool.progress`, `tool.done`,
    `tool.error`, `text.delta`) via `app.core.stream_context`.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any

from langchain_core.messages import AIMessageChunk, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langsmith import traceable

from app.agents.prompts.orchestrator import FOLLOW_UP_SYSTEM
from app.agents.prompts.supervisor import SUPERVISOR_SYSTEM
from app.agents.router import _fast_route
from app.agents.streaming import extract_text_chunks
from app.agents.teams.knowledge import build_knowledge_search_tool
from app.agents.teams.research import build_deep_research_tool
from app.agents.tools import (
    arxiv_tool,
    get_current_time_str,
    pubmed_tool,
    web_search_tool,
    wikipedia_tool,
)
from app.agents.types import AgentRoute
from app.config import get_settings
from app.core.llm import get_chat_llm
from app.core.stream_context import (
    bind_tool_call_id,
    emit_stream_event,
    reset_tool_call_id,
)

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 6

_TOOL_LABELS: dict[str, str] = {
    "web_search": "Searching the web",
    "knowledge_search": "Searching uploaded documents",
    "deep_research": "Running deep multi-source research",
    "arxiv_search": "Searching arXiv papers",
    "pubmed_search": "Searching PubMed literature",
    "wikipedia_search": "Checking Wikipedia",
}


def _build_user_message(query: str, images: list[str] | None = None) -> HumanMessage:
    """Build a plain text or multimodal HumanMessage with safety-capped image blocks."""
    img_list = [img.strip() for img in (images or []) if isinstance(img, str) and img.strip()]
    if not img_list:
        return HumanMessage(content=query)

    max_images = get_settings().max_images_per_message
    text_prompt = query.strip() or "Please describe and analyze the provided image(s) in detail."
    content_blocks: list[str | dict[Any, Any]] = [{"type": "text", "text": text_prompt}]

    for raw_img in img_list[:max_images]:
        url_val = raw_img if raw_img.startswith(("data:", "http")) else f"data:image/png;base64,{raw_img}"
        content_blocks.append({"type": "image_url", "image_url": {"url": url_val}})

    return HumanMessage(content=content_blocks)


def build_supervisor_tools(
    *,
    user_id: str,
    conversation_id: str,
    has_documents: bool,
    history: list[BaseMessage],
    user_tz: str | None = None,
) -> list[BaseTool]:
    """
    Assemble the dynamic toolset for a turn.
    Python hard gate: `knowledge_search` is ONLY bound when `has_documents` is True.
    """
    tools: list[BaseTool] = [
        web_search_tool,
        arxiv_tool,
        pubmed_tool,
        wikipedia_tool,
        build_deep_research_tool(history=history, user_tz=user_tz),
    ]
    if has_documents:
        tools.insert(
            0,
            build_knowledge_search_tool(
                user_id=user_id,
                conversation_id=conversation_id,
                history=history,
            ),
        )
    return tools


def _extract_query_preview(args: dict[str, Any]) -> str:
    """Pull a concise human-readable query preview from tool arguments."""
    for key in ("query", "topic", "input", "term", "search_query"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:120]
    for val in args.values():
        if isinstance(val, str) and val.strip():
            return val.strip()[:120]
    return ""


async def _execute_single_tool_call(
    tool_call: dict[str, Any],
    tools_by_name: dict[str, BaseTool],
) -> tuple[str, ToolMessage]:
    """Run one tool call with real-time `tool.start` -> `tool.done`/`tool.error` events."""
    tool_name = str(tool_call.get("name") or "unknown")
    tool_call_id = str(tool_call.get("id") or uuid.uuid4().hex[:12])
    args = tool_call.get("args") or {}
    if not isinstance(args, dict):
        args = {"query": str(args)}

    label = _TOOL_LABELS.get(tool_name, f"Running {tool_name}")
    query_preview = _extract_query_preview(args)
    emit_stream_event(
        "tool.start",
        {
            "call_id": tool_call_id,
            "tool": tool_name,
            "label": label,
            "query": query_preview,
        },
    )

    tool = tools_by_name.get(tool_name)
    started = time.perf_counter()
    if tool is None:
        duration_ms = int((time.perf_counter() - started) * 1000)
        err_msg = f"Tool '{tool_name}' is not available."
        emit_stream_event("tool.error", {"call_id": tool_call_id, "tool": tool_name, "error": err_msg, "duration_ms": duration_ms})
        return tool_name, ToolMessage(content=err_msg, tool_call_id=tool_call_id, name=tool_name)

    token = bind_tool_call_id(tool_call_id)
    try:
        raw_result = await tool.ainvoke(args)
        result_text = raw_result if isinstance(raw_result, str) else str(raw_result)
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        first_line = next((ln.strip() for ln in result_text.splitlines() if ln.strip()), "")
        summary = first_line[:160] + ("..." if len(first_line) > 160 else "")
        emit_stream_event(
            "tool.done",
            {
                "call_id": tool_call_id,
                "tool": tool_name,
                "summary": summary,
                "duration_ms": duration_ms,
            },
        )
        return tool_name, ToolMessage(content=result_text, tool_call_id=tool_call_id, name=tool_name)
    except Exception as exc:
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        logger.warning("[Supervisor] Tool '%s' failed: %s", tool_name, exc)
        err_msg = f"Tool '{tool_name}' encountered an error: {exc}"
        emit_stream_event(
            "tool.error",
            {"call_id": tool_call_id, "tool": tool_name, "error": str(exc), "duration_ms": duration_ms},
        )
        return tool_name, ToolMessage(content=err_msg, tool_call_id=tool_call_id, name=tool_name)
    finally:
        reset_tool_call_id(token)


async def _stream_fast_follow_up(
    query: str,
    history: list[BaseMessage],
    user_context: str,
) -> str:
    """Zero-tool-overhead conversational fast path for greetings and simple rewrites."""
    emit_stream_event("thinking", {"status": "start", "message": "Thinking..."})
    recent = history[-10:] if len(history) > 10 else history
    messages: list[BaseMessage] = [SystemMessage(content=FOLLOW_UP_SYSTEM)]
    if user_context:
        messages.append(SystemMessage(content=user_context))
    messages.extend(recent)
    messages.append(HumanMessage(content=query))

    llm = get_chat_llm(temperature=0.7)
    async for chunk in llm.astream(messages):
        for text in extract_text_chunks(chunk.content):
            emit_stream_event("text.delta", {"content": text})

    return AgentRoute.FOLLOW_UP.value


@traceable(name="Unified Supervisor Turn", run_type="chain")
async def run_supervisor_turn(
    *,
    query: str,
    history: list[BaseMessage],
    user_id: str,
    conversation_id: str,
    has_documents: bool,
    images: list[str] | None = None,
    user_tz: str | None = None,
    user_context: str = "",
) -> str:
    """
    Execute a full unified supervisor turn, emitting real-time events via `StreamEmitter`.
    Returns the canonical route label for analytics and downstream metadata persistence.
    """
    has_images = bool(images)

    # Fast-path bypass for trivial greetings or simple history rewrites (no tool overhead)
    if not has_images and not has_documents:
        fast_decision = _fast_route(query, has_history=bool(history), has_images=False)
        if fast_decision and fast_decision.primary_route == AgentRoute.FOLLOW_UP:
            return await _stream_fast_follow_up(query, history, user_context)

    emit_stream_event(
        "thinking",
        {
            "status": "start",
            "message": "Analyzing image(s)..." if has_images else "Analyzing request...",
        },
    )

    tools = build_supervisor_tools(
        user_id=user_id,
        conversation_id=conversation_id,
        has_documents=has_documents,
        history=history,
        user_tz=user_tz,
    )
    tools_by_name = {t.name: t for t in tools}

    current_time = get_current_time_str(user_tz)
    system_parts = [
        SUPERVISOR_SYSTEM,
        f"CURRENT SYSTEM TIME: {current_time}. Always use this date for 'today', 'latest', or current events.",
    ]
    if has_documents:
        system_parts.append(
            "DOCUMENT CONTEXT: The user has uploaded document(s) in this conversation. "
            "Use `knowledge_search` whenever the question asks about, summarizes, or references those files."
        )

    messages: list[BaseMessage] = [SystemMessage(content="\n\n".join(system_parts))]
    if user_context:
        messages.append(SystemMessage(content=user_context))
    messages.extend(history)
    messages.append(_build_user_message(query, images))

    llm_with_tools = get_chat_llm(temperature=0.2).bind_tools(tools)
    tools_used: set[str] = set()

    for _round_idx in range(MAX_TOOL_ROUNDS):
        combined: AIMessageChunk | None = None

        async for chunk in llm_with_tools.astream(messages):
            if not isinstance(chunk, AIMessageChunk):
                continue
            combined = chunk if combined is None else (combined + chunk)

            # Never leak partial tool-call JSON payloads into text stream
            if getattr(chunk, "tool_call_chunks", None) or getattr(chunk, "tool_calls", None):
                continue

            for text in extract_text_chunks(chunk.content):
                emit_stream_event("text.delta", {"content": text})

        if combined is None:
            break

        tool_calls = getattr(combined, "tool_calls", None) or []
        if not tool_calls:
            break

        messages.append(combined)
        results = await asyncio.gather(
            *[_execute_single_tool_call(tc, tools_by_name) for tc in tool_calls]
        )
        for used_name, tool_msg in results:
            tools_used.add(used_name)
            messages.append(tool_msg)

        emit_stream_event("thinking", {"status": "update", "message": "Synthesizing findings..."})

    if has_images:
        return AgentRoute.VISION.value
    if "knowledge_search" in tools_used:
        return AgentRoute.KNOWLEDGE.value
    if "deep_research" in tools_used:
        return AgentRoute.RESEARCH.value
    return AgentRoute.GENERAL.value
