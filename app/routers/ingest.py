"""
app/routers/ingest.py

Document ingestion endpoints:
  POST /api/v1/ingest       → Ingest document from a remote URL
  POST /api/v1/ingest/file  → Ingest document via multipart/form-data upload

Supports PDF, DOCX, PPTX, TXT, and Markdown files up to Settings.max_upload_bytes (default 20MB).
Documents are scoped to specific conversation threads for tenant data isolation.
"""
import logging
import os
import tempfile
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.config import get_settings
from app.core.dependencies import get_current_user, get_pool
from app.db.conversations import (
    mark_conversation_has_documents,
    verify_conversation_ownership,
)
from app.db.documents import (
    add_conversation_document,
    check_document_exists,
)
from app.schemas.ingest import IngestRequest, IngestResponse
from app.services.ingestion import ingest_document

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ingest", tags=["Ingestion"])

ALLOWED_EXTENSIONS = frozenset({".pdf", ".docx", ".pptx", ".txt", ".md"})


async def _validate_conversation_and_duplicate(
    pool: asyncpg.Pool,
    conversation_id: str,
    user_id: str,
    filename: str,
) -> None:
    """Verify conversation ownership and ensure the filename is not already ingested."""
    owns = await verify_conversation_ownership(pool, conversation_id, user_id)
    if not owns:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    if await check_document_exists(pool, conversation_id, filename):
        raise HTTPException(
            status_code=409,
            detail=(
                f"'{filename}' has already been uploaded to this conversation. "
                "Upload it to a different conversation or rename the file."
            ),
        )


async def _ingest_and_record(
    *,
    pool: asyncpg.Pool,
    source_url: str,
    user_id: str,
    conversation_id: str,
    filename: str,
    failure_detail: str,
    log_label: str,
) -> int:
    """Run the ingestion pipeline and record document metadata in Postgres."""
    try:
        count = await ingest_document(
            source_url=source_url,
            user_id=user_id,
            conversation_id=conversation_id,
            original_filename=filename,
        )
        await mark_conversation_has_documents(pool, conversation_id)
        await add_conversation_document(pool, conversation_id, filename)
        return count
    except ValueError as ve:
        logger.warning("[ingestion] %s validation error: %s", log_label, ve)
        raise HTTPException(status_code=422, detail=str(ve)) from ve
    except Exception as exc:
        logger.error("[ingestion] %s failed: %s", log_label, exc)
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

    filename = url.split("/")[-1].split("?")[0] or "document"
    await _validate_conversation_and_duplicate(pool, body.conversation_id, current_user["id"], filename)

    count = await _ingest_and_record(
        pool=pool,
        source_url=url,
        user_id=current_user["id"],
        conversation_id=body.conversation_id,
        filename=filename,
        failure_detail="Failed to ingest document from URL. Please check the URL and try again.",
        log_label="URL ingestion",
    )

    return IngestResponse(
        message="Document ingested successfully.",
        documents_stored=count,
    )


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

    filename = file.filename or "uploaded_file"
    await _validate_conversation_and_duplicate(pool, normalized_conv_id, current_user["id"], filename)

    max_upload_bytes = get_settings().max_upload_bytes
    contents = await file.read()
    if len(contents) > max_upload_bytes:
        max_mb = max_upload_bytes // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"File too large. Maximum upload size is {max_mb} MB.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(contents)
        tmp_path = tmp.name

    try:
        count = await _ingest_and_record(
            pool=pool,
            source_url=tmp_path,
            user_id=current_user["id"],
            conversation_id=normalized_conv_id,
            filename=filename,
            failure_detail="Failed to parse and store uploaded file. Please verify the file format and try again.",
            log_label="File ingestion",
        )
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    return IngestResponse(
        message="File ingested successfully.",
        documents_stored=count,
    )
