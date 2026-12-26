"""Validate, index and record a document in an authorized conversation."""
import asyncio
import logging
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import asyncpg
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langsmith import traceable

from app.config import get_settings
from app.db.conversations import mark_conversation_has_documents
from app.db.documents import add_conversation_document, check_document_exists
from app.integrations.vector_store import upsert_documents
from app.services.ingestion.parsing import parse_document

logger = logging.getLogger(__name__)


class DuplicateDocumentError(Exception):
    """A document with this name already exists in the conversation."""


@traceable(name="Chunk Texts", run_type="chain")
def chunk_texts(pages: list[str], source: str, user_id: str, conversation_id: str) -> list[Document]:
    """Split page texts into overlapping chunks with per-conversation metadata."""
    settings = get_settings()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    all_docs = []
    for page_num, text in enumerate(pages, start=1):
        chunks = splitter.split_text(text)
        for chunk in chunks:
            all_docs.append(Document(
                page_content=chunk,
                metadata={"source": source, "page": page_num, "user_id": user_id, "conversation_id": conversation_id},
            ))
    return all_docs


@traceable(name="Ingest Document Pipeline", run_type="chain")
async def _index_document(path: Path, filename: str, user_id: str, conversation_id: str) -> int:
    pages = await asyncio.to_thread(parse_document, path)
    if not pages:
        raise ValueError("Parser returned no text from the document.")
    docs = await asyncio.to_thread(chunk_texts, pages, filename, user_id, conversation_id)
    count = await asyncio.to_thread(upsert_documents, docs, collection_name=get_settings().qdrant_collection_name)
    logger.info("Indexed %d chunks from %d pages in conversation %s", count, len(pages), conversation_id)
    return count


async def ingest_document(
    pool: asyncpg.Pool,
    source: AbstractAsyncContextManager[Path],
    *,
    filename: str,
    user_id: str,
    conversation_id: str,
) -> int:
    # Delay reading the upload or fetching the URL until duplicate checks pass.
    if await check_document_exists(pool, conversation_id, filename):
        raise DuplicateDocumentError(
            f"'{filename}' has already been uploaded to this conversation. "
            "Upload it to a different conversation or rename the file."
        )

    async with source as path:
        count = await _index_document(path, filename, user_id, conversation_id)

    await mark_conversation_has_documents(pool, conversation_id)
    await add_conversation_document(pool, conversation_id, filename)
    return count
