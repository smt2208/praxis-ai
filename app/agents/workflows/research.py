"""Plan a research task, collect findings with search tools and write one report."""
import logging
import operator
from functools import lru_cache
from typing import Annotated, TypedDict

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langsmith import traceable

from app.agents.context import format_current_time, text_content
from app.agents.prompts.research import (
    PLANNER_SYSTEM,
    REPORTER_HUMAN,
    REPORTER_SYSTEM,
    RESEARCHER_HUMAN,
)
from app.agents.tools import SEARCH_TOOLS
from app.config import get_settings
from app.core.llm import get_chat_llm

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _get_research_agent():
    """Compile and cache the multi-domain tool-calling research agent once."""
    return create_agent(
        model=get_chat_llm(temperature=0.0),
        tools=list(SEARCH_TOOLS),
    )


class ResearchState(TypedDict):
    query: str
    user_tz: str | None
    research_plan: list[str]
    findings: Annotated[list[str], operator.add]
    iteration: int
    final_report: str


@traceable(name="Plan research", run_type="chain")
async def planner_node(state: ResearchState) -> dict:
    """Break the query into a numbered research checklist."""
    current_date = format_current_time(state.get("user_tz"))

    messages = [
        SystemMessage(content=f"{PLANNER_SYSTEM}\n\nCURRENT SYSTEM DATE: {current_date}"),
        HumanMessage(content=state["query"]),
    ]
    response = await get_chat_llm(temperature=0.0).ainvoke(messages)
    steps = [line.strip().lstrip("0123456789. )").strip() for line in text_content(response.content).splitlines()]
    plan = [step for step in steps if step][:get_settings().max_research_iterations]
    if not plan:
        plan = [state["query"]]

    logger.info("[Research Planner] Generated %d steps", len(plan))
    return {"research_plan": plan, "iteration": 0}


@traceable(name="Research one step", run_type="chain")
async def researcher_node(state: ResearchState) -> dict:
    """
    Pick the next un-researched step and execute it with multi-domain tools.
    Appends findings via the operator.add reducer across iterations.
    """
    current_date = format_current_time(state.get("user_tz"))
    research_agent = _get_research_agent()

    plan = state["research_plan"]
    step_idx = state["iteration"]
    current_step = plan[step_idx]

    logger.info("[Researcher] Step %d/%d", step_idx + 1, len(plan))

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
            config={"recursion_limit": 4},
        )
        finding = f"Step {step_idx + 1} [{current_step}]:\n{text_content(result['messages'][-1].content)}"
    except Exception as exc:
        logger.warning("[Researcher] Step %d tool invocation failed: %s", step_idx + 1, exc)
        finding = f"Step {step_idx + 1} [{current_step}]: Search failed. No findings available for this step."

    return {"findings": [finding], "iteration": step_idx + 1}


@traceable(name="Write research report", run_type="chain")
async def reporter_node(state: ResearchState) -> dict:
    """Synthesize findings across all research iterations into a cohesive report."""
    findings_text = "\n\n".join(state.get("findings", []))
    messages = [
        SystemMessage(content=REPORTER_SYSTEM),
        HumanMessage(content=REPORTER_HUMAN.format(query=state["query"], findings_text=findings_text)),
    ]
    response = await get_chat_llm(temperature=0.0).ainvoke(messages)
    return {"final_report": text_content(response.content)}


def _should_continue_research(state: ResearchState) -> str:
    """Determine whether to research the next checklist item or synthesize the final report."""
    return "researcher" if state["iteration"] < len(state["research_plan"]) else "reporter"


def _build_research_graph():
    """Compile the bounded research loop and final report step."""
    builder = StateGraph(ResearchState)

    builder.add_node("planner", planner_node)
    builder.add_node("researcher", researcher_node)
    builder.add_node("reporter", reporter_node)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "researcher")
    builder.add_conditional_edges("researcher", _should_continue_research, ["researcher", "reporter"])
    builder.add_edge("reporter", END)

    return builder.compile()


_research_graph = _build_research_graph()


@traceable(name="Deep research", run_type="chain")
async def run_deep_research(query: str, user_tz: str | None = None) -> str:
    """Research a focused public topic. The orchestrator handles private context."""
    initial_state: ResearchState = {
        "query": query,
        "user_tz": user_tz,
        "research_plan": [],
        "findings": [],
        "iteration": 0,
        "final_report": "",
    }

    result = await _research_graph.ainvoke(initial_state)
    return result["final_report"]
