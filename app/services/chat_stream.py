"""
app/services/chat_stream.py

SSE streaming coordination service.
Encapsulates:
  - Wire protocol formatting (Server-Sent Events)
  - Async stream consumption from the multi-agent orchestrator
  - Message persistence and background post-processing triggers
  - Image persistence to S3 and image summary extraction for cross-turn context
"""
import asyncio
from collections.abc import AsyncGenerator
import json
import logging

import asyncpg
from fastapi import Request

from app.agents.orchestrator import astream_graph_events
from app.db import attach_message_image_urls, get_conversation_title, save_message
from app.services.chat import auto_generate_title
from app.services.memory import store_memories_background
from app.services.storage import upload_images_to_s3

logger = logging.getLogger(__name__)

# Strong reference set to prevent background tasks from being garbage-collected mid-execution (RUF006)
_background_tasks: set[asyncio.Task] = set()


def _track_background_task(coro) -> asyncio.Task:
    """Schedule a coroutine as an asyncio task with a retained strong reference."""
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


def format_sse(event: str, data: dict) -> str:
    """Format an event and JSON payload according to the W3C SSE standard."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _extract_image_summary(full_answer: str, max_length: int = 200) -> str:
    """
    Extract a brief summary of what the vision agent analyzed from its response.
    Takes the first ~200 chars as a compact description for metadata storage.
    """
    if not full_answer:
        return ""
    # Take the first paragraph or max_length chars, whichever is shorter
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
    Coordinates Server-Sent Events (SSE) streaming for a chat turn.

    Lifecycle:
      1. If images are present, kicks off S3 upload concurrently so SSE starts immediately.
      2. Consumes domain events from the multi-agent orchestrator (`astream_graph_events`).
      3. Checks for client TCP disconnects on each event to terminate LLM execution early.
      4. Buffers generated tokens into `full_answer` for message persistence.
      5. In the `finally` block, uses `asyncio.shield` to guarantee database persistence
         even if the HTTP connection is aborted by the client mid-stream.
      6. Dispatches asynchronous background tasks (title generation, memory extraction)
         without delaying client stream termination.
      7. If vision agent was used, extracts an image summary and saves it in metadata.
    """
    full_answer: list[str] = []
    stream_error: bool = False
    executed_route: str = "general"

    # Start S3 image upload concurrently so it never blocks time-to-first-token
    upload_task: asyncio.Task[list[str]] | None = None
    if images:
        upload_task = _track_background_task(
            _upload_and_attach_images(pool, conversation_id, user_message_id, images)
        )

    try:
        async for evt in astream_graph_events(
            query=query,
            history=history,
            user_id=user_id,
            conversation_id=conversation_id,
            has_documents=has_documents,
            images=images,
            user_tz=user_tz,
            memory_enabled=memory_enabled,
            user_profile=user_profile,
        ):
            # Check if the client closed their browser tab or aborted the fetch connection.
            # Terminating here avoids wasting LLM token generation for disconnected clients.
            if await request.is_disconnected():
                logger.info("[Chat Stream] Client disconnected prematurely: conv_id=%s", conversation_id)
                break

            event_type = evt.get("event", "message")
            data = evt.get("data", {})

            if event_type == "token":
                content = data.get("content", "")
                if content:
                    full_answer.append(content)

            # Track which route executed for image summary logic
            if event_type == "done":
                executed_route = data.get("route", executed_route)

            yield format_sse(event_type, data)

    except Exception as err:
        stream_error = True
        logger.error("[Chat Stream] Stream generation failed: %s", err, exc_info=True)
        yield format_sse("error", {"message": "An error occurred while processing your request. Please try again."})

    finally:
        # Guarantee persistence of the generated content (or partial response on failure/disconnect).
        # Wrapped in asyncio.shield so the database write completes even if this coroutine's task
        # was cancelled due to an aborted client TCP connection.
        final_text = "".join(full_answer)
        saved_cancelled = False

        # Collect S3 image URLs if upload finished (or finishes within a brief grace window)
        image_urls: list[str] = []
        if upload_task is not None:
            try:
                image_urls = await asyncio.wait_for(asyncio.shield(upload_task), timeout=5.0)
            except TimeoutError:
                logger.debug("[Chat Stream] S3 image upload still in progress; continuing persistence.")
            except asyncio.CancelledError:
                saved_cancelled = True
            except Exception as exc:
                logger.warning("[Chat Stream] Could not collect S3 image URLs: %s", exc)

        if final_text:
            # Build assistant message metadata
            assistant_metadata = {}
            if images and executed_route == "vision_agent":
                # Store image summary so future turns know what was in the images
                summary = _extract_image_summary(final_text)
                if summary:
                    assistant_metadata["image_summaries"] = [summary]
                if image_urls:
                    assistant_metadata["image_urls"] = image_urls

            try:
                await asyncio.shield(
                    save_message(
                        pool, conversation_id, "assistant", final_text,
                        metadata=assistant_metadata or None,
                    )
                )
            except asyncio.CancelledError:
                saved_cancelled = True
            except Exception:
                logger.warning("[Chat Stream] Failed to persist assistant message to DB: conv_id=%s", conversation_id)

            # Extract user memories in the background; does not block the streaming completion.
            # We skip memory extraction if `has_documents` is true to prevent document facts
            # from leaking into the user's global memory profile and appearing in other conversations.
            if memory_enabled and not has_documents:
                _track_background_task(store_memories_background(user_id, query, final_text))

        # Auto-title first conversation message asynchronously if still named 'New Conversation'
        if not stream_error:
            try:
                current_title = await asyncio.shield(get_conversation_title(pool, conversation_id))
                if current_title == "New Conversation":
                    _track_background_task(auto_generate_title(pool, conversation_id, query))
            except asyncio.CancelledError:
                saved_cancelled = True
            except Exception as title_err:
                logger.warning("[Chat Stream] Auto-title check failed: %s", title_err)

        if saved_cancelled:
            raise asyncio.CancelledError()
