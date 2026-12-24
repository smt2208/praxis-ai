"""
app/agents/teams/general.py

General Agent — Everyday queries, knowledge, how-to guides, and web search.

Subgraph structure:
    [START] → [call_model] → (tools_condition)
                 ↑                  │ tool calls present
                 │                  ▼
                 └───────────── [tools]
                  (loop back)
                 no more tool calls → [END]
"""
from functools import lru_cache
import logging

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import START, StateGraph
from langgraph.graph.message import MessagesState
from langgraph.prebuilt import ToolNode, tools_condition
from langsmith import traceable

from app.agents.prompts.general import GENERAL_SYSTEM
from app.agents.tools.time_utils import get_current_time_str
from app.agents.tools.web_search import web_search_tool
from app.core.llm import get_chat_llm

logger = logging.getLogger(__name__)

# --- Tools & lazy LLM binding -----------------------------------------------

_general_tools = [web_search_tool]


@lru_cache(maxsize=1)
def _get_llm_with_tools():
    """Bind general tools lazily so importing this module requires no API key."""
    return get_chat_llm(temperature=0.2).bind_tools(_general_tools)


# --- Subgraph node ----------------------------------------------------------

async def _call_model_node(state: MessagesState) -> dict:
    """
    Core LLM node. Receives the full message history and returns either:
      - A final AI response (no tool calls → tools_condition routes to END), or
      - A tool-call request (tools_condition routes to ToolNode for execution).
    """
    messages = [SystemMessage(content=GENERAL_SYSTEM)] + state["messages"]
    response = await _get_llm_with_tools().ainvoke(messages)
    return {"messages": [response]}


# --- Subgraph compilation ---------------------------------------------------

def _build_general_graph():
    """Compile the General Agent as a self-contained LangGraph subgraph."""
    builder = StateGraph(MessagesState)

    builder.add_node("call_model", _call_model_node)
    builder.add_node("tools", ToolNode(_general_tools))

    builder.add_edge(START, "call_model")
    builder.add_conditional_edges("call_model", tools_condition)
    builder.add_edge("tools", "call_model")

    return builder.compile()


_general_graph = _build_general_graph()


# --- Public execution API ---------------------------------------------------

@traceable(name="General Agent", run_type="chain")
async def run_general_agent(
    query: str,
    history: list,
    user_tz: str | None = None,
    user_context: str = "",
) -> str:
    """Invoke the general agent subgraph and return the final text answer."""
    current_time = get_current_time_str(user_tz)
    prefix = [
        SystemMessage(
            content=(
                f"CURRENT SYSTEM TIME: {current_time}. "
                "IMPORTANT: Always use this date as your reference for 'today', 'latest news', or current events."
            )
        )
    ]
    if user_context:
        prefix.append(SystemMessage(content=user_context))

    messages = prefix + list(history) + [HumanMessage(content=query)]
    result = await _general_graph.ainvoke({"messages": messages})
    final_msg = result["messages"][-1]
    content = final_msg.content
    return content if isinstance(content, str) else str(content)
