"""
app/agents/tools/encyclopedia.py

Wikipedia encyclopedic search tool (pure asynchronous implementation).
"""
from urllib.parse import quote

from langchain_core.tools import StructuredTool

from app.core.http_client import get_http_client
from app.core.stream_context import emit_stream_event


async def _search_wikipedia_async(query: str) -> str:
    """Native asynchronous Wikipedia search using the shared pooled httpx client."""
    try:
        client = get_http_client()
        url = "https://en.wikipedia.org/w/api.php"
        params: dict[str, str | int] = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": 3,
        }
        resp = await client.get(url, params=params, timeout=10.0)
        resp.raise_for_status()
        data = resp.json()
        search_results = data.get("query", {}).get("search", [])

        if not search_results:
            return "No Wikipedia articles found."

        snippets = []
        sources = []
        for item in search_results:
            title = str(item.get("title") or "")
            snippet = item.get("snippet", "").replace('<span class="searchmatch">', "").replace("</span>", "")
            snippets.append(f"Title: {title}\nSnippet: {snippet}")
            if title:
                sources.append({
                    "title": title,
                    "url": f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
                    "domain": "en.wikipedia.org",
                })
        emit_stream_event(
            "tool.progress",
            {"tool": "wikipedia_search", "message": f"Found {len(sources)} Wikipedia articles", "sources": sources},
        )
        return "\n\n---\n\n".join(snippets)
    except Exception as e:
        return f"Wikipedia search unavailable: {e}"


wikipedia_tool = StructuredTool.from_function(
    coroutine=_search_wikipedia_async,
    name="wikipedia_search",
    description=(
        "Search Wikipedia. Best for broad background, historical facts, definitions, "
        "biographies, and concepts. Input should be a search query string."
    ),
)
