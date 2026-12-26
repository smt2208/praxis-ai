"""Search one conversation by relevance or read its documents in page order."""
from collections.abc import Callable

from app.config import get_settings
from app.integrations.vector_store import (
    build_conversation_filter,
    get_vector_store,
    scroll_document_chunks,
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


def requires_full_document(query: str) -> bool:
    """Return True if the query requires the full document rather than targeted chunks."""
    q = query.lower()
    return any(kw in q for kw in _GLOBAL_INTENT_KEYWORDS)


def build_document_retriever(user_id: str, conversation_id: str) -> Callable[[str], str]:
    """
    Build a Qdrant hybrid retriever filtered to a specific conversation's documents,
    reusing the shared vector store and Qdrant client singletons.
    """
    settings = get_settings()
    user_filter = build_conversation_filter(conversation_id=conversation_id, user_id=user_id)

    retriever = get_vector_store().as_retriever(
        search_kwargs={"k": settings.rag_top_k, "filter": user_filter}
    )

    def _search_documents(query: str) -> str:
        if requires_full_document(query):
            raw_chunks = scroll_document_chunks(user_filter)
            raw_chunks.sort(key=lambda p: (
                p.payload.get("metadata", {}).get("page", p.payload.get("page", 0))
            ))

            parts = []
            total_chars = 0
            max_chars = settings.max_context_chars

            for point in raw_chunks:
                payload = point.payload
                meta = payload.get("metadata", payload)
                source = meta.get("source") or "Document"
                page = meta.get("page", "?")
                text = payload.get("page_content", "")
                if text.strip():
                    chunk_str = f"[Source: {source} | Page {page}]\n{text}"
                    if total_chars + len(chunk_str) > max_chars:
                        parts.append("\n[Note: Context ceiling reached. The above includes the core document sections.]")
                        break
                    parts.append(chunk_str)
                    total_chars += len(chunk_str)

            return "\n\n---\n\n".join(parts)

        docs = retriever.invoke(query)
        return "\n\n---\n\n".join(
            f"[Source: {d.metadata.get('source') or 'Document'} | Page {d.metadata.get('page', '?')}]\n{d.page_content}"
            for d in docs
        )

    return _search_documents
