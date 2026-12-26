"""Authenticated single-turn JSON chat endpoint."""
import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from app.middleware.rate_limit import limiter
from app.routers.dependencies import get_current_user, get_pool, require_conversation_owner
from app.schemas.chat import ChatRequest, MessageResponse
from app.services.chat import ChatGenerationError, process_chat

router = APIRouter(prefix="/api/v1", tags=["Chat"])


@router.post("/chat", response_model=MessageResponse)
@limiter.limit("7/minute")
async def chat(
    request: Request,
    body: ChatRequest,
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
) -> MessageResponse:
    """Return a complete assistant message after the turn has been saved."""
    if not body.message.strip() and not body.images:
        raise HTTPException(status_code=400, detail="Either a message or at least one image is required.")

    user_id = current_user["id"]
    await require_conversation_owner(pool, body.conversation_id, user_id)

    try:
        return await process_chat(
            pool=pool,
            user_id=user_id,
            body=body,
            user_tz=request.headers.get("x-user-timezone"),
            schedule=background_tasks.add_task,
        )
    except ChatGenerationError as exc:
        raise HTTPException(status_code=502, detail="Could not generate a reply. Please try again.") from exc
