"""Generate and save complete chat turns, then schedule optional follow-up work."""
import asyncio
import logging
from collections.abc import Callable

import asyncpg
from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.orchestrator import run_orchestrator
from app.agents.types import AgentRoute
from app.core.llm import get_fast_llm
from app.db.conversations import get_conversation_has_documents, get_conversation_title, update_conversation_title
from app.db.messages import attach_message_image_urls, get_history, save_chat_turn
from app.db.users import get_user_by_id
from app.integrations.image_storage import upload_images_to_s3
from app.integrations.memory import retrieve_memories, store_memories
from app.schemas.chat import ChatRequest, MessageResponse

logger = logging.getLogger(__name__)


class ChatGenerationError(Exception):
    """The orchestrator failed to produce an answer."""


async def process_chat(
    pool: asyncpg.Pool,
    user_id: str,
    body: ChatRequest,
    user_tz: str | None,
    schedule: Callable[..., None],
) -> MessageResponse:
    conversation_id = body.conversation_id
    query = body.message.strip() or "Describe and analyze the attached image(s)."
    history, has_documents, profile = await asyncio.gather(
        get_history(pool, conversation_id, limit=30),
        get_conversation_has_documents(pool, conversation_id),
        get_user_by_id(pool, user_id),
    )
    memory_enabled = (profile or {}).get("memory_enabled") is not False

    try:
        memory_context = await asyncio.to_thread(retrieve_memories, user_id, query) if memory_enabled else ""
        route, answer = await run_orchestrator(
            query=query,
            history=history,
            user_id=user_id,
            conversation_id=conversation_id,
            has_documents=has_documents,
            images=body.images,
            user_tz=user_tz,
            memory_context=memory_context,
            user_profile=profile,
        )
    except Exception as exc:
        logger.exception("Chat generation failed for conversation %s", conversation_id)
        raise ChatGenerationError from exc
    if not answer.strip():
        raise ChatGenerationError("Empty assistant reply")

    user_metadata = {"image_count": len(body.images)} if body.images else {}
    reply = MessageResponse(role="assistant", content=answer, metadata={"route": route.value})
    if body.images and route == AgentRoute.VISION:
        reply.metadata["image_summaries"] = [_extract_image_summary(answer)]

    user_message_id = await save_chat_turn(
        pool, conversation_id, query, answer, user_metadata, reply.metadata,
    )

    if body.images:
        schedule(_upload_and_attach_images, pool, conversation_id, user_message_id, body.images)
    schedule(auto_generate_title, pool, conversation_id, query)
    # Keep facts from uploaded documents out of the user's cross-conversation memory.
    if memory_enabled and not has_documents:
        schedule(store_memories, user_id, query, answer)

    return reply


def _extract_image_summary(full_answer: str, max_length: int = 200) -> str:
    """Store a short first paragraph for later image follow-ups."""
    first_para = full_answer.split("\n\n")[0].strip()
    summary = first_para[:max_length]
    if len(first_para) > max_length:
        summary += "..."
    return summary


async def _upload_and_attach_images(
    pool: asyncpg.Pool,
    conversation_id: str,
    user_message_id: str,
    images: list[str],
) -> None:
    """Store image URLs on the user message so history displays each image once."""
    try:
        urls = await upload_images_to_s3(images, conversation_id)
        if urls:
            await attach_message_image_urls(pool, user_message_id, urls)
    except Exception:
        logger.exception("Could not persist images for conversation %s", conversation_id)


async def auto_generate_title(pool: asyncpg.Pool, conversation_id: str, first_message: str) -> None:
    """Generate a short title only while the conversation still has its default name."""
    try:
        if await get_conversation_title(pool, conversation_id) != "New Conversation":
            return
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
