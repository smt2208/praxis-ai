"""
app/routers/conversations.py

Conversation management endpoints:
  GET    /api/v1/conversations                     → list user's conversations
  POST   /api/v1/conversations                     → create new conversation
  GET    /api/v1/conversations/{id}/messages       → retrieve message history
  GET    /api/v1/conversations/{id}/documents      → list ingested documents
  DELETE /api/v1/conversations/{id}                → delete conversation and related vector data
"""
import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends

from app.db.conversations import create_conversation, get_conversations_by_user, prune_empty_conversations
from app.db.documents import get_conversation_documents
from app.db.messages import get_history
from app.routers.dependencies import get_current_user, get_pool, require_conversation_owner
from app.schemas.chat import MessageResponse
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationListItem,
    ConversationListResponse,
    ConversationResponse,
)
from app.services.conversations import delete_conversation_with_assets

router = APIRouter(prefix="/api/v1/conversations", tags=["Conversations"])


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Return all conversations belonging to the authenticated user."""
    rows = await get_conversations_by_user(pool, current_user["id"])
    # Let the client receive the list before pruning abandoned conversations.
    background_tasks.add_task(prune_empty_conversations, pool, current_user["id"])
    items = [
        ConversationListItem(
            conversation_id=str(r["id"]),
            title=r["title"],
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]
    return ConversationListResponse(conversations=items)


@router.post("", response_model=ConversationResponse, status_code=201)
async def new_conversation(
    body: ConversationCreateRequest,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Create a new conversation thread for the authenticated user."""
    conv_id = await create_conversation(pool, current_user["id"], body.title)
    return ConversationResponse(conversation_id=conv_id)


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
async def get_messages(
    conversation_id: str,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Fetch the message history for a conversation (must belong to the user)."""
    await require_conversation_owner(pool, conversation_id, current_user["id"])
    rows = await get_history(pool, conversation_id, limit=50)
    result = []
    for r in rows:
        meta = r.get("metadata") or {}
        imgs = meta.get("image_urls") or []
        result.append(
            MessageResponse(
                role=r["role"],
                content=r["content"],
                images=imgs,
                metadata=meta,
            )
        )
    return result


@router.get("/{conversation_id}/documents", response_model=list[str])
async def get_documents(
    conversation_id: str,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Fetch filenames of ingested documents for a conversation."""
    await require_conversation_owner(pool, conversation_id, current_user["id"])
    return await get_conversation_documents(pool, conversation_id)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conv(
    conversation_id: str,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Attempt vector and image cleanup before cascading the PostgreSQL deletion."""
    await require_conversation_owner(pool, conversation_id, current_user["id"])

    await delete_conversation_with_assets(pool, conversation_id, current_user["id"])

