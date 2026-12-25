async def create(db, user_id, title):
    return await db.fetchval(
        "INSERT INTO conversations(user_id,title) VALUES ($1,$2) RETURNING id",
        user_id,
        title,
    )


async def recent(db, user_id):
    return await db.fetch(
        """SELECT id AS conversation_id, title, created_at, updated_at
           FROM conversations WHERE user_id=$1 ORDER BY updated_at DESC""",
        user_id,
    )


async def owned(db, user_id, cid):
    return await db.fetchrow(
        "SELECT * FROM conversations WHERE id=$1 AND user_id=$2", cid, user_id
    )


async def remove(db, user_id, cid):
    await db.execute(
        "DELETE FROM conversations WHERE id=$1 AND user_id=$2", cid, user_id
    )


async def title(db, cid, text):
    await db.execute(
        "UPDATE conversations SET title=$2 WHERE id=$1 AND title='New Conversation'",
        cid,
        text[:160],
    )


# A document upload can create a conversation before its first message.
async def prune(db, user_id):
    await db.execute(
        """DELETE FROM conversations c WHERE user_id=$1 AND created_at < now()-interval '1 hour'
           AND NOT EXISTS (SELECT FROM messages WHERE conversation_id=c.id)
           AND NOT EXISTS (SELECT FROM documents WHERE conversation_id=c.id)""",
        user_id,
    )
