"""
app/db/documents.py

Document tracking queries for PostgreSQL (conversation_documents table).
Vector store cleanup lives in app/integrations/vector_store.py.
"""
import asyncpg


async def check_document_exists(pool: asyncpg.Pool, conversation_id: str, filename: str) -> bool:
    """
    Return True if a document with the same filename (case-insensitive) has already
    been ingested into this specific conversation.
    """
    row = await pool.fetchrow(
        """
        SELECT id FROM conversation_documents
        WHERE conversation_id = $1
          AND LOWER(filename) = LOWER($2)
        LIMIT 1
        """,
        conversation_id, filename,
    )
    return row is not None


async def add_conversation_document(pool: asyncpg.Pool, conversation_id: str, filename: str) -> None:
    """Record an ingested document for a conversation."""
    await pool.execute(
        "INSERT INTO conversation_documents (conversation_id, filename) VALUES ($1, $2)",
        conversation_id, filename,
    )


async def get_conversation_documents(pool: asyncpg.Pool, conversation_id: str) -> list[str]:
    """Fetch distinct filenames of ingested documents for a conversation."""
    rows = await pool.fetch(
        "SELECT DISTINCT filename FROM conversation_documents WHERE conversation_id = $1 ORDER BY filename ASC",
        conversation_id,
    )
    return [r["filename"] for r in rows]
