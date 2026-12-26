"""Search Firecrawl, Tavily or Exa with provider fallback and URL deduplication."""
import logging
import re
from typing import TypedDict

from langchain_core.messages import SystemMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from langsmith import traceable
from pydantic import BaseModel, Field

from app.agents.context import text_content
from app.core.llm import get_fast_llm
from app.integrations.search_providers import SearchResultItem, configured_providers

logger = logging.getLogger(__name__)


class SearchQueryInput(BaseModel):
    query: str = Field(description="The search query or topic to look up on the web.")


class WebSearchState(TypedDict):
    query: str
    active_provider: str
    fallback_providers: list[str]
    results: list[SearchResultItem]
    formatted_output: str


ROUTER_PROMPT = """You are an intelligent Web Search Routing Specialist for a multi-agent AI system.
Select the SINGLE best search provider for the user's query:

- "firecrawl": Prioritize for live, current, latest, breaking news, sports, weather, stock/crypto prices, real-time events, or fresh page scraping.
- "exa": Prioritize for deep research, academic, scientific, architecture, algorithms, or semantic technical exploration.
- "tavily": Prioritize for general web search, factual overviews, tutorials, product documentation, comparisons, or everyday queries.

Configured available providers: {available_providers}

Query: "{query}"

Output ONLY one word: "firecrawl", "tavily", or "exa"."""


@traceable(name="Choose web search provider", run_type="chain")
async def select_provider_node(state: WebSearchState) -> dict:
    """Analyze query intent and select the appropriate search provider based on available keys."""
    providers = configured_providers()

    # If only one provider is configured, route directly to it
    if len(providers) == 1:
        chosen = next(iter(providers))
        return {
            "active_provider": chosen,
            "fallback_providers": [],
        }

    # If no provider keys configured, record empty
    if not providers:
        return {
            "active_provider": "none",
            "fallback_providers": [],
        }

    # Fast heuristic check before calling LLM
    q_lower = state["query"].lower()
    is_time_sensitive = bool(
        re.search(
            r"\b(today|yesterday|latest|breaking|live|current|now|price|score|weather|news|update|202[5-9])\b",
            q_lower,
        )
    )
    is_deep_research = bool(
        re.search(
            r"\b(paper|benchmark|architecture|algorithm|deep dive|methodology|neural|state-of-the-art|sota)\b",
            q_lower,
        )
    )

    if is_time_sensitive and "firecrawl" in providers:
        chosen = "firecrawl"
    elif is_deep_research and "exa" in providers:
        chosen = "exa"
    else:
        # Ask LLM router to classify between available providers
        try:
            prompt = ROUTER_PROMPT.format(
                available_providers=", ".join(providers.keys()),
                query=state["query"],
            )
            response = await get_fast_llm(temperature=0.0).ainvoke([SystemMessage(content=prompt)])
            decision = text_content(response.content).strip().lower()
            chosen = decision if decision in providers else next(iter(providers))
        except Exception as exc:
            logger.warning("[WebSearch Router] LLM classification failed (%s), defaulting to available provider.", exc)
            chosen = "tavily" if "tavily" in providers else next(iter(providers))

    # Form ordered fallbacks (all available providers except chosen)
    fallbacks = [p for p in providers if p != chosen]

    logger.info("Selected web search provider %s with fallbacks %s", chosen, fallbacks)
    return {
        "active_provider": chosen,
        "fallback_providers": fallbacks,
    }


@traceable(name="Search the web", run_type="chain")
async def search_node(state: WebSearchState) -> dict:
    """Execute search against active provider with automatic fallback to alternates on failure."""
    configured = configured_providers()
    active = state.get("active_provider", "none")
    fallbacks = list(state.get("fallback_providers", []))
    providers_to_try = [active, *fallbacks] if active != "none" else []

    for provider in providers_to_try:
        if provider not in configured:
            continue
        handler, api_key = configured[provider]
        try:
            logger.info("Searching with %s", provider)
            items = await handler(state["query"], api_key)
            if items:
                return {"results": items, "active_provider": provider}
            logger.info("[WebSearch] No results from %s, trying next provider.", provider)
        except Exception as exc:
            logger.warning("Search provider %s failed (%s), trying next provider", provider, type(exc).__name__)

    return {"results": [], "active_provider": "none"}


@traceable(name="Format web results", run_type="chain")
async def format_results_node(state: WebSearchState) -> dict:
    """Deduplicate and format search results into clean, citation-ready output."""
    raw_results = state.get("results", [])
    provider = state.get("active_provider", "unknown")

    if not raw_results:
        if not configured_providers():
            msg = (
                "Web search is currently unconfigured. Please provide FIRECRAWL_API_KEY, "
                "TAVILY_API_KEY, or EXA_API_KEY in the environment."
            )
        else:
            msg = f"No relevant web search results found for query: '{state['query']}'."
        return {"formatted_output": msg}

    # Deduplicate by URL
    seen_urls: set[str] = set()
    deduped: list[SearchResultItem] = []
    for item in raw_results:
        url = item.get("url", "").rstrip("/")
        if not url or url not in seen_urls:
            if url:
                seen_urls.add(url)
            deduped.append(item)

    # Format into concise, citation-ready text
    formatted_blocks: list[str] = []
    for idx, item in enumerate(deduped[:5], 1):
        title = item.get("title") or f"Source {idx}"
        url = item.get("url") or ""
        snippet = item.get("snippet", "")
        formatted_blocks.append(
            f"{idx}. **[{title}]({url})**\n   {snippet}"
        )

    formatted_output = (
        f"### Web Search Results ({provider.capitalize()}):\n\n"
        + "\n\n".join(formatted_blocks)
    )

    return {"formatted_output": formatted_output}


def _build_web_search_graph():
    """Compile the Web Search LangGraph subgraph."""
    builder = StateGraph(WebSearchState)

    builder.add_node("select_provider", select_provider_node)
    builder.add_node("search", search_node)
    builder.add_node("format_results", format_results_node)

    builder.add_edge(START, "select_provider")
    builder.add_edge("select_provider", "search")
    builder.add_edge("search", "format_results")
    builder.add_edge("format_results", END)

    return builder.compile()


_web_search_graph = _build_web_search_graph()


async def _run_web_search_async(query: str) -> str:
    """Execute asynchronous query against the LangGraph Web Search Subgraph."""
    try:
        final_state = await _web_search_graph.ainvoke({"query": query})
        return final_state.get("formatted_output", "No search results returned.")
    except Exception as exc:
        logger.warning("Web search failed (%s)", type(exc).__name__)
        return "Web search is unavailable."


web_search_tool = StructuredTool.from_function(
    coroutine=_run_web_search_async,
    name="web_search",
    description=(
        "Intelligent multi-provider web search engine powered by Firecrawl, Tavily, and Exa. "
        "Retrieves real-time facts, breaking news, live results, technical documentation, and deep research. "
        "Returns clean, citation-ready summaries with source URLs. Input must be a search query string."
    ),
    args_schema=SearchQueryInput,
)
