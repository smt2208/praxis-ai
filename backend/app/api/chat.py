from fastapi import APIRouter, BackgroundTasks, Request

from app.api.dependencies import User
from app.core.rate_limit import limiter
from app.schemas.chat import Answer, ChatRequest
from app.services.chat import chat

router = APIRouter()


# A single request covers all specialist rounds and returns one JSON answer.
@router.post("/chat", response_model=Answer, response_model_exclude_none=True)
@limiter.limit("7/minute")
async def send(
    request: Request, body: ChatRequest, user: User, background: BackgroundTasks
):
    zone = request.headers.get("X-User-Timezone", "UTC")
    return await chat(request.app.state, user, body, zone, background)
