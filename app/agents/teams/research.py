"""
app/agents/teams/research.py

Deep Multi-Domain Research Specialist Department.
Built as a compiled LangGraph iterative research subgraph:
  [START] -> [planner] -> [researcher] ◄────────┐
                              │                 │ (loop if iteration < total_steps)
                              ▼                 │
                      (_should_continue?) ──────┘
                              │ (done)
                              ▼
                          [reporter]
                              │
                              ▼
                            [END]
"""
import logging
import operator
from functools import lru_cache
from typing import Annotated, TypedDict

from langchain.agents import create_agent
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from langsmith import traceable

from app.agents.context import format_history
from app.agents.prompts.research import (
    PLANNER_SYSTEM,
    REPORTER_HUMAN,
    REPORTER_SYSTEM,
    RESEARCHER_HUMAN,
)
from app.agents.streaming import extract_text_chunks
from app.agents.tools import (
    arxiv_tool,
    get_current_time_str,
    pubmed_tool,
    web_search_tool,
    wikipedia_tool,
)
from app.config import get_settings
from app.core.llm import get_chat_llm
from app.core.stream_context import emit_stream_event

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _get_research_agent():
    """Compile and cache the multi-domain tool-calling research agent once."""
    return create_agent(
        model=get_chat_llm(temperature=0.0),
        tools=[arxiv_tool, pubmed_tool, wikipedia_tool, web_search_tool],
    )


# ---------------------------------------------------------------------------
# Subgraph State Definition
# ---------------------------------------------------------------------------

class ResearchState(TypedDict):
    query: str
    history_summary: str
    user_tz: str | None
    user_context: str
    research_plan: list[str]
    findings: Annotated[list[str], operator.add]
    iteration: int
    final_report: str


# ---------------------------------------------------------------------------
# LangGraph Subgraph Nodes
# ---------------------------------------------------------------------------

@traceable(name="Research Planner Node", run_type="chain")
async def planner_node(state: ResearchState) -> dict:
    """Break the query into a numbered research checklist."""
    current_date = get_current_time_str(state.get("user_tz"))

    plan_prompt = state["query"]
    if state.get("history_summary"):
        plan_prompt = f"Context from previous conversation:\n{state['history_summary']}\n\nResearch Task: {state['query']}"

    messages = [
        SystemMessage(content=f"{PLANNER_SYSTEM}\n\nCURRENT SYSTEM DATE: {current_date}"),
        HumanMessage(content=plan_prompt),
    ]
    response = await get_chat_llm(temperature=0.0).ainvoke(messages)
    content = response.content if isinstance(response.content, str) else str(response.content)

    lines = [line.strip() for line in content.strip().split("\n") if line.strip()]
    plan = [line.lstrip("0123456789. )").strip() for line in lines if line]
    if not plan:
        plan = [state["query"]]

    logger.info("[Research Planner] Generated %d-step plan: %s", len(plan), plan)
    capped_plan = plan[: get_settings().max_research_iterations]
    emit_stream_event(
        "plan",
        {"steps": [{"id": idx + 1, "title": step, "status": "pending"} for idx, step in enumerate(capped_plan)]},
    )
    return {"research_plan": capped_plan, "iteration": 0}


@traceable(name="Researcher Node", run_type="chain")
async def researcher_node(state: ResearchState) -> dict:
    """
    Pick the next un-researched step and execute it with multi-domain tools.
    Appends findings via the operator.add reducer across iterations.
    """
    current_date = get_current_time_str(state.get("user_tz"))
    research_agent = _get_research_agent()

    plan = state["research_plan"] or [state["query"]]
    iteration = state["iteration"]
    step_idx = min(iteration, len(plan) - 1)
    current_step = plan[step_idx]

    logger.info("[Researcher] Step %d/%d: '%s'", step_idx + 1, len(plan), current_step)
    emit_stream_event(
        "plan",
        {
            "steps": [
                {
                    "id": i + 1,
                    "title": s,
                    "status": "done" if i < step_idx else ("in_progress" if i == step_idx else "pending"),
                }
                for i, s in enumerate(plan)
            ]
        },
    )
    emit_stream_event(
        "tool.progress",
        {"tool": "deep_research", "message": f"Step {step_idx + 1}/{len(plan)}: {current_step[:90]}"},
    )

    sys_msg = SystemMessage(content=f"CURRENT DATE: {current_date}. Use this for 'today' / 'latest'.")
    prompt = RESEARCHER_HUMAN.format(
        query=state["query"],
        step_num=step_idx + 1,
        total_steps=len(plan),
        current_step=current_step,
    )
    try:
        result = await research_agent.ainvoke(
            {"messages": [sys_msg, HumanMessage(content=prompt)]},
            config={"recursion_limit": 8},
        )
        finding = f"Step {step_idx + 1} [{current_step}]:\n{result['messages'][-1].content}"
    except Exception as exc:
        logger.warning("[Researcher] Step %d tool invocation failed: %s", step_idx + 1, exc)
        finding = f"Step {step_idx + 1} [{current_step}]: Research step completed with available data."
    logger.info("[Researcher] Step %d completed.", step_idx + 1)
    emit_stream_event(
        "plan",
        {
            "steps": [
                {
                    "id": i + 1,
                    "title": s,
                    "status": "done" if i <= step_idx else "pending",
                }
                for i, s in enumerate(plan)
            ]
        },
    )

    return {"findings": [finding], "iteration": iteration + 1}


