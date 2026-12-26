"""HTTP entry points for conversation-scoped document ingestion."""
import logging
import os
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.routers.dependencies import get_current_user, get_pool, require_conversation_owner
from app.schemas.ingest import IngestRequest, IngestResponse
from app.services.ingestion.pipeline import DuplicateDocumentError, ingest_document
from app.services.ingestion.sources import UploadTooLargeError, remote_document, uploaded_document

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/ingest", tags=["Ingestion"])

ALLOWED_EXTENSIONS = frozenset({".pdf", ".docx", ".pptx", ".txt", ".md"})


async def _ingest(
    pool: asyncpg.Pool,
    source: AbstractAsyncContextManager[Path],
    *,
    user_id: str,
    conversation_id: str,
    filename: str,
    failure_detail: str,
) -> int:
    await require_conversation_owner(pool, conversation_id, user_id)
    try:
        return await ingest_document(
            pool, source, filename=filename, user_id=user_id, conversation_id=conversation_id,
        )
    except DuplicateDocumentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("Ingestion failed for conversation %s (%s)", conversation_id, type(exc).__name__)
        raise HTTPException(status_code=500, detail=failure_detail) from exc


@router.post("", response_model=IngestResponse)
async def ingest(
    body: IngestRequest,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Ingest a document from a URL into the authenticated user's private knowledge base."""
    url = body.source_url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(
            status_code=400,
            detail=(
                "Only remote HTTP and HTTPS URLs are supported for URL ingestion. "
                "Please use the file upload endpoint for local files."
            ),
        )

    count = await _ingest(
        pool,
        remote_document(url),
        user_id=current_user["id"],
        conversation_id=body.conversation_id,
        filename=url.split("/")[-1].split("?")[0] or "document",
        failure_detail="Failed to ingest document from URL. Please check the URL and try again.",
    )
    return IngestResponse(message="Document ingested successfully.", documents_stored=count)


@router.post("/file", response_model=IngestResponse)
async def ingest_file(
    file: UploadFile = File(...),
    conversation_id: str = Form(...),
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Ingest a document directly via file upload (multipart/form-data)."""
    try:
        normalized_conv_id = str(UUID(conversation_id.strip()))
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="conversation_id must be a valid UUID.") from exc

    _, ext = os.path.splitext(file.filename or "")
    if ext.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {ext}. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    count = await _ingest(
        pool,
        uploaded_document(file.read, ext),
        user_id=current_user["id"],
        conversation_id=normalized_conv_id,
        filename=file.filename or "uploaded_file",
        failure_detail="Failed to parse and store uploaded file. Please verify the file format and try again.",
    )
    return IngestResponse(message="File ingested successfully.", documents_stored=count)
