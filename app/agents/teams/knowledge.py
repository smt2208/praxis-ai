"""
app/agents/teams/knowledge.py

Enterprise Document RAG & CRAG Specialist Department.
Built as a compiled LangGraph CRAG subgraph:
  [START] -> [rewrite] -> [retrieve] -> [evaluate] -> (sufficient?)
                                            │
                   ┌────────────────────────┴────────────────────────┐
                   │ is_sufficient=True                              │ is_sufficient=False
                   ▼                                                 ▼
             [synthesize]                                     [web_fallback]
                   │                                                 │
                   ▼                                                 ▼
                 [END] ◄─────────────────────────────────────── [synthesize]
"""
import asyncio
import logging
import re
from typing import TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from langsmith import traceable
from pydantic import BaseModel

from app.agents.context import format_history
from app.agents.prompts.knowledge import (
    EVALUATOR_SYSTEM,
    QUERY_REWRITER_SYSTEM,
    SYNTHESIZER_HUMAN,
    SYNTHESIZER_SYSTEM,
)
from app.agents.streaming import extract_text_chunks
from app.agents.tools import build_hybrid_retriever, web_search_tool
from app.agents.tools.retriever import is_global_query
from app.core.llm import get_chat_llm, get_fast_llm, get_structured_llm
from app.core.stream_context import emit_stream_event

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# CRAG Evaluation Schema
# ---------------------------------------------------------------------------

class EvaluationResult(BaseModel):
    sufficient: bool
    reason: str


# ---------------------------------------------------------------------------
# Subgraph State Definition
# ---------------------------------------------------------------------------

class KnowledgeTeamState(TypedDict):
    query: str
    user_id: str
    conversation_id: str
    history_summary: str
    user_context: str
    rewritten_query: str
    expanded_queries: list[str]
    rag_results: str
    is_sufficient: bool
    web_results: str
    final_answer: str


# ---------------------------------------------------------------------------
# CRAG Helper Utilities
# ---------------------------------------------------------------------------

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
        rewritten = response.content.strip() if isinstance(response.content, str) else str(response.content).strip()
        return rewritten or query
    except Exception:
        return query


@traceable(name="Evaluate Doc Context", run_type="chain")
async def evaluate_doc_context(query: str, doc_context: str) -> bool:
    """
    Decide whether the retrieved document chunks contain enough information
    to fully answer the query. Returns True if sufficient, False if web search fallback needed.
    """
    if not doc_context or len(doc_context.strip()) < 50:
        return False

    prompt = f"User Query: {query}\n\nRetrieved Document Chunks:\n{doc_context[:4000]}"
    try:
        evaluator_llm = get_structured_llm(EvaluationResult, temperature=0.0)
        result = await evaluator_llm.ainvoke([
            SystemMessage(content=EVALUATOR_SYSTEM),
            HumanMessage(content=prompt),
        ])
        if isinstance(result, EvaluationResult):
            return result.sufficient
        if isinstance(result, dict):
            return bool(result.get("sufficient", True))
        return bool(getattr(result, "sufficient", True))
    except Exception:
        return True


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
        text = response.content.strip() if isinstance(response.content, str) else str(response.content).strip()
        found = re.findall(r'"([^"]+)"', text)
        queries = [q.strip() for q in found if q.strip()]
        if len(queries) >= 2:
            return [query, *queries[:2]]
    except Exception as exc:
        logger.debug("[KnowledgeTeam] Query expansion failed (using original): %s", exc)
    return [query]


def rrf_merge(result_sets: list[str], k: int = 60) -> str:
    """
    Merge multiple retrieval result strings using Reciprocal Rank Fusion (RRF).

    Each retriever result string separates ranked chunks with '\\n\\n---\\n\\n'.
    Chunks appearing at higher ranks across multiple expanded queries receive
    higher fused scores: score(chunk) = sum(1 / (k + rank)).
    """
    scores: dict[str, float] = {}
    first_seen_order: dict[str, int] = {}
    order_counter = 0

    for result in result_sets:
        if not result:
            continue
        chunks = [c.strip() for c in result.split("\n\n---\n\n") if c.strip()]
        for rank, chunk in enumerate(chunks, start=1):
            scores[chunk] = scores.get(chunk, 0.0) + (1.0 / (k + rank))
            if chunk not in first_seen_order:
                first_seen_order[chunk] = order_counter
                order_counter += 1

    ranked = sorted(scores.keys(), key=lambda c: (-scores[c], first_seen_order[c]))
    return "\n\n---\n\n".join(ranked)


# ---------------------------------------------------------------------------
# LangGraph Subgraph Nodes
# ---------------------------------------------------------------------------

