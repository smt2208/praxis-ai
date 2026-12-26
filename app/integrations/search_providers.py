"""Firecrawl, Tavily and Exa clients with direct HTTP fallbacks."""
import logging
from collections.abc import Awaitable, Callable
from typing import TypedDict

from app.config import get_settings
from app.core.http_client import get_http_client

logger = logging.getLogger(__name__)


class SearchResultItem(TypedDict):
    title: str
    url: str
    snippet: str


def _document_results(documents: list, default_title: str) -> list[SearchResultItem]:
    """Firecrawl and Exa can return LangChain documents instead of dictionaries."""
    items: list[SearchResultItem] = []
    for doc in documents[:5]:
        metadata = getattr(doc, "metadata", {})
        title = metadata.get("title") or getattr(doc, "title", default_title)
        url = metadata.get("url") or getattr(doc, "url", "")
        content = getattr(doc, "page_content", "") or str(doc)
        items.append({"title": str(title).strip(), "url": str(url).strip(), "snippet": str(content)[:800].strip()})
    return items


def _tavily_results(results: list) -> list[SearchResultItem]:
    return [
        {
            "title": result.get("title", "Tavily Source"),
            "url": result.get("url", ""),
            "snippet": result.get("content", "")[:800].strip(),
        }
        for result in results[:5] if isinstance(result, dict)
    ]


async def _search_firecrawl(query: str, api_key: str) -> list[SearchResultItem]:
    """Execute search via Firecrawl (LangChain partner tool with direct HTTP fallback)."""
    try:
        from langchain_firecrawl import FirecrawlSearch

        tool = FirecrawlSearch(api_key=api_key)
        raw = await tool.ainvoke({"query": query})
        items: list[SearchResultItem] = []
        if isinstance(raw, list):
            items = _document_results(raw, "Firecrawl Source")
        elif isinstance(raw, dict) and "data" in raw:
            for d in raw.get("data", [])[:5]:
                items.append({
                    "title": d.get("title") or d.get("metadata", {}).get("title", "Firecrawl Source"),
                    "url": d.get("url", ""),
                    "snippet": (d.get("markdown") or d.get("description") or "")[:800].strip(),
                })
        if items:
            return items
    except Exception as exc:
        logger.debug("firecrawl SDK unavailable (%s), trying HTTP", type(exc).__name__)

    # HTTP Fallback (v1 /search)
    client = get_http_client()
    resp = await client.post(
        "https://api.firecrawl.dev/v1/search",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"query": query, "limit": 5, "scrapeOptions": {"formats": ["markdown"]}},
        timeout=12.0,
    )
    resp.raise_for_status()
    data = resp.json()
    results_data = data.get("data", []) if isinstance(data, dict) else []
    items = []
    for d in results_data:
        url = d.get("url", "")
        title = d.get("title") or d.get("metadata", {}).get("title", "Source")
        snippet = d.get("markdown") or d.get("description") or ""
        items.append({
            "title": str(title).strip(),
            "url": str(url).strip(),
            "snippet": str(snippet)[:800].strip(),
        })
    return items


async def _search_tavily(query: str, api_key: str) -> list[SearchResultItem]:
    """Execute search via Tavily (LangChain partner tool with direct HTTP fallback)."""
    try:
        from langchain_tavily import TavilySearch

        tool = TavilySearch(max_results=5, tavily_api_key=api_key)
        raw = await tool.ainvoke({"query": query})
        results = raw.get("results", []) if isinstance(raw, dict) else raw
        items = _tavily_results(results) if isinstance(results, list) else []
        if items:
            return items
    except Exception as exc:
        logger.debug("tavily SDK unavailable (%s), trying HTTP", type(exc).__name__)

    # HTTP Fallback
    client = get_http_client()
    resp = await client.post(
        "https://api.tavily.com/search",
        headers={"Content-Type": "application/json"},
        json={"api_key": api_key, "query": query, "max_results": 5, "include_answer": True},
        timeout=10.0,
    )
    resp.raise_for_status()
    data = resp.json()
    return _tavily_results(data.get("results", []))


async def _search_exa(query: str, api_key: str) -> list[SearchResultItem]:
    """Execute search via Exa (LangChain partner tool with direct HTTP fallback)."""
    try:
        from langchain_exa import ExaSearchResults

        tool = ExaSearchResults(exa_api_key=api_key)
        raw = await tool.ainvoke({"query": query, "num_results": 5})
        items: list[SearchResultItem] = []
        if isinstance(raw, list):
            items = _document_results(raw, "Exa Source")
        elif isinstance(raw, dict) and "results" in raw:
            for r in raw.get("results", [])[:5]:
                items.append({
                    "title": r.get("title", "Exa Source"),
                    "url": r.get("url", ""),
                    "snippet": (r.get("text") or r.get("snippet") or "")[:800].strip(),
                })
        if items:
            return items
    except Exception as exc:
        logger.debug("exa SDK unavailable (%s), trying HTTP", type(exc).__name__)

    # HTTP Fallback
    client = get_http_client()
    resp = await client.post(
        "https://api.exa.ai/search",
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        json={"query": query, "numResults": 5, "contents": {"text": {"maxCharacters": 1500}}},
        timeout=10.0,
    )
    resp.raise_for_status()
    data = resp.json()
    items = []
    for r in data.get("results", [])[:5]:
        items.append({
            "title": r.get("title", "Exa Source"),
            "url": r.get("url", ""),
            "snippet": (r.get("text") or "")[:800].strip(),
        })
    return items


ProviderHandler = Callable[[str, str], Awaitable[list[SearchResultItem]]]

_PROVIDER_REGISTRY: dict[str, tuple[str, ProviderHandler]] = {
    "firecrawl": ("firecrawl_api_key", _search_firecrawl),
    "tavily": ("tavily_api_key", _search_tavily),
    "exa": ("exa_api_key", _search_exa),
}


def configured_providers() -> dict[str, tuple[ProviderHandler, str]]:
    """Keep provider order stable and credentials outside the workflow state."""
    settings = get_settings()
    configured = {}
    for name, (setting_attr, handler) in _PROVIDER_REGISTRY.items():
        api_key = getattr(settings, setting_attr, "")
        if api_key:
            configured[name] = (handler, api_key)
    return configured
