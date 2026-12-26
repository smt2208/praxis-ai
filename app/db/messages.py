"""
app/db/messages.py

Chat message read/write queries.
Supports optional JSONB metadata for storing image context across turns.
"""
import json

import asyncpg


async def get_history(pool: asyncpg.Pool, conversation_id: str, limit: int = 20) -> list[dict]:
    """
    Return the last `limit` messages for a conversation in chronological order (oldest first).

    Uses a Common Table Expression (CTE) to fetch the N most recent records using
    the descending timestamp index, then flips them into ascending order so that
    the agent receives the conversation in chronological order.
    Includes the optional metadata JSONB column for image context persistence.
    """
    rows = await pool.fetch(
        """
        WITH recent_messages AS (
            SELECT role, content, metadata, created_at
            FROM messages
            WHERE conversation_id = $1
            ORDER BY created_at DESC
            LIMIT $2
        )
        SELECT role, content, metadata
        FROM recent_messages
        ORDER BY created_at ASC
        """,
        conversation_id,
        limit,
    )
    result = []
    for r in rows:
        row_dict = {"role": r["role"], "content": r["content"]}
        # Parse metadata JSONB — returns a dict if present, else empty dict
        raw_meta = r["metadata"]
        if raw_meta:
            row_dict["metadata"] = json.loads(raw_meta) if isinstance(raw_meta, str) else dict(raw_meta)
        else:
            row_dict["metadata"] = {}
        result.append(row_dict)
    return result


async def save_chat_turn(
    pool: asyncpg.Pool,
    conversation_id: str,
    query: str,
    answer: str,
    user_metadata: dict,
    assistant_metadata: dict,
) -> str:
    """Commit the complete turn together and return the user message ID for image uploads."""
    async with pool.acquire() as conn, conn.transaction():
        # CURRENT_TIMESTAMP is fixed within a transaction. Keep the two rows in dialogue order.
        user_message_id = await conn.fetchval(
            """
            INSERT INTO messages (conversation_id, role, content, metadata)
            VALUES ($1, 'user', $2, $3::jsonb) RETURNING id
            """,
            conversation_id, query, json.dumps(user_metadata),
        )
        await conn.execute(
            """
            INSERT INTO messages (conversation_id, role, content, metadata, created_at)
            VALUES ($1, 'assistant', $2, $3::jsonb, CURRENT_TIMESTAMP + INTERVAL '1 microsecond')
            """,
            conversation_id, answer, json.dumps(assistant_metadata),
        )
        await conn.execute(
            "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = $1",
            conversation_id,
        )
    return str(user_message_id)


async def attach_message_image_urls(
    pool: asyncpg.Pool,
    message_id: str,
    image_urls: list[str],
) -> None:
    """Attach persisted S3 image URLs to a specific message row's JSONB metadata."""
    if not image_urls:
        return
    await pool.execute(
        """
        UPDATE messages
        SET metadata = jsonb_set(COALESCE(metadata, '{}'::jsonb), '{image_urls}', $1::jsonb)
        WHERE id = $2
        """,
        json.dumps(image_urls),
        message_id,
    )
