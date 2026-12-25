import asyncio
import logging
from weakref import WeakValueDictionary

from fastapi import HTTPException

import app.integrations.memory as memory
from app.db.users import can_remember, set_memory

locks = WeakValueDictionary()


# Serialize saves and clears for one user within this worker.
def lock(user_id):
    return locks.setdefault(user_id, asyncio.Lock())


async def recall(state, user, prompt):
    if not user["memory_enabled"] or not state.llm:
        return []
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(memory.search, state, user["id"], prompt), timeout=5
        )
    except Exception:
        logging.warning("Memory search unavailable")
        return []


async def save(state, user, prompt, answer):
    async with lock(user["id"]):
        try:
            # A clear or preference change can invalidate a write while it waits in the background.
            if await can_remember(state.pool, user["id"], user["memory_version"]):
                await asyncio.to_thread(
                    memory.remember, state, user["id"], prompt, answer
                )
        except Exception:
            logging.warning("Memory write unavailable")


async def clear(state, user):
    async with lock(user["id"]):
        await set_memory(state.pool, user["id"], None)
        if not state.llm:
            raise HTTPException(503, "Memory provider is not configured.")
        try:
            await asyncio.to_thread(memory.clear, state, user["id"])
        except Exception:
            raise HTTPException(502, "Could not clear memory.") from None
