"""Initialize and release process-wide resources for FastAPI."""
import asyncio
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.core.http_client import close_http_client
from app.db.connection import init_db_pool
from app.integrations.memory import get_memory_client
from app.integrations.vector_store import close_vector_clients, get_qdrant_client, get_sparse_embeddings

logger = logging.getLogger(__name__)


async def _warmup(name: str, initialize: Callable[[], object]) -> None:
    """Optional integrations can retry on first use if startup warmup fails."""
    try:
        await asyncio.to_thread(initialize)
    except Exception as exc:
        logger.warning("Could not warm up %s: %s", name, exc)
    else:
        logger.info("%s ready", name)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()

    if settings.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", settings.openai_api_key)

    if settings.langchain_api_key and settings.langchain_tracing_v2.lower() == "true":
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = settings.langchain_api_key
        os.environ["LANGCHAIN_PROJECT"] = settings.langchain_project
        logger.info("[startup] LangSmith tracing enabled for project: %s", settings.langchain_project)

    async with AsyncExitStack() as resources:
        pool = await init_db_pool(settings)
        app.state.db_pool = pool
        resources.push_async_callback(pool.close)
        resources.callback(close_vector_clients)
        resources.callback(get_memory_client.cache_clear)
        resources.push_async_callback(close_http_client)

        await asyncio.gather(
            _warmup("FastEmbed", get_sparse_embeddings),
            _warmup("Qdrant", get_qdrant_client),
            _warmup("Mem0", get_memory_client),
        )
        yield