@traceable(name="Knowledge Rewrite Node", run_type="chain")
async def rewrite_node(state: KnowledgeTeamState) -> dict:
    """Decontextualize query against chat history."""
    standalone = await rewrite_query(state["query"], state.get("history_summary", ""))
    if standalone != state["query"]:
        emit_stream_event("tool.progress", {"tool": "knowledge_search", "message": f"Refined query: '{standalone[:80]}'"})
    return {"rewritten_query": standalone}


@traceable(name="Knowledge Retrieve Node", run_type="chain")
async def retrieve_node(state: KnowledgeTeamState) -> dict:
    """
    Fetch relevant Qdrant chunks concurrently.
    For global-intent queries (e.g. 'summarize'), skips query expansion so only a
    single full-document scroll executes instead of 3 redundant scrolls.
    """
    standalone_query = state.get("rewritten_query") or state["query"]

    if is_global_query(state["query"]) or is_global_query(standalone_query):
        expanded_queries = [standalone_query]
        logger.info("[KnowledgeTeam] Global-intent query detected; skipping query expansion.")
        emit_stream_event("tool.progress", {"tool": "knowledge_search", "message": "Scanning full document context..."})
    else:
        expanded_queries = await _expand_queries(standalone_query)
        logger.info("[KnowledgeTeam] Expanded to %d queries: %s", len(expanded_queries), expanded_queries)
        emit_stream_event(
            "tool.progress",
            {"tool": "knowledge_search", "message": f"Searching hybrid index ({len(expanded_queries)} query variants)..."},
        )

    rag_tool = build_hybrid_retriever(
        user_id=state["user_id"],
        conversation_id=state["conversation_id"],
    )

    async def _fetch_rag_for_query(q: str) -> str:
        try:
            return await rag_tool.ainvoke(q)
        except Exception as exc:
            logger.warning("[KnowledgeTeam] RAG fetch failed for query '%s': %s", q, exc)
            return ""

    raw_results = await asyncio.gather(
        *[_fetch_rag_for_query(q) for q in expanded_queries],
        return_exceptions=True,
    )
    result_texts = [r for r in raw_results if isinstance(r, str) and r]
    rag_results = rrf_merge(result_texts) if result_texts else ""
    return {"expanded_queries": expanded_queries, "rag_results": rag_results}


@traceable(name="Knowledge Evaluate Node", run_type="chain")
async def evaluate_node(state: KnowledgeTeamState) -> dict:
    """Grade relevance and sufficiency of retrieved document chunks."""
    standalone_query = state.get("rewritten_query") or state["query"]
    rag_results = state.get("rag_results", "")
    is_sufficient = await evaluate_doc_context(standalone_query, rag_results)
    emit_stream_event(
        "tool.progress",
        {
            "tool": "knowledge_search",
            "message": (
                "Verified document context sufficiency"
                if is_sufficient
                else "Document context incomplete — supplementing with web search..."
            ),
        },
    )
    return {"is_sufficient": is_sufficient}


@traceable(name="Knowledge Web Fallback Node", run_type="chain")
async def web_fallback_node(state: KnowledgeTeamState) -> dict:
    """Execute live web search fallback when document context is insufficient."""
    standalone_query = state.get("rewritten_query") or state["query"]
    try:
        web_results = await web_search_tool.ainvoke(standalone_query)
    except Exception as exc:
        logger.warning("[KnowledgeTeam] Web fallback failed: %s", exc)
        web_results = ""
    return {"web_results": web_results}


@traceable(name="Knowledge Synthesize Node", run_type="chain")
async def synthesize_node(state: KnowledgeTeamState) -> dict:
    """Generate grounded answer from document context and optional web context."""
    human_content = SYNTHESIZER_HUMAN.format(
        query=state["query"],
        rag_results=state.get("rag_results", ""),
        web_results=state.get("web_results") or "None required (internal document context was complete).",
    )
    messages: list[BaseMessage] = [SystemMessage(content=SYNTHESIZER_SYSTEM)]
    if state.get("user_context"):
        messages.append(SystemMessage(content=state["user_context"]))
    messages.append(HumanMessage(content=human_content))

    response = await get_chat_llm(temperature=0.0).ainvoke(messages)
    content = response.content if isinstance(response.content, str) else str(response.content)
    return {"final_answer": content}


def _route_evaluation(state: KnowledgeTeamState) -> str:
    """Route to web fallback if document context is insufficient, otherwise synthesize."""
    return "web_fallback" if not state.get("is_sufficient", True) else "synthesize"


# ---------------------------------------------------------------------------
# Graph Assembly & Compilation
# ---------------------------------------------------------------------------

