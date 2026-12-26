"""Agent workflows and their context handling."""
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agents.context import history_to_messages
from app.agents.tools import document_search
from app.agents.workflows.document_qa import retrieve_document_evidence, rrf_merge
from app.agents.workflows.research import reporter_node, researcher_node


class TestOrchestratorHelpers:
    def test_history_to_messages_preserves_system_user_and_assistant_roles(self) -> None:
        msgs = history_to_messages([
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

    async def test_summary_preserves_full_scan_intent(self) -> None:
        retrieve = MagicMock(return_value="[Source: notes.pdf | Page 1] Summary")
        with (
            patch("app.agents.workflows.document_qa.rewrite_query", return_value="Describe the attachment"),
            patch("app.agents.workflows.document_qa._expand_queries", new=AsyncMock()) as expand,
            patch("app.agents.workflows.document_qa.build_document_retriever", return_value=retrieve),
        ):
            evidence = await retrieve_document_evidence("Summarize this document", "u1", "c1", [])

        expand.assert_not_awaited()
        retrieve.assert_called_once_with("Summarize this document")
        assert "notes.pdf" in evidence


class TestResearch:
    async def test_failed_research_step_reports_missing_evidence(self) -> None:
        agent = MagicMock()
        agent.ainvoke = AsyncMock(side_effect=RuntimeError("Provider unavailable"))
        with patch("app.agents.workflows.research._get_research_agent", return_value=agent):
            result = await researcher_node({
                "query": "Review the literature",
                "user_tz": None,
                "research_plan": ["Find papers"],
                "findings": [],
                "iteration": 0,
                "final_report": "",
            })
        assert "No findings" in result["findings"][0]
        assert result["iteration"] == 1

    async def test_reporter_keeps_the_query_in_the_user_message(self) -> None:
        fake_llm = MagicMock()
        fake_llm.ainvoke = AsyncMock(return_value=AIMessage(content="Final Report"))

        with patch("app.agents.workflows.research.get_chat_llm", return_value=fake_llm):
            out = await reporter_node({
                "query": "Compare {BERT} vs {GPT}",
                "user_tz": None,
                "research_plan": [],
                "findings": ["Step 1: finding"],
                "iteration": 1,
                "final_report": "",
            })

        assert out["final_report"] == "Final Report"
        sent_messages = fake_llm.ainvoke.await_args.args[0]
        assert "Compare {BERT} vs {GPT}" in sent_messages[-1].content
        assert "{BERT}" not in sent_messages[0].content


def test_document_search_uses_same_scope_for_targeted_and_full_queries(monkeypatch):
    store = MagicMock()
    retriever = store.as_retriever.return_value
    retriever.invoke.return_value = []
    scroll = MagicMock(return_value=[
        MagicMock(payload={"page": 2, "source": "notes", "page_content": "Second"}),
        MagicMock(payload={"metadata": {"page": 1, "source": "notes"}, "page_content": "First"}),
    ])
    monkeypatch.setattr(document_search, "get_vector_store", lambda: store)
    monkeypatch.setattr(document_search, "scroll_document_chunks", scroll)
    retrieve = document_search.build_document_retriever("user-1", "conversation-1")
    scope = store.as_retriever.call_args.kwargs["search_kwargs"]["filter"]
    assert [{field.key: field.match.value for field in branch.must} for branch in scope.should] == [
        {"user_id": "user-1", "conversation_id": "conversation-1"},
        {"metadata.user_id": "user-1", "metadata.conversation_id": "conversation-1"},
    ]

    retrieve("When is the deadline?")
    retriever.invoke.assert_called_once_with("When is the deadline?")
    scroll.assert_not_called()
    content = retrieve("Summarize the document")
    scroll.assert_called_once_with(scope)
    assert content.index("First") < content.index("Second")
