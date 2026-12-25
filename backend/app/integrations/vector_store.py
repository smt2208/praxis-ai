from qdrant_client import AsyncQdrantClient, models


async def open_vectors(settings, stack):
    client = AsyncQdrantClient(
        url=settings.qdrant_url, api_key=settings.qdrant_api_key or None, timeout=20
    )
    stack.push_async_callback(client.close)
    collection = settings.documents_collection
    # Each chunk has a semantic vector and BM25 keyword weights. Keep both names in sync with indexing.
    if not await client.collection_exists(collection):
        await client.create_collection(
            collection,
            vectors_config={
                "dense": models.VectorParams(size=1536, distance=models.Distance.COSINE)
            },
            sparse_vectors_config={
                "bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)
            },
        )
    return client


# Every read and delete requires both owner and conversation. Document IDs narrow that scope.
def scope(user_id, cid, ids=None):
    conditions = [
        models.FieldCondition(key=key, match=models.MatchValue(value=str(value)))
        for key, value in (("user_id", user_id), ("conversation_id", cid))
    ]
    # Only None selects all documents. An empty list must match nothing.
    if ids is not None:
        conditions.append(
            models.FieldCondition(
                key="doc_id", match=models.MatchAny(any=[str(i) for i in ids])
            )
        )
    return models.Filter(must=conditions)


async def delete_vectors(state, user_id, cid, ids=None):
    await state.vectors.delete(
        state.settings.documents_collection,
        points_selector=models.FilterSelector(filter=scope(user_id, cid, ids)),
        wait=True,
    )
