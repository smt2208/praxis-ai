"""Gather and grade scoped document evidence for the orchestrator."""
import asyncio
import logging
import re

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langsmith import traceable
from pydantic import BaseModel

from app.agents.context import format_history, text_content
from app.agents.prompts.document_qa import EVALUATOR_SYSTEM, QUERY_REWRITER_SYSTEM
from app.agents.tools.document_search import build_document_retriever, requires_full_document
from app.core.llm import get_chat_llm, get_fast_llm, get_structured_llm

logger = logging.getLogger(__name__)


class EvaluationResult(BaseModel):
    sufficient: bool
    reason: str


@traceable(name="Rewrite Query", run_type="chain")
async def rewrite_query(query: str, history_summary: str = "") -> str:
    """
    Rewrite a conversational user query into an explicit, standalone vector
    search query that is self-contained without needing chat history.
    Returns the original query unchanged if rewriting fails or is unnecessary.
    """
    if not history_summary:
        return query

    prompt = f"Chat History:\n{history_summary}\n\nLatest User Query: {query}"
    try:
        response = await get_chat_llm(temperature=0.0).ainvoke([
            SystemMessage(content=QUERY_REWRITER_SYSTEM),
            HumanMessage(content=prompt),
        ])
        rewritten = text_content(response.content).strip()
        return rewritten or query
    except Exception:
        return query


@traceable(name="Evaluate Doc Context", run_type="chain")
async def evaluate_doc_context(query: str, doc_context: str) -> bool | None:
    """Return an evidence assessment, or None when the grading model is unavailable."""
    if not doc_context or len(doc_context.strip()) < 50:
        return False

    prompt = f"User Query: {query}\n\nRetrieved Document Chunks:\n{doc_context[:4000]}"
    try:
        evaluator_llm = get_structured_llm(EvaluationResult, temperature=0.0)
        result = await evaluator_llm.ainvoke([
            SystemMessage(content=EVALUATOR_SYSTEM),
            HumanMessage(content=prompt),
        ])
        return EvaluationResult.model_validate(result).sufficient
    except Exception as exc:
        logger.warning("Document grading unavailable (%s)", type(exc).__name__)
        return None


async def _expand_queries(query: str) -> list[str]:
    """
    Generate 2 complementary search query variants for improved retrieval recall.
    Falls back to the original query if expansion fails.
    """
    prompt = (
        f"Generate exactly 2 alternative search queries for the following question. "
        f'Return them as a Python list of strings (e.g. ["query1", "query2"]). '
        f"Make them semantically distinct: one specific/technical, one conceptual/broad.\n\n"
        f"Original question: {query}"
    )
    try:
        response = await get_fast_llm(temperature=0.0).ainvoke([HumanMessage(content=prompt)])
        text = text_content(response.content).strip()
        found = re.findall(r'"([^"]+)"', text)
        queries = [q.strip() for q in found if q.strip()]
        if len(queries) >= 2:
            return [query, *queries[:2]]
    except Exception as exc:
        logger.debug("[Document QA] Query expansion failed (using original): %s", exc)
    return [query]


def rrf_merge(result_sets: list[str], k: int = 60) -> str:
    """
    Merge multiple retrieval result strings using Reciprocal Rank Fusion (RRF).

    Each retriever result string separates ranked chunks with '\\n\\n---\\n\\n'.
    Chunks appearing at higher ranks across multiple expanded queries receive
    higher fused scores: score(chunk) = sum(1 / (k + rank)).
    """
    scores: dict[str, float] = {}

    for result in result_sets:
        if not result:
            continue
        chunks = [c.strip() for c in result.split("\n\n---\n\n") if c.strip()]
        for rank, chunk in enumerate(chunks, start=1):
            scores[chunk] = scores.get(chunk, 0.0) + (1.0 / (k + rank))

    # Python's stable sort preserves first-seen order for ties.
    ranked = sorted(scores, key=scores.__getitem__, reverse=True)
    return "\n\n---\n\n".join(ranked)


@traceable(name="Gather document evidence", run_type="chain")
async def retrieve_document_evidence(
    query: str, user_id: str, conversation_id: str, history: list[BaseMessage],
) -> str:
    """Resolve follow-ups and merge targeted hits, leaving external lookups and synthesis to the caller."""
    standalone = await rewrite_query(query, format_history(history))
    if requires_full_document(query):
        # Rewriting a summary request can drop the words that trigger a full scan.
        queries = [query]
    elif requires_full_document(standalone):
        queries = [standalone]
    else:
        queries = await _expand_queries(standalone)

    retrieve = await asyncio.to_thread(build_document_retriever, user_id, conversation_id)

    async def fetch(term: str) -> str:
        try:
            return await asyncio.to_thread(retrieve, term)
        except Exception as exc:
            logger.warning("Document retrieval failed (%s)", type(exc).__name__)
            return ""

    results = await asyncio.gather(*(fetch(term) for term in queries))
    evidence = rrf_merge(results)
    if not evidence:
        return "No document excerpts were retrieved."
    sufficient = await evaluate_doc_context(standalone, evidence)
    if sufficient is None:
        return evidence
    assessment = "sufficient" if sufficient else "incomplete"
    return f"Document evidence is {assessment}.\n\n{evidence}"
