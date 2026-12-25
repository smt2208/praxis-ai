import asyncio
import logging

from fastapi import HTTPException
from openai import OpenAIError

from app.ai.context import build_context
from app.ai.models import client, complete
from app.ai.orchestrator import orchestrate
from app.ai.state import Turn
from app.db.conversations import title
from app.db.documents import ready
from app.db.messages import history, previous_answer, save_turn
from app.integrations.storage import remove_images, upload_images
from app.schemas.chat import Answer
from app.services.conversations import require_conversation
from app.services.memory import recall, save


async def generate_title(state, cid, prompt):
    try:
        text = await complete(
            state,
            [
                {
                    "role": "system",
                    "content": "Give this conversation a plain 3-5 word title. Output only the title.",
                },
                {"role": "user", "content": prompt[:1500]},
            ],
            fast=True,
        )
        await title(state.pool, cid, text)
    except Exception:
        logging.warning("Could not generate title")
        await title(state.pool, cid, prompt[:60])


async def chat(state, user, body, zone, background):
    cid = body.conversation_id
    conversation = await require_conversation(state, user, cid)
    # After a lost response, a retry can reuse the saved turn without another model call.
    cached = await previous_answer(state.pool, cid, body.request_id)
    if cached:
        return Answer(**cached)
    client(state)
    records = await history(state.pool, cid, state.settings.history_limit)
    prompt = body.message or "Describe the attached images."
    context = build_context(user, records, zone)
    docs = {r["id"]: r["filename"] for r in await ready(state.pool, cid)}
    # Collect recent S3 keys so vision follow-ups can request fresh links.
    previous = [
        key
        for item in reversed(records)
        for key in item["metadata"].get("image_keys", [])
    ]
    summaries = [
        s for item in records for s in item["metadata"].get("image_summaries", [])
    ]
    if summaries:
        context[1]["content"] += f" Prior image summaries: {summaries[-5:]}"
    keys = []
    saved = False
    try:
        # All specialist rounds and the final answer share this deadline.
        async with asyncio.timeout(state.settings.chat_timeout):
            memories = await recall(state, user, prompt)
            if memories:
                context[1]["content"] += f" User memories: {memories}"
            keys = await upload_images(state, user["id"], cid, body.images)
            turn = Turn(
                user["id"],
                cid,
                prompt,
                context,
                docs,
                body.images,
                previous[: state.settings.max_images],
            )
            result, summaries = await orchestrate(state, turn)
            metadata = {"image_keys": keys, "image_summaries": summaries}
            saved = await save_turn(state.pool, body, result, metadata)
            if not saved:
                # A concurrent retry already committed this turn. Return its exact response.
                existing = await previous_answer(state.pool, cid, body.request_id)
                return Answer(**existing)
    except TimeoutError:
        raise HTTPException(504, "The request timed out. Please retry.") from None
    except OpenAIError:
        raise HTTPException(502, "The model is unavailable. Please retry.") from None
    finally:
        # Remove uploads from failed requests and from retries that lost the race to save.
        if keys and not saved:
            await remove_images(state, keys)
    if conversation["title"] == "New Conversation":
        background.add_task(generate_title, state, cid, prompt)
    # Keep document and image conversations out of long-term memory.
    if user["memory_enabled"] and not (docs or body.images or previous):
        background.add_task(save, state, user, prompt, result.answer)
    return result
