"""
app/routers/chat.py

Chat HTTP endpoints — thin router that delegates to the orchestrator and services.
"""
import asyncio
import logging

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.core.dependencies import get_current_user, get_pool
from app.db import (
    get_conversation_has_documents,
    get_history,
    get_user_by_id,
    save_message,
    verify_conversation_ownership,
)
from app.middleware.rate_limit import limiter
from app.schemas import ChatRequest
from app.services.chat_stream import stream_chat_response, stream_from_emitter
from app.services.run_registry import get_run

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Chat"])


@router.post("/chat/stream")
@limiter.limit("7/minute")
async def chat_stream(
    request: Request,
    body: ChatRequest,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """
    Streaming chat endpoint via Server-Sent Events (SSE).

    Flow:
      1. Validates presence of either text message or uploaded image.
      2. Verifies session ownership to prevent cross-tenant message injection.
      3. Concurrently fetches conversation history, document status, memory settings,
         and user profile via asyncio.gather to minimize latency before stream start.
      4. Saves the incoming user message to Postgres.
      5. Returns a Starlette StreamingResponse with headers tuned to disable reverse-proxy buffering.
    """
    if not body.message.strip() and not body.images:
        raise HTTPException(
            status_code=400,
            detail="Either a message or at least one image is required.",
        )

    owns = await verify_conversation_ownership(pool, body.conversation_id, current_user["id"])
    if not owns:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    # Concurrently execute 3 database lookups in parallel (user_profile already includes memory_enabled)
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
    # Attach image metadata so future turns know images were shared in this turn
    msg_metadata = {}
    if body.images:
        msg_metadata["image_count"] = len(body.images)
    user_message_id = await save_message(
        pool, body.conversation_id, "user", saved_user_msg, metadata=msg_metadata or None
    )
    user_tz = request.headers.get("x-user-timezone")

    event_generator = stream_chat_response(
        request=request,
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

    return StreamingResponse(
        event_generator,
        media_type="text/event-stream",
        headers={
            # Prevent browser and intermediate caching of the streaming responses
            "Cache-Control": "no-cache",
            # Maintain persistent HTTP connection for the duration of the stream
            "Connection": "keep-alive",
            # Disables response buffering in Nginx and Cloudflare so SSE chunks stream immediately
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/chat/runs/{run_id}/stream")
async def resume_chat_run_stream(
    run_id: str,
    request: Request,
    after_seq: int = 0,
    current_user: dict = Depends(get_current_user),
):
    """
    Replay missed events (`seq > after_seq`) and tail live events for an active or
    recently finished chat run belonging to the authenticated user.
    """
    emitter = get_run(run_id, current_user["id"])
    if emitter is None:
        raise HTTPException(status_code=404, detail="Active stream run not found.")

    return StreamingResponse(
        stream_from_emitter(request, emitter, after_seq=after_seq, agent_task=None),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

