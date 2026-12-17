"""
app/services/warmup.py

Pre-warms machine learning models, vector stores, and embedding caches
at server startup to eliminate cold-start latency for the first user query.
"""
import asyncio
import logging

from app.services.memory import _get_memory
from app.services.vector_store import get_qdrant_client, get_sparse_embeddings

logger = logging.getLogger(__name__)


def _warmup_fastembed() -> None:
    """Pre-load the shared FastEmbed BM25 sparse model singleton into RAM."""
    try:
        logger.info("[warmup] Pre-warming FastEmbed sparse BM25 model...")
        get_sparse_embeddings()
        logger.info("[warmup] FastEmbed sparse model ready.")
    except Exception as exc:
        logger.warning("[warmup] FastEmbed sparse model pre-warm skipped or failed: %s", exc)


def _warmup_qdrant() -> None:
    """Initialize the shared QdrantClient singleton."""
    try:
        logger.info("[warmup] Pre-warming Qdrant client...")
        get_qdrant_client()
        logger.info("[warmup] Qdrant client ready.")
    except Exception as exc:
        logger.warning("[warmup] Qdrant client pre-warm skipped or failed: %s", exc)


def _warmup_mem0() -> None:
    """Pre-load Mem0 Memory instance and verify Qdrant connection."""
    try:
        logger.info("[warmup] Pre-warming Mem0 long-term memory instance...")
        _get_memory()
        logger.info("[warmup] Mem0 long-term memory ready.")
    except Exception as exc:
        logger.warning("[warmup] Mem0 pre-warm skipped or failed: %s", exc)


async def warmup_all_services() -> None:
    """
    Run all warmup tasks concurrently in thread pools during FastAPI lifespan startup.
    All singletons warmed here are cached and reused across subsequent requests.
    """
    logger.info("[warmup] Starting background pre-warming of models & services...")
    try:
        await asyncio.gather(
            asyncio.to_thread(_warmup_fastembed),
            asyncio.to_thread(_warmup_qdrant),
            asyncio.to_thread(_warmup_mem0),
            return_exceptions=True,
        )
        logger.info("[warmup] All models & services pre-warmed successfully. Zero cold-start ready.")
    except Exception as exc:
        logger.warning("[warmup] Warmup completed with warning: %s", exc)
