"""
app/services/chat.py

Chat business logic:
  - Request/response chat turn execution via the multi-agent orchestrator
  - S3 image upload & message persistence
  - Background post-processing (auto-titling, Mem0 memory extraction)
"""
import asyncio
import logging

import asyncpg
from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.orchestrator import run_orchestrator
from app.core.llm import get_fast_llm
from app.db.conversations import get_conversation_title, update_conversation_title
from app.db.messages import attach_message_image_urls, save_message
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
                logger.warning("[Chat] Could not attach image_urls to user message: %s", db_exc)
        return urls
    except Exception as exc:
        logger.warning("[Chat] S3 image upload failed (continuing without): %s", exc)
        return []


async def auto_generate_title(pool: asyncpg.Pool, conversation_id: str, first_message: str) -> None:
    """Background task to generate a descriptive 3-5 word title like ChatGPT/Claude."""
    try:
        title_llm = get_fast_llm(temperature=0.5)
        response = await title_llm.ainvoke([
            SystemMessage(content="Create a concise, 3-5 word title summarizing the user's prompt. Do NOT use quotes or trailing punctuation. Keep it short like a ChatGPT sidebar title."),
            HumanMessage(content=first_message),
        ])
        content = response.content if isinstance(response.content, str) else str(response.content)
        new_title = content.strip().strip('"').strip("'")
        if new_title:
            await update_conversation_title(pool, conversation_id, new_title)
    except Exception as e:
        logger.warning("[auto-title] Could not auto-title conversation: %s", e)


async def handle_chat_turn(
    *,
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
) -> tuple[str, str]:
    """
    Execute a complete chat turn and return (answer, route).

    Lifecycle:
      1. If images are present, starts S3 upload concurrently.
      2. Runs the multi-agent orchestrator (`run_orchestrator`).
      3. Persists the assistant response (with optional vision metadata) to Postgres.
      4. Schedules background memory extraction (when no docs) and auto-titling.
    """
    upload_task: asyncio.Task[list[str]] | None = None
    if images:
        upload_task = _track_background_task(
            _upload_and_attach_images(pool, conversation_id, user_message_id, images)
        )

    final_text, executed_route = await run_orchestrator(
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

    image_urls: list[str] = []
    if upload_task is not None:
        try:
            image_urls = await asyncio.wait_for(asyncio.shield(upload_task), timeout=5.0)
        except TimeoutError:
            logger.debug("[Chat] S3 image upload still in progress; continuing persistence.")
        except Exception as exc:
            logger.warning("[Chat] Could not collect S3 image URLs: %s", exc)

    if final_text:
        assistant_metadata: dict = {}
        if images and executed_route == "vision_agent":
            summary = _extract_image_summary(final_text)
            if summary:
                assistant_metadata["image_summaries"] = [summary]
            if image_urls:
                assistant_metadata["image_urls"] = image_urls

        try:
            await save_message(
                pool,
                conversation_id,
                "assistant",
                final_text,
                metadata=assistant_metadata or None,
            )
        except Exception:
            logger.warning("[Chat] Failed to persist assistant message to DB: conv_id=%s", conversation_id)

        if memory_enabled and not has_documents:
            _track_background_task(store_memories_background(user_id, query, final_text))

    try:
        current_title = await get_conversation_title(pool, conversation_id)
        if current_title == "New Conversation":
            _track_background_task(auto_generate_title(pool, conversation_id, query))
    except Exception as title_err:
        logger.warning("[Chat] Auto-title check failed: %s", title_err)

    return final_text, executed_route
