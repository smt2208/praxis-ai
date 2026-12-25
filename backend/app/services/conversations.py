from fastapi import HTTPException

import app.db.conversations as conversations
from app.db.messages import history, image_keys
from app.integrations.storage import remove_images, signed_urls
from app.integrations.vector_store import delete_vectors


async def require_conversation(state, user, cid):
    row = await conversations.owned(state.pool, user["id"], cid)
    if not row:
        raise HTTPException(404, "Conversation not found.")
    return row


async def list_messages(state, user, cid):
    await require_conversation(state, user, cid)
    rows = await history(state.pool, cid)
    for row in rows:
        # Keep permanent S3 keys in storage and give the browser fresh, temporary URLs.
        keys = row["metadata"].pop("image_keys", [])
        row["images"] = signed_urls(state, user["id"], cid, keys)
    return rows


async def delete(state, user, cid):
    await require_conversation(state, user, cid)
    # Keep the database references available for retry if external cleanup fails.
    await remove_images(state, await image_keys(state.pool, cid))
    await delete_vectors(state, user["id"], cid)
    await conversations.remove(state.pool, user["id"], cid)
