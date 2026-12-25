# Reserve the filename before parsing. A row with zero chunks stays hidden from retrieval.
async def reserve(db, cid, filename):
    return await db.fetchval(
        """INSERT INTO documents (conversation_id,filename) VALUES ($1,$2)
           ON CONFLICT DO NOTHING RETURNING id""",
        cid,
        filename,
    )


async def ready(db, cid):
    return await db.fetch(
        "SELECT id,filename FROM documents WHERE conversation_id=$1 AND chunks>0 ORDER BY created_at",
        cid,
    )


async def finish(db, doc_id, chunks):
    return await db.fetchval(
        "UPDATE documents SET chunks=$2 WHERE id=$1 RETURNING id", doc_id, chunks
    )


async def discard(db, doc_id):
    await db.execute("DELETE FROM documents WHERE id=$1", doc_id)
