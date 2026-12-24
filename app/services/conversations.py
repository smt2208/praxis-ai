"""
app/services/conversations.py

Conversation lifecycle service coordinating PostgreSQL, Qdrant, and S3 cleanup.
"""
import asyncio
import logging

import asyncpg

from app.db.conversations import delete_conversation
from app.services.storage import delete_conversation_s3_images
from app.services.vector_store import delete_conversation_chunks

logger = logging.getLogger(__name__)


async def delete_conversation_with_assets(
    pool: asyncpg.Pool,
    conversation_id: str,
    user_id: str,
) -> bool:
    """
    Purge external assets (Qdrant vector chunks and S3 images) concurrently,
    then delete the PostgreSQL conversation row (cascading to messages & documents).

    External cleanup errors are caught inside their respective services so a
    transient Qdrant or S3 issue never blocks the user from deleting a conversation.
    """
    await asyncio.gather(
        delete_conversation_chunks(conversation_id),
        asyncio.to_thread(delete_conversation_s3_images, conversation_id),
        return_exceptions=True,
    )
    return await delete_conversation(pool, conversation_id, user_id)