def _build_knowledge_graph():
    """Compile the Knowledge Team CRAG subgraph."""
    builder = StateGraph(KnowledgeTeamState)

    builder.add_node("rewrite", rewrite_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("evaluate", evaluate_node)
    builder.add_node("web_fallback", web_fallback_node)
    builder.add_node("synthesize", synthesize_node)

    builder.add_edge(START, "rewrite")
    builder.add_edge("rewrite", "retrieve")
    builder.add_edge("retrieve", "evaluate")
    builder.add_conditional_edges(
        "evaluate",
        _route_evaluation,
        {
            "synthesize": "synthesize",
            "web_fallback": "web_fallback",
        },
    )
    builder.add_edge("web_fallback", "synthesize")
    builder.add_edge("synthesize", END)

    return builder.compile()


_knowledge_graph = _build_knowledge_graph()


# ---------------------------------------------------------------------------
# Public Streaming Execution API
# ---------------------------------------------------------------------------

@traceable(name="Knowledge Team Stream", run_type="chain")
async def astream_knowledge_team(
    query: str,
    user_id: str,
    conversation_id: str,
    history: list | None = None,
    user_context: str = "",
):
    """
    Enterprise RAG streaming with Corrective RAG (CRAG) verification.
    Streams from the compiled LangGraph CRAG subgraph.
    """
    history_summary = format_history(history) if history else ""

    initial_state: KnowledgeTeamState = {
        "query": query,
        "user_id": user_id,
        "conversation_id": conversation_id,
        "history_summary": history_summary,
        "user_context": user_context,
        "rewritten_query": "",
        "expanded_queries": [],
        "rag_results": "",
        "is_sufficient": True,
        "web_results": "",
        "final_answer": "",
    }

    yield {"type": "status", "message": "Analyzing query..."}

    synthesizing_started = False
    tokens_streamed = False

    async for mode, payload in _knowledge_graph.astream(
        initial_state,
        stream_mode=["messages", "updates"],
    ):
        if mode == "updates":
            for node_name, update in payload.items():
                if node_name == "rewrite":
                    yield {"type": "status", "message": "Searching documents..."}
                elif node_name == "retrieve":
                    yield {"type": "status", "message": "Thinking..."}
                elif node_name == "evaluate":
                    if not update.get("is_sufficient", True):
                        yield {"type": "status", "message": "Searching web for supplementary context..."}
                elif node_name == "synthesize":
                    final_answer = update.get("final_answer", "")
                    if not tokens_streamed and final_answer:
                        if not synthesizing_started:
                            yield {"type": "status", "message": "Generating answer..."}
                        yield {"type": "token", "content": final_answer}

        elif mode == "messages":
            chunk, metadata = payload
            if metadata.get("langgraph_node") == "synthesize":
                if not synthesizing_started:
                    synthesizing_started = True
                    yield {"type": "status", "message": "Generating answer..."}

                for text in extract_text_chunks(chunk.content):
                    tokens_streamed = True
                    yield {"type": "token", "content": text}


def build_knowledge_search_tool(
    user_id: str,
    conversation_id: str,
    history: list | None = None,
) -> StructuredTool:
    """
    Expose the full CRAG pipeline (rewrite -> hybrid Qdrant + RRF -> evaluate -> optional web fallback)
    as a composable LangChain tool for the Unified Supervisor Agent.
    """
    history_summary = format_history(history) if history else ""

    async def _run_crag_search(query: str) -> str:
        state: KnowledgeTeamState = {
            "query": query,
            "user_id": user_id,
            "conversation_id": conversation_id,
            "history_summary": history_summary,
            "user_context": "",
            "rewritten_query": "",
            "expanded_queries": [],
            "rag_results": "",
            "is_sufficient": True,
            "web_results": "",
            "final_answer": "",
        }
        rewritten = await rewrite_node(state)
        state["rewritten_query"] = rewritten["rewritten_query"]

        retrieved = await retrieve_node(state)
        state["expanded_queries"] = retrieved["expanded_queries"]
        state["rag_results"] = retrieved["rag_results"]

        evaluated = await evaluate_node(state)
        state["is_sufficient"] = evaluated["is_sufficient"]

        web_section = ""
        if not state["is_sufficient"]:
            web_out = await web_fallback_node(state)
            web_section = web_out.get("web_results", "")

        rag_text = state["rag_results"] or "No relevant excerpts found in uploaded documents."
        if web_section:
            return f"--- UPLOADED DOCUMENTS ---\n{rag_text}\n\n--- SUPPLEMENTARY WEB CONTEXT ---\n{web_section}"
        return rag_text

    return StructuredTool.from_function(
        coroutine=_run_crag_search,
        name="knowledge_search",
        description=(
            "Search the user's private uploaded documents in this conversation using Corrective RAG "
            "(query rewriting, multi-query hybrid vector + BM25 search, and relevance grading). "
            "Use this whenever the question references uploaded PDFs, DOCX, PPTX, TXT, or Markdown files."
        ),
    )
