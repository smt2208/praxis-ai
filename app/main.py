"""
main.py — FastAPI application entry point

Startup sequence (via lifespan):
  1. Configure structured logging
  2. Load & validate settings
  3. Connect asyncpg pool → create / migrate tables
  4. Attach rate limiter & middleware
  5. Include modular APIRouters
  6. App ready (v1.1.0-prod)
"""
# ruff: noqa: E402
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import logging
import os

# ── Logging must be configured before any other imports emit log records ──
from app.core.logging import configure_logging
configure_logging()

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.config import get_settings
from app.core.http_client import close_http_client
from app.db.connection import init_db_pool
from app.routers.auth import router as auth_router
from app.routers.health import router as health_router
from app.routers.conversations import router as conversations_router
from app.routers.chat import router as chat_router
from app.routers.ingest import router as ingest_router
from app.routers.memory import router as memory_router
from app.services.vector_store import close_vector_clients
from app.services.warmup import warmup_all_services
from app.middleware.rate_limit import limiter, rate_limit_handler
from app.middleware.request_logging import RequestLoggingMiddleware

logger = logging.getLogger(__name__)


# --- Lifespan ----------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    # ── Startup ──────────────────────────────────────────────────────
    if settings.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", settings.openai_api_key)

    if settings.langchain_api_key and settings.langchain_tracing_v2.lower() == "true":
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = settings.langchain_api_key
        os.environ["LANGCHAIN_PROJECT"] = settings.langchain_project
        logger.info("[startup] LangSmith tracing enabled for project: %s", settings.langchain_project)

    logger.info("[startup] Connecting to PostgreSQL...")
    app.state.db_pool = await init_db_pool(settings)
    logger.info("[startup] Database ready. Tables ensured.")

    # Pre-warm FastEmbed BM25 sparse model, Qdrant client, and Mem0 memory instance
    await warmup_all_services()

    yield

    # ── Shutdown ─────────────────────────────────────────────────────
    logger.info("[shutdown] Closing shared HTTP, vector, and database clients...")
    await close_http_client()
    close_vector_clients()
    await app.state.db_pool.close()


# --- App ---------------------------------------------------------------

app = FastAPI(
    title="Praxis",
    description="Stateless Hierarchical Multi-Agent API",
    version="1.0.0",
    lifespan=lifespan,
)

# Rate limiter — must be set before any route uses @limiter.limit()
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_handler)
app.add_middleware(SlowAPIMiddleware)

# Request ID propagation + structured access logging
app.add_middleware(RequestLoggingMiddleware)


# --- Global User-Friendly Exception Handlers ---------------------------

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """
    Catch-all for any unhandled internal server error across all endpoints/modules.
    Logs the full exception traceback for developers, but returns a clean,
    user-friendly error message to the client (no technical codes or stack traces).
    """
    logger.exception("[Unhandled Error] Path: %s | Error: %s", request.url.path, str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected error occurred while processing your request. Please try again or contact support."},
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Sanitize HTTP exceptions so users always see clean, professional messages."""
    detail = str(exc.detail) if exc.detail else "An error occurred."
    if "Traceback" in detail or "Error code:" in detail or "rate_limit_exceeded" in detail:
        logger.error("[HTTP Exception Sanitized] Path: %s | Raw Detail: %s", request.url.path, detail)
        detail = "The service encountered a temporary issue while processing your request. Please try again in a moment."

    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Modular APIRouters
app.include_router(auth_router)
app.include_router(health_router)
app.include_router(conversations_router)
app.include_router(chat_router)
app.include_router(ingest_router)
app.include_router(memory_router)


# --- Dev runner --------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    _settings = get_settings()
    uvicorn.run("app.main:app", host=_settings.api_host, port=_settings.api_port, reload=_settings.api_reload)
