"""
app/core/stream_context.py

Per-run real-time event streaming context and canonical block accumulator.

Design:
  - Each chat turn binds a `StreamEmitter` into a Python `ContextVar` (similar to
    `request_id` in `app/core/logging.py`), allowing any nested agent node or tool
    (web search, Qdrant retriever, deep research, etc.) to emit structured progress
    events via `emit_stream_event(...)` with zero coupling to FastAPI.
  - `StreamEmitter` assigns monotonic sequence numbers (`seq`), maintains a bounded
    event log for mid-stream reconnection (`after_seq`), fans out live events to
    subscribed `asyncio.Queue`s, and incrementally builds the normalized `blocks[]`
    timeline persisted in PostgreSQL `messages.metadata["blocks"]`.
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar, Token
import time
from typing import Any
import uuid

MAX_BUFFERED_EVENTS = 2_000


class StreamEmitter:
    """Thread-safe / coroutine-safe real-time event bus and block accumulator for one chat run."""

    def __init__(self, conversation_id: str, user_id: str, run_id: str | None = None) -> None:
        self.run_id: str = run_id or uuid.uuid4().hex
        self.conversation_id: str = conversation_id
        self.user_id: str = user_id
        self.seq: int = 0
        self.events: list[dict[str, Any]] = []
        self.blocks: list[dict[str, Any]] = []
        self.completed: bool = False
        self.route: str = "supervisor"
        self.started_at: float = time.perf_counter()
        self.finished_at: float | None = None
        self._thinking_started_at: float | None = None
        self._subscribers: set[asyncio.Queue[dict[str, Any] | None]] = set()

    @property
    def elapsed_ms(self) -> int:
        end = self.finished_at if self.finished_at is not None else time.perf_counter()
        return max(0, int((end - self.started_at) * 1000))

    def subscribe(self, after_seq: int = 0) -> tuple[list[dict[str, Any]], asyncio.Queue[dict[str, Any] | None]]:
        """
        Return missed events with `seq > after_seq` and register a live queue for future events.
        If the run is already completed, the queue immediately receives `None` sentinel.
        """
        missed = [evt for evt in self.events if evt["seq"] > after_seq]
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        if self.completed:
            queue.put_nowait(None)
        else:
            self._subscribers.add(queue)
        return missed, queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any] | None]) -> None:
        """Remove a subscriber queue."""
        self._subscribers.discard(queue)

    def emit(self, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        """Record, accumulate into `blocks`, and broadcast a sequenced event."""
        self.seq += 1
        payload = dict(data)
        payload.setdefault("run_id", self.run_id)
        payload["seq"] = self.seq
        payload.setdefault("ts", round(time.time(), 3))

        envelope: dict[str, Any] = {
            "seq": self.seq,
            "event": event_type,
            "data": payload,
        }

        if len(self.events) < MAX_BUFFERED_EVENTS:
            self.events.append(envelope)

        self._apply_to_blocks(event_type, payload)

        for queue in list(self._subscribers):
            queue.put_nowait(envelope)

        return envelope

    def close(self) -> None:
        """Mark the run finished and notify all live subscribers."""
        if self.completed:
            return
        self.completed = True
        self.finished_at = time.perf_counter()
        self._finish_active_thinking()
        for queue in list(self._subscribers):
            queue.put_nowait(None)
        self._subscribers.clear()

    def get_persisted_blocks(self) -> list[dict[str, Any]]:
        """Return a clean copy of the accumulated blocks ready for JSONB persistence."""
        self._finish_active_thinking()
        return [dict(b) for b in self.blocks]

    def get_full_text(self) -> str:
        """Concatenate all text blocks into the plain markdown response string."""
        return "".join(b.get("content", "") for b in self.blocks if b.get("type") == "text")

    # ── Internal block reducer ──────────────────────────────────────────────

    def _finish_active_thinking(self) -> None:
        for block in reversed(self.blocks):
            if block.get("type") == "thinking" and block.get("status") != "done":
                block["status"] = "done"
                if self._thinking_started_at is not None and block.get("duration_ms") is None:
                    block["duration_ms"] = max(1, int((time.perf_counter() - self._thinking_started_at) * 1000))
                self._thinking_started_at = None
                break

    def _find_tool_block(self, call_id: str | None) -> dict[str, Any] | None:
        if call_id:
            for block in reversed(self.blocks):
                if block.get("type") == "tool" and block.get("call_id") == call_id:
                    return block
        for block in reversed(self.blocks):
            if block.get("type") == "tool" and block.get("status") == "running":
                return block
        return None

    @staticmethod
    def _merge_sources(existing: list[dict[str, Any]], incoming: list[dict[str, Any]] | None) -> None:
        if not incoming:
            return
        seen: set[str] = set()
        for src in existing:
            key = str(src.get("url") or f"{src.get('title', '')}:{src.get('page', '')}")
            seen.add(key)
        for src in incoming:
            if not isinstance(src, dict):
                continue
            key = str(src.get("url") or f"{src.get('title', '')}:{src.get('page', '')}")
            if key and key not in seen:
                seen.add(key)
                existing.append(dict(src))

    def _apply_to_blocks(self, event_type: str, data: dict[str, Any]) -> None:
        if event_type == "thinking":
            status = data.get("status", "update")
            message = str(data.get("message") or "Thinking...")
            if status == "start":
                self._thinking_started_at = time.perf_counter()
                self.blocks.append({
                    "type": "thinking",
                    "status": "running",
                    "message": message,
                    "duration_ms": None,
                })
            elif status == "done":
                self._finish_active_thinking()
            else:
                for block in reversed(self.blocks):
                    if block.get("type") == "thinking" and block.get("status") != "done":
                        block["message"] = message
                        return
                self._thinking_started_at = time.perf_counter()
                self.blocks.append({
                    "type": "thinking",
                    "status": "running",
                    "message": message,
                    "duration_ms": None,
                })

        elif event_type == "plan":
            steps = data.get("steps") or []
            for block in reversed(self.blocks):
                if block.get("type") == "plan":
                    block["steps"] = [dict(s) for s in steps]
                    return
            self.blocks.append({"type": "plan", "steps": [dict(s) for s in steps]})

        elif event_type == "tool.start":
            self._finish_active_thinking()
            self.blocks.append({
                "type": "tool",
                "call_id": data.get("call_id", ""),
                "tool": data.get("tool", "tool"),
                "label": data.get("label") or data.get("tool", "Running tool"),
                "query": data.get("query", ""),
                "status": "running",
                "logs": [],
                "sources": [],
                "summary": "",
                "error": "",
                "duration_ms": None,
            })

        elif event_type == "tool.progress":
            block = self._find_tool_block(data.get("call_id"))
            if block is None:
                return
            msg = str(data.get("message") or "").strip()
            if msg and (not block["logs"] or block["logs"][-1] != msg):
                block["logs"].append(msg)
            self._merge_sources(block["sources"], data.get("sources"))

        elif event_type == "tool.done":
            block = self._find_tool_block(data.get("call_id"))
            if block is None:
                return
            block["status"] = "done"
            if data.get("summary"):
                block["summary"] = str(data["summary"])
            if data.get("duration_ms") is not None:
                block["duration_ms"] = int(data["duration_ms"])
            self._merge_sources(block["sources"], data.get("sources"))

        elif event_type == "tool.error":
            block = self._find_tool_block(data.get("call_id"))
            if block is None:
                return
            block["status"] = "error"
            block["error"] = str(data.get("error") or "Tool execution failed")
            if data.get("duration_ms") is not None:
                block["duration_ms"] = int(data["duration_ms"])

        elif event_type in ("text.delta", "token"):
            content = str(data.get("content") or "")
            if not content:
                return
            self._finish_active_thinking()
            if self.blocks and self.blocks[-1].get("type") == "text":
                self.blocks[-1]["content"] += content
            else:
                self.blocks.append({"type": "text", "content": content})


# ---------------------------------------------------------------------------
# ContextVar bindings for deep tool/subgraph instrumentation
# ---------------------------------------------------------------------------

_stream_emitter_var: ContextVar[StreamEmitter | None] = ContextVar("stream_emitter", default=None)
_tool_call_id_var: ContextVar[str | None] = ContextVar("tool_call_id", default=None)


def bind_stream_emitter(emitter: StreamEmitter) -> Token[StreamEmitter | None]:
    """Bind an active StreamEmitter to the current asyncio task context."""
    return _stream_emitter_var.set(emitter)


def reset_stream_emitter(token: Token[StreamEmitter | None]) -> None:
    """Restore previous StreamEmitter context."""
    _stream_emitter_var.reset(token)


def get_stream_emitter() -> StreamEmitter | None:
    """Return the active StreamEmitter, or None outside a streaming run."""
    return _stream_emitter_var.get()


def bind_tool_call_id(call_id: str) -> Token[str | None]:
    """Bind the active tool call_id so nested helpers automatically tag their progress events."""
    return _tool_call_id_var.set(call_id)


def reset_tool_call_id(token: Token[str | None]) -> None:
    """Restore previous tool call_id context."""
    _tool_call_id_var.reset(token)


def emit_stream_event(event_type: str, data: dict[str, Any]) -> None:
    """
    Emit a real-time event into the active run's StreamEmitter if one is bound.
    Safe no-op during offline unit tests or non-streaming calls.
    """
    emitter = _stream_emitter_var.get()
    if emitter is None:
        return

    payload = dict(data)
    if event_type.startswith("tool.") and not payload.get("call_id"):
        active_call_id = _tool_call_id_var.get()
        if active_call_id:
            payload["call_id"] = active_call_id

    emitter.emit(event_type, payload)
