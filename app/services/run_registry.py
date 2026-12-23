"""
app/services/run_registry.py

In-memory registry of active and recently finished streaming chat runs.
Enables seamless mid-stream SSE reconnection (`GET /api/v1/chat/runs/{run_id}/stream?after_seq=N`)
and active-run discovery after a browser reload (`GET /api/v1/conversations/{id}/active-run`)
with zero external infrastructure dependencies.
"""
from __future__ import annotations

import time

from app.core.stream_context import StreamEmitter

# Keep completed runs in memory briefly so late reconnects can drain final events.
_COMPLETED_RUN_TTL_SECONDS = 300.0

_runs_by_id: dict[str, StreamEmitter] = {}
_latest_run_by_conversation: dict[str, str] = {}


def _prune_expired_runs() -> None:
    """Opportunistically evict finished runs older than the retention window."""
    now = time.perf_counter()
    expired_ids = [
        run_id
        for run_id, emitter in _runs_by_id.items()
        if emitter.completed
        and emitter.finished_at is not None
        and (now - emitter.finished_at) > _COMPLETED_RUN_TTL_SECONDS
    ]
    for run_id in expired_ids:
        emitter = _runs_by_id.pop(run_id, None)
        if emitter and _latest_run_by_conversation.get(emitter.conversation_id) == run_id:
            _latest_run_by_conversation.pop(emitter.conversation_id, None)


def create_run(conversation_id: str, user_id: str) -> StreamEmitter:
    """Create, register, and return a new StreamEmitter for a chat turn."""
    _prune_expired_runs()
    emitter = StreamEmitter(conversation_id=conversation_id, user_id=user_id)
    _runs_by_id[emitter.run_id] = emitter
    _latest_run_by_conversation[conversation_id] = emitter.run_id
    return emitter


def get_run(run_id: str, user_id: str) -> StreamEmitter | None:
    """Look up a run by ID, enforcing tenant ownership (`user_id`)."""
    _prune_expired_runs()
    emitter = _runs_by_id.get(run_id)
    if emitter is None or emitter.user_id != user_id:
        return None
    return emitter


def get_active_run_for_conversation(conversation_id: str, user_id: str) -> StreamEmitter | None:
    """Return the active (still-running) StreamEmitter for a conversation, if owned by `user_id`."""
    _prune_expired_runs()
    run_id = _latest_run_by_conversation.get(conversation_id)
    if not run_id:
        return None
    emitter = _runs_by_id.get(run_id)
    if emitter is None or emitter.user_id != user_id or emitter.completed:
        return None
    return emitter


def clear_run_registry() -> None:
    """Clear all registered runs (intended for unit tests)."""
    _runs_by_id.clear()
    _latest_run_by_conversation.clear()
