import logging

from fastapi import APIRouter, Request, Response

router = APIRouter()


@router.get("/health")
async def health(request: Request, response: Response):
    checks = {"postgres": False, "qdrant": False}
    try:
        await request.app.state.pool.fetchval("SELECT 1", timeout=2)
        checks["postgres"] = True
    except Exception:
        logging.exception("PostgreSQL health check failed")
    try:
        result = await request.app.state.qdrant.get("/readyz", timeout=2)
        checks["qdrant"] = result.is_success
    except Exception:
        logging.exception("Qdrant health check failed")
    if not all(checks.values()):
        response.status_code = 503
    return checks
