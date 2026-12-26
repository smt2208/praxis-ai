"""FastAPI application assembly and HTTP exception handlers."""
# ruff: noqa: E402
import logging

# ── Logging must be configured before any other imports emit log records ──
from app.core.logging import configure_logging

configure_logging()

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.lifespan import lifespan
from app.middleware.rate_limit import limiter, rate_limit_handler
from app.middleware.request_logging import RequestLoggingMiddleware
from app.routers.auth import router as auth_router
from app.routers.chat import router as chat_router
from app.routers.conversations import router as conversations_router
from app.routers.health import router as health_router
from app.routers.ingest import router as ingest_router
from app.routers.memory import router as memory_router

logger = logging.getLogger(__name__)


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
        logger.error("Sanitized HTTP exception on %s", request.url.path)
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
