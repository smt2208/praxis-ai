import asyncio
import logging

import httpx
from fastapi import HTTPException

import app.db.documents as documents
from app.integrations.download import download
from app.integrations.vector_store import delete_vectors
from app.rag.indexing import index
from app.rag.parser import parse
from app.services.conversations import require_conversation


async def ingest(state, user, cid, *, upload=None, source_url=None):
    await require_conversation(state, user, cid)
    if upload:
        filename = upload.filename
        # Read one extra byte to distinguish a file at the limit from an oversized one.
        data = await upload.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(413, "File uploads are limited to 20 MB.")
    else:
        try:
            filename, data = await asyncio.wait_for(download(source_url), timeout=40)
        except (httpx.HTTPError, TimeoutError):
            raise HTTPException(400, "Document download failed.") from None
    if not filename or len(filename) > 255 or not data:
        raise HTTPException(422, "Missing filename or empty document.")
    doc_id = await documents.reserve(state.pool, cid, filename)
    if not doc_id:
        raise HTTPException(409, "This filename is already in the conversation.")
    metadata = {
        "user_id": str(user["id"]),
        "conversation_id": str(cid),
        "doc_id": str(doc_id),
        "filename": filename,
    }
    try:
        pages = await parse(state, filename, data)
        count = await index(state, pages, metadata)
        # Publish only after every batch is indexed. The chat may have been deleted meanwhile.
        if not await documents.finish(state.pool, doc_id, count):
            raise HTTPException(404, "Conversation no longer exists.")
        return {"filename": filename, "documents_stored": count}
    except Exception as exc:
        # Release the filename for retry and remove only this upload's partial vectors.
        await documents.discard(state.pool, doc_id)
        try:
            await delete_vectors(state, user["id"], cid, [doc_id])
        except Exception:
            logging.warning("Could not clean up document %s", doc_id)
        if isinstance(exc, HTTPException):
            raise
        logging.error("Indexing failed (%s)", type(exc).__name__)
        raise HTTPException(502, "Could not index the document.") from None
