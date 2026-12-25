from uuid import UUID

from fastapi import APIRouter, Form, Request, UploadFile

from app.api.dependencies import User
from app.db.documents import ready
from app.schemas.documents import ImportDocument
from app.services.conversations import require_conversation
from app.services.documents import ingest

router = APIRouter()


@router.post("/documents")
async def from_url(request: Request, user: User, body: ImportDocument):
    return await ingest(
        request.app.state, user, body.conversation_id, source_url=body.source_url
    )


@router.post("/documents/file")
async def from_file(
    request: Request, user: User, file: UploadFile, conversation_id: UUID = Form()
):
    return await ingest(request.app.state, user, conversation_id, upload=file)


@router.get("/conversations/{cid}/documents")
async def list_documents(request: Request, user: User, cid: UUID):
    state = request.app.state
    await require_conversation(state, user, cid)
    return [row["filename"] for row in await ready(state.pool, cid)]
