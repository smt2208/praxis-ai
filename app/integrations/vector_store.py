"""
app/integrations/vector_store.py

Single source of truth for Qdrant client, dense/sparse embeddings, and vector operations.

All heavy objects (QdrantClient, OpenAIEmbeddings, FastEmbedSparse) are lazily created
and cached once per process, then pre-warmed by `app/lifespan.py` at startup.
"""
import asyncio
import logging
from functools import lru_cache

from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_qdrant import FastEmbedSparse, QdrantVectorStore, RetrievalMode
from langsmith import traceable
from pydantic import SecretStr
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue

from app.config import get_settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Cached singletons
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_qdrant_client() -> QdrantClient:
    """Return a shared QdrantClient connected using application Settings."""
    settings = get_settings()
    return QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key or None,
    )


@lru_cache(maxsize=1)
def get_dense_embeddings() -> OpenAIEmbeddings:
    """Return a shared OpenAIEmbeddings instance."""
    settings = get_settings()
    return OpenAIEmbeddings(
        model=settings.embedding_model,
        api_key=SecretStr(settings.openai_api_key),
    )


@lru_cache(maxsize=1)
def get_sparse_embeddings() -> FastEmbedSparse:
    """Return a shared FastEmbed BM25 sparse embedding model (loaded once in RAM)."""
    settings = get_settings()
    return FastEmbedSparse(model_name=settings.sparse_model)


@lru_cache(maxsize=4)
def get_vector_store(collection_name: str | None = None) -> QdrantVectorStore:
    """Return a cached QdrantVectorStore bound to the shared Qdrant and embedding clients."""
    settings = get_settings()
    target_collection = collection_name or settings.qdrant_collection_name
    return QdrantVectorStore(
        client=get_qdrant_client(),
        collection_name=target_collection,
        embedding=get_dense_embeddings(),
        sparse_embedding=get_sparse_embeddings(),
        retrieval_mode=RetrievalMode.HYBRID,
        vector_name="dense",
        sparse_vector_name="sparse",
    )


def close_vector_clients() -> None:
    """Close the shared QdrantClient and reset caches on application shutdown."""
    if get_qdrant_client.cache_info().currsize > 0:
        try:
            get_qdrant_client().close()
        except Exception as exc:
            logger.warning("[qdrant] Error closing QdrantClient: %s", exc)
    get_vector_store.cache_clear()
    get_qdrant_client.cache_clear()
    get_dense_embeddings.cache_clear()
    get_sparse_embeddings.cache_clear()


# ---------------------------------------------------------------------------
# Filter & vector operations
# ---------------------------------------------------------------------------

def build_conversation_filter(conversation_id: str, user_id: str | None = None) -> Filter:
    """
    Build a Qdrant Filter matching both top-level and nested `metadata.*` payload schemas
    for backwards compatibility across ingested points.
    """
    if user_id is not None:
        return Filter(
            should=[
                Filter(
                    must=[
                        FieldCondition(key="user_id", match=MatchValue(value=user_id)),
                        FieldCondition(key="conversation_id", match=MatchValue(value=conversation_id)),
                    ]
                ),
                Filter(
                    must=[
                        FieldCondition(key="metadata.user_id", match=MatchValue(value=user_id)),
                        FieldCondition(key="metadata.conversation_id", match=MatchValue(value=conversation_id)),
                    ]
                ),
            ]
        )

    return Filter(
        should=[
            Filter(must=[FieldCondition(key="conversation_id", match=MatchValue(value=conversation_id))]),
            Filter(must=[FieldCondition(key="metadata.conversation_id", match=MatchValue(value=conversation_id))]),
        ]
    )


def scroll_document_chunks(user_filter: Filter) -> list:
    """Scroll ALL chunks for this conversation from Qdrant."""
    collection_name = get_settings().qdrant_collection_name
    qdrant_client = get_qdrant_client()
    all_chunks = []
    offset = None
    while True:
        results, offset = qdrant_client.scroll(
            collection_name=collection_name,
            scroll_filter=user_filter,
            limit=100,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        all_chunks.extend(results)
        if offset is None:
            break
    return all_chunks


@traceable(name="Store Vector Documents", run_type="retriever")
def upsert_documents(docs: list[Document], collection_name: str | None = None) -> int:
    """
    Generate hybrid embeddings (using shared dense/sparse models) and upsert into Qdrant.
    Uses `from_documents(..., force_recreate=False)` so the collection is auto-created on first run.
    """
    settings = get_settings()
    target_collection = collection_name or settings.qdrant_collection_name
    QdrantVectorStore.from_documents(
        documents=docs,
        embedding=get_dense_embeddings(),
        sparse_embedding=get_sparse_embeddings(),
        collection_name=target_collection,
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key or None,
        retrieval_mode=RetrievalMode.HYBRID,
        vector_name="dense",
        sparse_vector_name="sparse",
        force_recreate=False,
    )
    return len(docs)


async def delete_conversation_chunks(conversation_id: str) -> None:
    """
    Delete all vector chunks in Qdrant belonging to the given conversation.
    Errors are logged rather than raised so a Qdrant blip never blocks Postgres deletion.
    """
    settings = get_settings()
    try:
        client = get_qdrant_client()
        conv_filter = build_conversation_filter(conversation_id)
        await asyncio.to_thread(
            client.delete,
            collection_name=settings.qdrant_collection_name,
            points_selector=conv_filter,
        )
        logger.info("[qdrant] Deleted chunks for conversation %s", conversation_id)
    except Exception as exc:
        logger.warning("[qdrant] Could not delete chunks for conversation %s: %s", conversation_id, exc)


async def check_qdrant_health() -> str:
    """Verify Qdrant connectivity using the shared client. Returns 'ok' or an error string."""
    try:
        client = get_qdrant_client()
        await asyncio.to_thread(client.get_collections)
        return "ok"
    except Exception as exc:
        return f"error: {exc}"
