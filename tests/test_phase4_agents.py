"""Unit tests for Phase 4 multi-agent, RAG, and tool refactors."""
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agents.orchestrator import _history_to_messages
from app.agents.teams.knowledge import retrieve_node, rrf_merge
from app.agents.teams.research import reporter_node
from app.agents.teams.vision import _prepare_vision_messages
from app.agents.tools.web_search import search_node


class TestOrchestratorHelpers:
    def test_history_to_messages_preserves_system_user_and_assistant_roles(self) -> None:
        msgs = _history_to_messages([
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ])
        assert isinstance(msgs[0], SystemMessage)
        assert isinstance(msgs[1], HumanMessage)
        assert isinstance(msgs[2], AIMessage)


class TestKnowledgeRAG:
    def test_rrf_merge_ranks_shared_high_rank_chunks_first(self) -> None:
        set1 = "chunk_a\n\n---\n\nchunk_b\n\n---\n\nchunk_c"
        set2 = "chunk_b\n\n---\n\nchunk_d"
        merged = rrf_merge([set1, set2])
        ordered = merged.split("\n\n---\n\n")
        assert ordered[0] == "chunk_b"
        assert set(ordered) == {"chunk_a", "chunk_b", "chunk_c", "chunk_d"}

    async def test_retrieve_node_skips_query_expansion_for_global_queries(self) -> None:
        fake_tool = MagicMock()
        fake_tool.ainvoke = AsyncMock(return_value="[Source: doc.pdf | Page 1]\nFull summary text")

        with (
            patch("app.agents.teams.knowledge._expand_queries", new=AsyncMock()) as mock_expand,
            patch("app.agents.teams.knowledge.build_hybrid_retriever", return_value=fake_tool),
        ):
            result = await retrieve_node({
                "query": "Summarize this document",
                "user_id": "u1",
                "conversation_id": "c1",
                "history_summary": "",
                "user_context": "",
                "rewritten_query": "Summarize this document",
                "expanded_queries": [],
                "rag_results": "",
                "is_sufficient": True,
                "web_results": "",
                "final_answer": "",
            })

        mock_expand.assert_not_awaited()
        assert result["expanded_queries"] == ["Summarize this document"]
        assert fake_tool.ainvoke.await_count == 1


class TestResearchAndVision:
    async def test_reporter_node_handles_braces_in_query_and_injects_user_context(self) -> None:
        fake_llm = MagicMock()
        fake_llm.ainvoke = AsyncMock(return_value=AIMessage(content="Final Report"))

        with patch("app.agents.teams.research.get_chat_llm", return_value=fake_llm):
            out = await reporter_node({
                "query": "Compare {BERT} vs {GPT}",
                "history_summary": "",
                "user_tz": None,
                "user_context": "User Profile Details:\n- Name: Alex",
                "research_plan": [],
                "findings": ["Step 1: finding"],
                "iteration": 1,
                "final_report": "",
            })

        assert out["final_report"] == "Final Report"
        sent_messages = fake_llm.ainvoke.await_args.args[0]
        assert "Compare {BERT} vs {GPT}" in sent_messages[0].content
        assert any("Name: Alex" in m.content for m in sent_messages if isinstance(m, SystemMessage))

    def test_prepare_vision_messages_injects_user_context_once(self) -> None:
        msgs = _prepare_vision_messages(
            query="Describe this",
            images=["data:image/png;base64,abc"],
            history=[HumanMessage(content="prev")],
            doc_context="Doc excerpt",
            user_context="PREVIOUS IMAGE CONTEXT:\n- prior img",
        )
        system_msgs = [m for m in msgs if isinstance(m, SystemMessage)]
        assert len(system_msgs) == 2
        assert "Doc excerpt" in system_msgs[0].content
        assert "PREVIOUS IMAGE CONTEXT" in system_msgs[1].content


class TestWebSearchFallback:
    async def test_search_node_falls_back_when_primary_provider_fails(self) -> None:
        failing = AsyncMock(side_effect=RuntimeError("rate limited"))
        succeeding = AsyncMock(
            return_value=[{"title": "Result", "url": "https://example.com", "snippet": "ok", "provider": "tavily"}]
        )
        fake_registry = {
            "firecrawl": ("firecrawl_api_key", failing),
            "tavily": ("tavily_api_key", succeeding),
        }
        with (
            patch("app.agents.tools.web_search._PROVIDER_REGISTRY", fake_registry),
            patch(
                "app.agents.tools.web_search._get_configured_providers",
                return_value={"firecrawl": "fc-key", "tavily": "tv-key"},
            ),
        ):
            out = await search_node({
                "query": "latest python release",
                "preferred_provider": "firecrawl",
                "active_provider": "firecrawl",
                "fallback_providers": ["tavily"],
                "results": [],
                "formatted_output": "",
            })

        assert out["active_provider"] == "tavily"
        assert len(out["results"]) == 1
