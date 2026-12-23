"""
app/agents/tools/retriever.py

Qdrant hybrid retriever — per-conversation document search.

Two-mode retrieval strategy:
  - GLOBAL queries (summarize, overview, key points):
      Scroll ALL chunks belonging to this conversation.
  - SPECIFIC queries (targeted questions):
      Hybrid vector search (dense + sparse) top-10.
"""
import asyncio

from langchain_core.tools import StructuredTool

from app.config import get_settings
from app.core.stream_context import emit_stream_event
from app.services.vector_store import (
    build_conversation_filter,
    get_qdrant_client,
    get_vector_store,
)

# Query intents that need the ENTIRE document, not just top-k similar chunks.
_GLOBAL_INTENT_KEYWORDS = frozenset({
    "summarize", "summary", "summarise", "summarisation", "summarization",
    "overview", "brief", "explain the document", "explain the file", "explain this",
    "what is this document", "what is this file", "what does this document",
    "key points", "key takeaways", "takeaways", "highlights", "main points",
    "what is in the pdf", "what is in the file", "entire document", "whole document",
    "all sections", "table of contents", "introduction", "conclusion",
    "structure of", "outline of",
})


def is_global_query(query: str) -> bool:
    """Return True if the query requires the full document rather than targeted chunks."""
    q = query.lower()
    return any(kw in q for kw in _GLOBAL_INTENT_KEYWORDS)


_is_global_query = is_global_query


def build_hybrid_retriever(user_id: str, conversation_id: str) -> StructuredTool:
    """
    Build a Qdrant hybrid retriever filtered to a specific conversation's documents,
    reusing the shared vector store and Qdrant client singletons.
    """
    settings = get_settings()
    user_filter = build_conversation_filter(conversation_id=conversation_id, user_id=user_id)

    try:
        vector_store = get_vector_store()
        retriever = vector_store.as_retriever(
            search_kwargs={"k": settings.rag_top_k, "filter": user_filter}
        )
        qdrant_client = get_qdrant_client()
    except Exception as exc:
        error_text = str(exc)

        async def _unavailable_async(_: str) -> str:
            return f"Knowledge base retrieval is unavailable: Could not connect to Qdrant collection: {error_text}"

        return StructuredTool.from_function(
            coroutine=_unavailable_async,
            name="knowledge_base_search",
            description="Search your private documents. Input should be a search query string.",
        )

    def _fetch_all_chunks() -> list:
        """Scroll ALL chunks for this conversation from Qdrant."""
        all_chunks = []
        offset = None
        while True:
            results, offset = qdrant_client.scroll(
                collection_name=settings.qdrant_collection_name,
                scroll_filter=user_filter,
                limit=100,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            all_chunks.extend(results)
            if offset is None:
                break
        return all_chunks

    def _run_retriever(query: str) -> tuple[str, list[dict[str, object]], int]:
        if _is_global_query(query):
            raw_chunks = _fetch_all_chunks()
            if not raw_chunks:
                return "No documents found in your knowledge base for this conversation.", [], 0

            raw_chunks.sort(key=lambda p: (
                p.payload.get("metadata", {}).get("page", p.payload.get("page", 0))
            ))

            parts = []
            sources: list[dict[str, object]] = []
            seen_sources: set[tuple[str, str]] = set()
            total_chars = 0
            max_chars = settings.max_context_chars

            for point in raw_chunks:
                payload = point.payload
                meta = payload.get("metadata", payload)
                source = str(meta.get("source") or "Document")
                page = meta.get("page", "?")
                text = payload.get("page_content", "")
                if text.strip():
                    chunk_str = f"[Source: {source} | Page {page}]\n{text}"
                    if total_chars + len(chunk_str) > max_chars:
                        parts.append("\n[Note: Context ceiling reached. The above includes the core document sections.]")
                        break
                    parts.append(chunk_str)
                    total_chars += len(chunk_str)
                    src_key = (source, str(page))
                    if src_key not in seen_sources:
                        seen_sources.add(src_key)
                        sources.append({"title": source, "page": page})

            return "\n\n---\n\n".join(parts), sources, len(parts)
        else:
            docs = retriever.invoke(query)
            if not docs:
                return "No relevant documents found in your knowledge base.", [], 0

            sources = []
            seen_sources = set()
            for d in docs:
                source = str(d.metadata.get("source") or "Document")
                page = d.metadata.get("page", "?")
                src_key = (source, str(page))
                if src_key not in seen_sources:
                    seen_sources.add(src_key)
                    sources.append({"title": source, "page": page})

            text_out = "\n\n---\n\n".join(
                f"[Source: {d.metadata.get('source') or 'Document'} | Page {d.metadata.get('page', '?')}]\n{d.page_content}"
                for d in docs
            )
            return text_out, sources, len(docs)

    async def _run_retriever_async(query: str) -> str:
        """Async wrapper: offloads the synchronous Qdrant retriever to a thread pool."""
        text_out, sources, count = await asyncio.to_thread(_run_retriever, query)
        if sources:
            unique_files = {str(s["title"]) for s in sources}
            emit_stream_event(
                "tool.progress",
                {
                    "tool": "knowledge_search",
                    "message": f"Retrieved {count} excerpts from {len(unique_files)} document(s)",
                    "sources": sources[:8],
                },
            )
        return text_out

    return StructuredTool.from_function(
        coroutine=_run_retriever_async,
        name="knowledge_base_search",
        description=(
            "Search the user's private uploaded documents. "
            "Use this for any question about documents the user has uploaded. "
            "Input should be a search query string."
        ),
    )
