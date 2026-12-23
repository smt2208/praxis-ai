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
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.core.dependencies import get_current_user, get_pool
from app.db import (
    create_conversation,
    get_conversation_documents,
    get_conversations_by_user,
    get_history,
    prune_empty_conversations,
    verify_conversation_ownership,
)
from app.schemas import (
    ConversationCreateRequest,
    ConversationListItem,
    ConversationListResponse,
    ConversationResponse,
    MessageResponse,
)
from app.services.conversations import delete_conversation_with_assets
from app.services.run_registry import get_active_run_for_conversation

router = APIRouter(prefix="/api/v1/conversations", tags=["Conversations"])


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Return all conversations belonging to the authenticated user."""
    rows = await get_conversations_by_user(pool, current_user["id"])
    # Prune stale empty conversations asynchronously so GET remains read-only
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
    owns = await verify_conversation_ownership(pool, conversation_id, current_user["id"])
    if not owns:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    rows = await get_history(pool, conversation_id, limit=50)
    result = []
    for r in rows:
        meta = r.get("metadata") or {}
        imgs = meta.get("image_urls") or []
        blocks = meta.get("blocks") or []
        result.append(
            MessageResponse(
                role=r["role"],
                content=r["content"],
                images=imgs,
                blocks=blocks,
                metadata=meta,
            )
        )
    return result


@router.get("/{conversation_id}/active-run")
async def get_active_run(
    conversation_id: str,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Return active streaming run metadata if a response is currently generating for this thread."""
    owns = await verify_conversation_ownership(pool, conversation_id, current_user["id"])
    if not owns:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    emitter = get_active_run_for_conversation(conversation_id, current_user["id"])
    if emitter is None:
        return {"active": False, "run_id": None, "last_seq": 0}
    return {"active": True, "run_id": emitter.run_id, "last_seq": emitter.seq}


@router.get("/{conversation_id}/documents", response_model=list[str])
async def get_documents(
    conversation_id: str,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Fetch filenames of ingested documents for a conversation."""
    owns = await verify_conversation_ownership(pool, conversation_id, current_user["id"])
    if not owns:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return await get_conversation_documents(pool, conversation_id)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conv(
    conversation_id: str,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """
    Delete a conversation, all associated message records, and vector embeddings.

    Executes a two-phase cleanup:
      1. Purges all associated document chunks from Qdrant vector database to avoid orphaned vectors.
      2. Deletes the Postgres conversation row, cascading to delete all associated messages.
    """
    owns = await verify_conversation_ownership(pool, conversation_id, current_user["id"])
    if not owns:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    await delete_conversation_with_assets(pool, conversation_id, current_user["id"])

