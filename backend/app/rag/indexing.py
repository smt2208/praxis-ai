import asyncio
from functools import lru_cache
from uuid import uuid4

from fastembed import SparseTextEmbedding
from qdrant_client import models

from app.ai.models import client
from app.rag.chunking import chunks


# Load the local BM25 model on first use and reuse it for both indexing and search.
@lru_cache(maxsize=1)
def bm25():
    return SparseTextEmbedding(model_name="Qdrant/bm25")


def sparse_vectors(texts, query):
    vectors = bm25().query_embed(texts) if query else bm25().embed(texts)
    return [
        models.SparseVector(indices=v.indices.tolist(), values=v.values.tolist())
        for v in vectors
    ]


async def embed(state, texts, query=False):
    # Compute semantic vectors remotely while BM25 processes the same texts locally.
    dense, sparse = await asyncio.gather(
        client(state).embeddings.create(
            input=texts, model=state.settings.embedding_model, dimensions=1536
        ),
        asyncio.to_thread(sparse_vectors, texts, query),
    )
    return [
        (item.embedding, vector)
        for item, vector in zip(dense.data, sparse, strict=True)
    ]


async def index(state, pages, metadata):
    records = list(chunks(pages))
    for start in range(0, len(records), 64):
        batch = records[start : start + 64]
        vectors = await embed(state, [item["text"] for item in batch])
        # Each point carries both vectors and the original excerpt used for citations.
        points = [
            models.PointStruct(
                id=str(uuid4()),
                vector={"dense": dense, "bm25": sparse},
                payload={**metadata, **item},
            )
            for item, (dense, sparse) in zip(batch, vectors, strict=True)
        ]
        await state.vectors.upsert(
            state.settings.documents_collection, points, wait=True
        )
    return len(records)
