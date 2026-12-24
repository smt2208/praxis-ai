"""
app/agents/orchestrator.py

LangGraph Multi-Agent Orchestrator.
Uses a declarative StateGraph to coordinate the CEO router and specialized agent teams
using a simple async request/response execution model.
"""
import asyncio
import logging
from typing import TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langsmith import traceable

from app.agents.context import (
    build_doc_context,
    build_image_context,
    build_user_profile_context,
    format_history,
)
from app.agents.prompts.orchestrator import FOLLOW_UP_SYSTEM
from app.agents.router import RouteDecision, resolve_route
from app.agents.teams.general import run_general_agent
from app.agents.teams.knowledge import run_knowledge_team
from app.agents.teams.research import run_research_team
from app.agents.teams.vision import run_vision_agent
from app.agents.tools.retriever import build_hybrid_retriever
from app.agents.types import AgentRoute
from app.core.llm import get_chat_llm
from app.services.memory import retrieve_memories

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# History conversion helpers
# ---------------------------------------------------------------------------

def _history_to_messages(history: list[dict]) -> list[BaseMessage]:
    """Convert raw DB message dicts into typed LangChain BaseMessage objects."""
    result: list[BaseMessage] = []
    for msg in history:
        role = msg.get("role")
        content = msg.get("content", "")
        if role == "user":
            result.append(HumanMessage(content=content))
        elif role == "system":
            result.append(SystemMessage(content=content))
        else:
            result.append(AIMessage(content=content))
    return result


def _extract_image_summaries_from_history(history: list[dict]) -> str:
    """
    Scan conversation history metadata for image summaries from prior turns.
    Returns a contextual string describing previously uploaded images, or empty string.
    """
    summaries = []
    for msg in history:
        meta = msg.get("metadata", {})
        if meta.get("image_summaries"):
            for summary in meta["image_summaries"]:
                summaries.append(summary)
        elif meta.get("image_count") and msg.get("role") == "user":
            summaries.append(f"User uploaded {meta['image_count']} image(s) in a previous turn.")

    if not summaries:
        return ""

    return "PREVIOUS IMAGE CONTEXT:\n" + "\n".join(f"- {s}" for s in summaries[-5:])


# ---------------------------------------------------------------------------
# LangGraph Orchestrator State Definition
# ---------------------------------------------------------------------------

class OrchestratorState(TypedDict):
    """Typed state dictionary passed across nodes in the LangGraph multi-agent graph."""

    messages: list[BaseMessage]
    user_context: str
    query: str
    user_id: str
    conversation_id: str
    has_documents: bool
    images: list[str]
    user_tz: str | None
    route: str
    final_answer: str


# ---------------------------------------------------------------------------
# LangGraph Nodes
# ---------------------------------------------------------------------------

async def ceo_router_node(state: OrchestratorState) -> dict:
    """Analyze intent, document presence, images, and history to determine routing."""
    has_documents = state.get("has_documents", False)
    images = state.get("images") or []
    has_images = bool(images)

    doc_context = build_doc_context(has_documents)
    image_context = build_image_context(has_images, len(images), has_documents=has_documents)
    history_text = format_history(state["messages"], last_n=20)

    decision: RouteDecision = await resolve_route(
        query=state["query"],
        history_text=history_text,
        doc_context=doc_context,
        has_documents=has_documents,
        has_images=has_images,
        image_context=image_context,
    )

    return {"route": decision.primary_route.value}


def select_route(state: OrchestratorState) -> str:
    """Conditional routing edge function for LangGraph."""
    return state.get("route") or AgentRoute.GENERAL.value


async def general_agent_node(state: OrchestratorState) -> dict:
    """General Web Agent Node: ReAct web search for current events and broad topics."""
    answer = await run_general_agent(
        state["query"],
        state["messages"],
        user_tz=state.get("user_tz"),
        user_context=state.get("user_context", ""),
    )
    return {"final_answer": answer}


async def vision_agent_node(state: OrchestratorState) -> dict:
    """Multimodal Vision Agent Node: Analyzes uploaded images, optionally with document context."""
    doc_context = ""
    if state.get("has_documents"):
        try:
            retriever_tool = build_hybrid_retriever(state["user_id"], state["conversation_id"])
            search_query = state.get("query", "").strip() or "summarize key points"
            doc_context = await retriever_tool.ainvoke(search_query)
            if not doc_context or "No relevant documents found" in doc_context:
                doc_context = await retriever_tool.ainvoke("summarize document")
        except Exception as exc:
            logger.warning("[Vision] Failed to fetch doc context: %s", exc)

    answer = await run_vision_agent(
        state["query"],
        state.get("images") or [],
        state["messages"],
        doc_context=doc_context,
        user_context=state.get("user_context", ""),
    )
    return {"final_answer": answer}


