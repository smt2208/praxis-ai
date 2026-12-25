import asyncio
import logging
from contextlib import AsyncExitStack, asynccontextmanager

import httpx
from fastapi import FastAPI
from openai import AsyncOpenAI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.conversations import router as conversations_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.memory import router as memory_router
from app.config import Settings
from app.core.rate_limit import limiter
from app.db.connection import migrate, open_pool
from app.integrations.storage import storage_client
from app.integrations.vector_store import open_vectors


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    # Share clients across requests. The stack closes them even if startup fails halfway.
    async with AsyncExitStack() as stack:
        app.state.settings = settings
        pool = await open_pool(settings)
        stack.push_async_callback(pool.close)
        await migrate(pool)
        app.state.pool = pool
        app.state.qdrant = await stack.enter_async_context(
            httpx.AsyncClient(
                base_url=settings.qdrant_url,
                headers={"api-key": settings.qdrant_api_key}
                if settings.qdrant_api_key
                else {},
                timeout=20,
            )
        )
        app.state.http = await stack.enter_async_context(httpx.AsyncClient(timeout=15))
        app.state.llm = None
        if settings.openai_api_key:
            app.state.llm = await stack.enter_async_context(
                AsyncOpenAI(api_key=settings.openai_api_key, timeout=40, max_retries=0)
            )
        app.state.vectors = await open_vectors(settings, stack)
        app.state.memory = None
        app.state.s3 = None
        if settings.aws_s3_bucket:
            app.state.s3 = await asyncio.to_thread(storage_client, settings)
            stack.callback(app.state.s3.close)
        yield


app = FastAPI(title="Praxis AI", version="2", lifespan=lifespan)
app.include_router(health_router)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(auth_router, prefix="/api/v2")
app.include_router(conversations_router, prefix="/api/v2")
app.include_router(chat_router, prefix="/api/v2")
app.include_router(documents_router, prefix="/api/v2")
app.include_router(memory_router, prefix="/api/v2")
