import json


# Fetch the newest messages first, then restore reading order for the model and UI.
async def history(db, cid, limit=100):
    rows = await db.fetch(
        """SELECT role, content, metadata FROM messages
           WHERE conversation_id=$1 ORDER BY id DESC LIMIT $2""",
        cid,
        limit,
    )
    return [dict(row, metadata=json.loads(row["metadata"])) for row in reversed(rows)]


async def previous_answer(db, cid, request_id):
    row = await db.fetchrow(
        """SELECT content, metadata FROM messages
           WHERE conversation_id=$1 AND request_id=$2 AND role='assistant'""",
        cid,
        request_id,
    )
    if row:
        return {"answer": row["content"], **json.loads(row["metadata"])}


async def save_turn(pool, body, result, user_metadata):
    async with pool.acquire() as db, db.transaction():
        await db.execute(
            "UPDATE conversations SET updated_at=now() WHERE id=$1",
            body.conversation_id,
        )
        # The unique key permits one message per role for each request ID.
        status = await db.execute(
            """INSERT INTO messages(conversation_id,request_id,role,content,metadata)
               VALUES ($1,$2,'user',$3,$4),($1,$2,'assistant',$5,$6)
               ON CONFLICT DO NOTHING""",
            body.conversation_id,
            body.request_id,
            body.message,
            json.dumps(user_metadata),
            result.answer,
            result.model_dump_json(exclude={"answer"}),
        )
        return status == "INSERT 0 2"


async def image_keys(db, cid):
    rows = await db.fetch(
        """SELECT jsonb_array_elements_text(metadata->'image_keys') AS key
           FROM messages WHERE conversation_id=$1 AND role='user' ORDER BY id DESC""",
        cid,
    )
    return [row["key"] for row in rows]
