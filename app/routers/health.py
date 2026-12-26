"""
app/routers/health.py

System health and readiness probes for load balancers and orchestrators.
"""
import asyncpg
from fastapi import APIRouter, Depends, Response, status

from app.integrations.vector_store import check_qdrant_health
from app.routers.dependencies import get_pool
from app.schemas.health import HealthResponse

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse)
async def health_check(response: Response, pool: asyncpg.Pool = Depends(get_pool)):
    """
    Health check probe inspecting PostgreSQL and Qdrant cluster connectivity.
    Returns 'healthy' when all underlying data stores are reachable, or 'degraded' if any fail.
    """
    # Check DB
    try:
        await pool.fetchval("SELECT 1")
        db_status = "ok"
    except Exception as e:
        db_status = f"error: {e}"

    # Check Qdrant using the shared singleton client
    qdrant_status = await check_qdrant_health()

    overall = "healthy" if db_status == "ok" and qdrant_status == "ok" else "degraded"
    if overall != "healthy":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(status=overall, database=db_status, qdrant=qdrant_status)
