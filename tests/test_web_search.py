"""Web search provider selection, fallback and formatting."""
from unittest.mock import AsyncMock, patch

from app.agents.tools.web_search import WebSearchState, format_results_node, search_node, select_provider_node
from app.integrations.search_providers import _document_results, _tavily_results


class TestWebSearchFallback:
    async def test_search_node_falls_back_when_primary_provider_fails(self) -> None:
        failing = AsyncMock(side_effect=RuntimeError("rate limited"))
        succeeding = AsyncMock(
            return_value=[{"title": "Result", "url": "https://example.com", "snippet": "ok"}]
        )
        configured = {"firecrawl": (failing, "fc-key"), "tavily": (succeeding, "tv-key")}
        with patch("app.agents.tools.web_search.configured_providers", return_value=configured):
            out = await search_node({
                "query": "latest python release",
                "active_provider": "firecrawl",
                "fallback_providers": ["tavily"],
                "results": [],
                "formatted_output": "",
            })

        assert out["active_provider"] == "tavily"
        assert len(out["results"]) == 1


def _state() -> WebSearchState:
    return {"query": "latest forecast", "active_provider": "none", "fallback_providers": [], "results": [], "formatted_output": ""}


async def test_no_configured_provider():
    state = _state()
    with patch("app.agents.tools.web_search.configured_providers", return_value={}):
        assert (await select_provider_node(state))["active_provider"] == "none"
        assert "unconfigured" in (await format_results_node(state))["formatted_output"]


async def test_empty_provider_falls_back_and_deduplicates_sources():
    state = _state()
    empty = AsyncMock(return_value=[])
    results = [
        {"title": "First", "url": "https://example.com/", "snippet": "news"},
        {"title": "Duplicate", "url": "https://example.com", "snippet": "news"},
    ]
    fallback = AsyncMock(return_value=results)
    providers = {"tavily": (fallback, "key1"), "firecrawl": (empty, "key2")}
    with patch("app.agents.tools.web_search.configured_providers", return_value=providers):
        selection = await select_provider_node(state)
        assert selection == {"active_provider": "firecrawl", "fallback_providers": ["tavily"]}
        state["active_provider"] = selection["active_provider"]
        state["fallback_providers"] = selection["fallback_providers"]
        result = await search_node(state)
        state["active_provider"] = result["active_provider"]
        state["results"] = result["results"]
        output = (await format_results_node(state))["formatted_output"]
    assert state["active_provider"] == "tavily"
    assert "First" in output and "Duplicate" not in output
    empty.assert_awaited_once_with(state["query"], "key2")
    fallback.assert_awaited_once_with(state["query"], "key1")


def test_document_and_tavily_result_normalization():
    from types import SimpleNamespace

    doc = SimpleNamespace(metadata={"title": "Example", "url": "https://example.com"}, page_content="x" * 900)
    expected = [{"title": "Example", "url": "https://example.com", "snippet": "x" * 800}]
    assert _document_results([doc], "Unknown") == expected
    assert _tavily_results([{**doc.metadata, "content": doc.page_content}]) == expected
