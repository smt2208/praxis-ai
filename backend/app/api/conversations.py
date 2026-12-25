from uuid import UUID

from fastapi import APIRouter, Request

import app.db.conversations as conversations
from app.api.dependencies import User
from app.schemas.conversations import NewConversation
from app.services.conversations import delete, list_messages

router = APIRouter(prefix="/conversations")


@router.get("")
async def recent(request: Request, user: User):
    rows = await conversations.recent(request.app.state.pool, user["id"])
    return {"conversations": [dict(row) for row in rows]}


@router.post("", status_code=201)
async def create(request: Request, user: User, body: NewConversation):
    pool = request.app.state.pool
    await conversations.prune(pool, user["id"])
    return {"conversation_id": await conversations.create(pool, user["id"], body.title)}


@router.get("/{cid}/messages")
async def messages(request: Request, user: User, cid: UUID):
    return await list_messages(request.app.state, user, cid)


@router.delete("/{cid}", status_code=204)
async def remove(request: Request, user: User, cid: UUID):
    await delete(request.app.state, user, cid)
