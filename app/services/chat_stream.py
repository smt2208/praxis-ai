"""
app/services/chat_stream.py

SSE streaming coordination service.
Encapsulates:
  - Sequenced W3C Server-Sent Events wire protocol (`id:`, `event:`, `data:`)
  - Concurrent agent execution + 10s heartbeat multiplexer + 250ms disconnect detection
  - Mid-stream reconnection via `stream_from_emitter(request, emitter, after_seq)`
  - Shielded message + ordered `blocks[]` persistence and background post-processing
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator

import asyncpg
from fastapi import Request

from app.agents.orchestrator import run_orchestrator_turn
from app.core.stream_context import StreamEmitter
from app.db import attach_message_image_urls, get_conversation_title, save_message
from app.services.chat import auto_generate_title
from app.services.memory import store_memories_background
from app.services.run_registry import create_run
from app.services.storage import upload_images_to_s3

logger = logging.getLogger(__name__)

# Strong reference set to prevent background tasks from being garbage-collected mid-execution (RUF006)
_background_tasks: set[asyncio.Task] = set()

_HEARTBEAT_INTERVAL_SECONDS = 10.0
_POLL_TIMEOUT_SECONDS = 0.25


def _track_background_task(coro) -> asyncio.Task:
    """Schedule a coroutine as an asyncio task with a retained strong reference."""
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


def format_sse(event: str, data: dict, seq: int | None = None) -> str:
    """Format an event and JSON payload according to the W3C SSE standard."""
    prefix = f"id: {seq}\n" if seq is not None else ""
    return f"{prefix}event: {event}\ndata: {json.dumps(data)}\n\n"


def _extract_image_summary(full_answer: str, max_length: int = 200) -> str:
    """
    Extract a brief summary of what the vision agent analyzed from its response.
    Takes the first ~200 chars as a compact description for metadata storage.
    """
    if not full_answer:
        return ""
    first_para = full_answer.split("\n\n")[0].strip()
    summary = first_para[:max_length]
    if len(first_para) > max_length:
        summary += "..."
    return summary


async def _upload_and_attach_images(
    pool: asyncpg.Pool,
    conversation_id: str,
    user_message_id: str | None,
    images: list[str],
) -> list[str]:
    """Upload images to S3 and attach returned URLs to the specific user message row."""
    try:
        urls = await upload_images_to_s3(images, conversation_id)
        if urls and user_message_id:
            try:
                await attach_message_image_urls(pool, user_message_id, urls)
            except Exception as db_exc:
                logger.warning("[Chat Stream] Could not attach image_urls to user message: %s", db_exc)
        return urls
    except Exception as exc:
        logger.warning("[Chat Stream] S3 image upload failed (continuing without): %s", exc)
        return []


async def stream_from_emitter(
    request: Request,
    emitter: StreamEmitter,
    *,
    after_seq: int = 0,
    agent_task: asyncio.Task | None = None,
) -> AsyncGenerator[str, None]:
    """
    Stream sequenced SSE frames from a `StreamEmitter` to an HTTP client.
    Replays missed events (`seq > after_seq`), emits 10s heartbeats to prevent proxy
    idle drops, and checks `request.is_disconnected()` every 250ms to cancel `agent_task`
    promptly when the user clicks Stop.
    """
    missed, queue = emitter.subscribe(after_seq=after_seq)
    last_sent_at = time.perf_counter()

    try:
        for evt in missed:
            yield format_sse(evt["event"], evt["data"], seq=evt["seq"])
            last_sent_at = time.perf_counter()

        while True:
            if await request.is_disconnected():
                logger.info("[Chat Stream] Client disconnected: conv_id=%s run_id=%s", emitter.conversation_id, emitter.run_id)
                if agent_task is not None and not agent_task.done():
                    agent_task.cancel()
                break

            try:
                evt = await asyncio.wait_for(queue.get(), timeout=_POLL_TIMEOUT_SECONDS)
            except TimeoutError:
                now = time.perf_counter()
                if (now - last_sent_at) >= _HEARTBEAT_INTERVAL_SECONDS:
                    yield format_sse("heartbeat", {"run_id": emitter.run_id, "ts": round(time.time(), 3)})
                    last_sent_at = now
                continue

            if evt is None:
                break

            yield format_sse(evt["event"], evt["data"], seq=evt["seq"])
            last_sent_at = time.perf_counter()
    finally:
        emitter.unsubscribe(queue)


async def _execute_and_persist(
    *,
    emitter: StreamEmitter,
    pool: asyncpg.Pool,
    user_id: str,
    conversation_id: str,
    query: str,
    history: list,
    has_documents: bool,
    images: list[str] | None,
    user_tz: str | None,
    memory_enabled: bool,
    user_profile: dict | None,
    upload_task: asyncio.Task[list[str]] | None,
) -> None:
    """Run the orchestrator turn, emit terminal events, and durably persist assistant blocks."""
    stream_error = False
    try:
        await run_orchestrator_turn(
            emitter=emitter,
            query=query,
            history=history,
            user_id=user_id,
            conversation_id=conversation_id,
            has_documents=has_documents,
            images=images,
            user_tz=user_tz,
            memory_enabled=memory_enabled,
            user_profile=user_profile,
        )
    except asyncio.CancelledError:
        logger.info("[Chat Stream] Agent task cancelled: conv_id=%s run_id=%s", conversation_id, emitter.run_id)
        raise
    except Exception as err:
        stream_error = True
        logger.error("[Chat Stream] Stream generation failed: %s", err, exc_info=True)
        emitter.emit("error", {"message": "An error occurred while processing your request. Please try again."})
    finally:
        emitter.close()

        final_text = emitter.get_full_text()
        persisted_blocks = emitter.get_persisted_blocks()
        image_urls: list[str] = []

        if upload_task is not None:
            try:
                image_urls = await asyncio.wait_for(asyncio.shield(upload_task), timeout=5.0)
            except TimeoutError:
                logger.debug("[Chat Stream] S3 image upload still in progress; continuing persistence.")
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.warning("[Chat Stream] Could not collect S3 image URLs: %s", exc)

        if final_text or persisted_blocks:
            assistant_metadata: dict = {
                "blocks": persisted_blocks,
                "route": emitter.route,
                "duration_ms": emitter.elapsed_ms,
            }
            if images and emitter.route == "vision_agent":
                summary = _extract_image_summary(final_text)
                if summary:
                    assistant_metadata["image_summaries"] = [summary]
                if image_urls:
                    assistant_metadata["image_urls"] = image_urls

            try:
                await asyncio.shield(
                    save_message(
                        pool,
                        conversation_id,
                        "assistant",
                        final_text,
                        metadata=assistant_metadata,
                    )
                )
            except Exception:
                logger.warning("[Chat Stream] Failed to persist assistant message to DB: conv_id=%s", conversation_id)

            if final_text and memory_enabled and not has_documents:
                _track_background_task(store_memories_background(user_id, query, final_text))

        if not stream_error and final_text:
            try:
                current_title = await asyncio.shield(get_conversation_title(pool, conversation_id))
                if current_title == "New Conversation":
                    _track_background_task(auto_generate_title(pool, conversation_id, query))
            except Exception as title_err:
                logger.warning("[Chat Stream] Auto-title check failed: %s", title_err)


async def stream_chat_response(
    request: Request,
    pool: asyncpg.Pool,
    user_id: str,
    conversation_id: str,
    query: str,
    history: list,
    has_documents: bool,
    images: list[str] | None,
    user_tz: str | None,
    memory_enabled: bool,
    user_profile: dict | None,
    user_message_id: str | None = None,
) -> AsyncGenerator[str, None]:
    """
    Create a tracked run, launch the supervisor turn concurrently, and stream real-time
    sequenced SSE events with heartbeats and immediate stop-button cancellation.
    """
    emitter = create_run(conversation_id=conversation_id, user_id=user_id)
    emitter.emit("run.started", {"conversation_id": conversation_id})

    upload_task: asyncio.Task[list[str]] | None = None
    if images:
        upload_task = _track_background_task(
            _upload_and_attach_images(pool, conversation_id, user_message_id, images)
        )

    agent_task = _track_background_task(
        _execute_and_persist(
            emitter=emitter,
            pool=pool,
            user_id=user_id,
            conversation_id=conversation_id,
            query=query,
            history=history,
            has_documents=has_documents,
            images=images,
            user_tz=user_tz,
            memory_enabled=memory_enabled,
            user_profile=user_profile,
            upload_task=upload_task,
        )
    )

    async for frame in stream_from_emitter(request, emitter, after_seq=0, agent_task=agent_task):
        yield frame
