from fastapi import APIRouter, Request

from app.api.dependencies import User
from app.db.users import set_memory
from app.schemas.memory import Preference
from app.services.memory import clear

router = APIRouter(prefix="/memory")


@router.patch("/toggle")
async def toggle(request: Request, user: User, body: Preference):
    await set_memory(request.app.state.pool, user["id"], body.enabled)
    return {"memory_enabled": body.enabled}


@router.delete("")
async def remove(request: Request, user: User):
    await clear(request.app.state, user)
    return {"message": "Memory cleared."}