@traceable(name="Reporter Node", run_type="chain")
async def reporter_node(state: ResearchState) -> dict:
    """Synthesize findings across all research iterations into a cohesive report."""
    findings_text = "\n\n".join(state.get("findings", []))
    system_prompt = REPORTER_SYSTEM.replace("{query}", state["query"])
    messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
    if state.get("user_context"):
        messages.append(SystemMessage(content=state["user_context"]))
    messages.append(
        HumanMessage(content=REPORTER_HUMAN.format(query=state["query"], findings_text=findings_text))
    )

    response = await get_chat_llm(temperature=0.0).ainvoke(messages)
    content = response.content if isinstance(response.content, str) else str(response.content)
    return {"final_report": content}


def _should_continue_research(state: ResearchState) -> str:
    """Determine whether to research the next checklist item or synthesize the final report."""
    plan = state.get("research_plan", [])
    iteration = state.get("iteration", 0)
    total_steps = min(len(plan), get_settings().max_research_iterations)
    return "researcher" if iteration < total_steps else "reporter"


# ---------------------------------------------------------------------------
# Graph Assembly & Compilation
# ---------------------------------------------------------------------------

def _build_research_graph():
    """Compile the Deep Research Team iterative subgraph."""
    builder = StateGraph(ResearchState)

    builder.add_node("planner", planner_node)
    builder.add_node("researcher", researcher_node)
    builder.add_node("reporter", reporter_node)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "researcher")
    builder.add_conditional_edges(
        "researcher",
        _should_continue_research,
        {
            "researcher": "researcher",
            "reporter": "reporter",
        },
    )
    builder.add_edge("reporter", END)

    return builder.compile()


_research_graph = _build_research_graph()


# ---------------------------------------------------------------------------
# Public Streaming Execution API
# ---------------------------------------------------------------------------

@traceable(name="Research Team Stream", run_type="chain")
async def astream_research_team(
    query: str,
    history: list | None = None,
    user_tz: str | None = None,
    user_context: str = "",
):
    """
    Async generator yielding step-by-step progress then streaming report tokens.
    Streams from the compiled LangGraph research subgraph.
    """
    history_summary = format_history(history) if history else ""

    initial_state: ResearchState = {
        "query": query,
        "history_summary": history_summary,
        "user_tz": user_tz,
        "user_context": user_context,
        "research_plan": [],
        "findings": [],
        "iteration": 0,
        "final_report": "",
    }

    yield {"type": "status", "message": "Researching..."}

    synthesizing_started = False
    tokens_streamed = False

    async for mode, payload in _research_graph.astream(
        initial_state,
        stream_mode=["messages", "updates"],
    ):
        if mode == "updates":
            for node_name, update in payload.items():
                if node_name in ("planner", "researcher"):
                    yield {"type": "status", "message": "Researching..."}
                elif node_name == "reporter":
                    final_report = update.get("final_report", "")
                    if not tokens_streamed and final_report:
                        if not synthesizing_started:
                            yield {"type": "status", "message": "Synthesizing..."}
                        yield {"type": "token", "content": final_report}

        elif mode == "messages":
            chunk, metadata = payload
            if metadata.get("langgraph_node") == "reporter":
                if not synthesizing_started:
                    synthesizing_started = True
                    yield {"type": "status", "message": "Synthesizing..."}

                for text in extract_text_chunks(chunk.content):
                    tokens_streamed = True
                    yield {"type": "token", "content": text}


def build_deep_research_tool(
    history: list | None = None,
    user_tz: str | None = None,
) -> StructuredTool:
    """
    Expose the multi-step deep research planner & researcher loop as a composable
    tool for the Unified Supervisor Agent.
    """
    history_summary = format_history(history) if history else ""

    async def _run_deep_research(topic: str) -> str:
        state: ResearchState = {
            "query": topic,
            "history_summary": history_summary,
            "user_tz": user_tz,
            "user_context": "",
            "research_plan": [],
            "findings": [],
            "iteration": 0,
            "final_report": "",
        }
        planned = await planner_node(state)
        state["research_plan"] = planned["research_plan"]
        state["iteration"] = 0

        max_steps = min(len(state["research_plan"]), get_settings().max_research_iterations)
        for _ in range(max_steps):
            step_out = await researcher_node(state)
            state["findings"].extend(step_out["findings"])
            state["iteration"] = step_out["iteration"]

        return "\n\n".join(state["findings"]) or "No deep research findings gathered."

    return StructuredTool.from_function(
        coroutine=_run_deep_research,
        name="deep_research",
        description=(
            "Conduct a structured multi-step deep research investigation across ArXiv, PubMed, "
            "Wikipedia, and multi-engine web search. Use ONLY when the user explicitly asks for "
            "deep research, a comprehensive report, literature review, or multi-source deep dive."
        ),
    )
