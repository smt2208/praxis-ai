from qdrant_client import models

from app.integrations.vector_store import scope
from app.rag.indexing import embed


async def retrieve(state, user_id, cid, ids, question, overview=False):
    if not ids:
        return []
    collection = state.settings.documents_collection
    filters = scope(user_id, cid, ids)
    # For a summary, collect chunks in reading order so the agent can cover the whole file.
    if overview:
        rows = []
        offset = None
        while True:
            points, offset = await state.vectors.scroll(
                collection,
                scroll_filter=filters,
                limit=128,
                offset=offset,
                with_vectors=False,
            )
            rows.extend(p.payload for p in points)
            if offset is None:
                break
        rows.sort(key=lambda p: (p["filename"], p["page"], p["offset"]))
        return rows
    dense, sparse = (await embed(state, [question[:6000]], query=True))[0]
    limit = state.settings.rag_top_k
    # Reciprocal rank fusion combines semantic and keyword rankings without comparing raw scores.
    result = await state.vectors.query_points(
        collection,
        prefetch=[
            models.Prefetch(query=vector, using=name, filter=filters, limit=limit * 2)
            for name, vector in (("dense", dense), ("bm25", sparse))
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        query_filter=filters,
        limit=limit,
        with_payload=True,
    )
    return [p.payload for p in result.points]
