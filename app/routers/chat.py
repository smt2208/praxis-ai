"""
app/routers/chat.py

Chat HTTP endpoint — simple JSON request/response backed by the multi-agent orchestrator.
"""
import asyncio
import logging

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.dependencies import get_current_user, get_pool
from app.db.conversations import get_conversation_has_documents, verify_conversation_ownership
from app.db.messages import get_history, save_message
from app.db.users import get_user_by_id
from app.middleware.rate_limit import limiter
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat import handle_chat_turn

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
@limiter.limit("7/minute")
async def chat(
    request: Request,
    body: ChatRequest,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
) -> ChatResponse:
    """
    Standard request/response chat endpoint.

    Flow:
      1. Validates presence of either text message or uploaded image.
      2. Verifies conversation ownership.
      3. Concurrently fetches history, document status, and user profile.
      4. Saves the incoming user message to Postgres.
      5. Executes the orchestrator and returns the full response JSON.
    """
    if not body.message.strip() and not body.images:
        raise HTTPException(
            status_code=400,
            detail="Either a message or at least one image is required.",
        )

    owns = await verify_conversation_ownership(pool, body.conversation_id, current_user["id"])
    if not owns:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    history, has_documents, user_profile = await asyncio.gather(
        get_history(pool, body.conversation_id, limit=30),
        get_conversation_has_documents(pool, body.conversation_id),
        get_user_by_id(pool, current_user["id"]),
    )
    mem_enabled = (
        user_profile["memory_enabled"]
        if user_profile and user_profile.get("memory_enabled") is not None
        else True
    )

    saved_user_msg = body.message.strip() if body.message.strip() else "Describe and analyze the attached image(s)."
    msg_metadata = {}
    if body.images:
        msg_metadata["image_count"] = len(body.images)
    user_message_id = await save_message(
        pool, body.conversation_id, "user", saved_user_msg, metadata=msg_metadata or None
    )
    user_tz = request.headers.get("x-user-timezone")

    answer, route = await handle_chat_turn(
        pool=pool,
        user_id=current_user["id"],
        conversation_id=body.conversation_id,
        query=saved_user_msg,
        history=history,
        has_documents=has_documents,
        images=body.images,
        user_tz=user_tz,
        memory_enabled=mem_enabled,
        user_profile=user_profile,
        user_message_id=user_message_id,
    )

    return ChatResponse(answer=answer, route=route)