async def follow_up_node(state: OrchestratorState) -> dict:
    """Direct Conversational Follow-Up Node: Direct answers without tool overhead."""
    recent_msgs = state["messages"][-10:] if len(state["messages"]) > 10 else state["messages"]
    user_context = state.get("user_context", "")

    prefix: list[BaseMessage] = [SystemMessage(content=FOLLOW_UP_SYSTEM)]
    if user_context:
        prefix.append(SystemMessage(content=user_context))

    followup_messages = prefix + recent_msgs + [HumanMessage(content=state["query"])]

    followup_llm = get_chat_llm(temperature=0.7)
    response = await followup_llm.ainvoke(followup_messages)
    content = response.content if isinstance(response.content, str) else str(response.content)
    return {"final_answer": content}


async def knowledge_team_node(state: OrchestratorState) -> dict:
    """Knowledge Team Node: Enterprise Document RAG with CRAG verification."""
    answer = await run_knowledge_team(
        state["query"],
        user_id=state["user_id"],
        conversation_id=state["conversation_id"],
        history=state["messages"],
        user_context=state.get("user_context", ""),
    )
    return {"final_answer": answer}


async def research_team_node(state: OrchestratorState) -> dict:
    """Deep Research Team Node: Multi-step research across ArXiv, PubMed, Wikipedia, Web."""
    report = await run_research_team(
        state["query"],
        history=state["messages"],
        user_tz=state.get("user_tz"),
        user_context=state.get("user_context", ""),
    )
    return {"final_answer": report}


_ROUTE_NODE_MAP: dict[str, str] = {route.value: route.value for route in AgentRoute}


def _build_orchestrator_graph():
    """Compile the top-level LangGraph state graph."""
    builder = StateGraph(OrchestratorState)

    builder.add_node("ceo_router", ceo_router_node)
    builder.add_node(AgentRoute.KNOWLEDGE.value, knowledge_team_node)
    builder.add_node(AgentRoute.RESEARCH.value, research_team_node)
    builder.add_node(AgentRoute.GENERAL.value, general_agent_node)
    builder.add_node(AgentRoute.VISION.value, vision_agent_node)
    builder.add_node(AgentRoute.FOLLOW_UP.value, follow_up_node)

    builder.add_edge(START, "ceo_router")
    builder.add_conditional_edges("ceo_router", select_route, _ROUTE_NODE_MAP)

    for node_name in _ROUTE_NODE_MAP.values():
        builder.add_edge(node_name, END)

    return builder.compile()


orchestrator_graph = _build_orchestrator_graph()


# ---------------------------------------------------------------------------
# Public execution entry point (called by chat service)
# ---------------------------------------------------------------------------

@traceable(name="Orchestrator Run", run_type="chain")
async def run_orchestrator(
    query: str,
    history: list[dict],
    user_id: str,
    conversation_id: str,
    has_documents: bool,
    images: list[str] | None = None,
    user_tz: str | None = None,
    memory_enabled: bool = True,
    user_profile: dict | None = None,
) -> tuple[str, str]:
    """
    Execute the multi-agent LangGraph orchestrator and return (final_answer, route).
    """
    messages = _history_to_messages(history)
    img_list = images or []

    image_history = _extract_image_summaries_from_history(history)
    memory_context = (await asyncio.to_thread(retrieve_memories, user_id, query)) if memory_enabled else ""
    profile_context = build_user_profile_context(user_profile)

    user_context = "\n\n".join(filter(None, [profile_context, memory_context, image_history]))

    initial_state: OrchestratorState = {
        "messages": messages,
        "user_context": user_context,
        "query": query,
        "user_id": user_id,
        "conversation_id": conversation_id,
        "has_documents": has_documents,
        "images": img_list,
        "user_tz": user_tz,
        "route": "",
        "final_answer": "",
    }

    result = await orchestrator_graph.ainvoke(initial_state)
    final_answer = result.get("final_answer", "")
    executed_route = result.get("route") or AgentRoute.GENERAL.value
    return final_answer, executed_route
