"""Unit tests for CEO router fast-path rules, hard asset gates, and fallback handling."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agents.router import RouteDecision, _apply_hard_gates, _fast_route, resolve_route
from app.agents.types import AgentRoute


class TestFastRoute:
    def test_images_always_route_to_vision(self) -> None:
        decision = _fast_route("what is this?", has_history=False, has_images=True)
        assert decision == RouteDecision(primary_route=AgentRoute.VISION)

    @pytest.mark.parametrize("greeting", ["hi", "Hello!", "thanks.", "good morning"])
    def test_greetings_route_to_follow_up(self, greeting: str) -> None:
        decision = _fast_route(greeting, has_history=False, has_images=False)
        assert decision == RouteDecision(primary_route=AgentRoute.FOLLOW_UP)

    def test_rephrase_requires_history(self) -> None:
        without_history = _fast_route("make it shorter", has_history=False, has_images=False)
        with_history = _fast_route("make it shorter", has_history=True, has_images=False)
        assert without_history is None
        assert with_history == RouteDecision(primary_route=AgentRoute.FOLLOW_UP)

    def test_explicit_research_routes_to_research_team(self) -> None:
        decision = _fast_route(
            "do a deep dive on transformer attention",
            has_history=False,
            has_images=False,
        )
        assert decision == RouteDecision(primary_route=AgentRoute.RESEARCH)

    def test_general_question_falls_through_to_llm(self) -> None:
        decision = _fast_route(
            "What is the weather in Tokyo?",
            has_history=False,
            has_images=False,
        )
        assert decision is None


class TestHardGates:
    def test_blocks_knowledge_team_without_documents(self) -> None:
        gated = _apply_hard_gates(RouteDecision(primary_route=AgentRoute.KNOWLEDGE), has_documents=False, has_images=False)
        assert gated.primary_route == AgentRoute.GENERAL

    def test_allows_knowledge_team_with_documents(self) -> None:
        gated = _apply_hard_gates(RouteDecision(primary_route=AgentRoute.KNOWLEDGE), has_documents=True, has_images=False)
        assert gated.primary_route == AgentRoute.KNOWLEDGE

    def test_blocks_vision_agent_without_images(self) -> None:
        gated = _apply_hard_gates(RouteDecision(primary_route=AgentRoute.VISION), has_documents=False, has_images=False)
        assert gated.primary_route == AgentRoute.GENERAL


class TestResolveRoute:
    async def test_llm_error_falls_back_to_general(self) -> None:
        fake_llm = MagicMock()
        fake_llm.ainvoke = AsyncMock(side_effect=RuntimeError("API down"))
        with patch("app.agents.router._get_router_llm", return_value=fake_llm):
            decision = await resolve_route(
                query="Compare FastAPI and Litestar",
                history_text="",
                doc_context="",
                has_documents=False,
                has_images=False,
            )
        assert decision.primary_route == AgentRoute.GENERAL

    async def test_llm_decision_still_subject_to_hard_gates(self) -> None:
        fake_llm = MagicMock()
        fake_llm.ainvoke = AsyncMock(return_value=RouteDecision(primary_route=AgentRoute.KNOWLEDGE))
        with patch("app.agents.router._get_router_llm", return_value=fake_llm):
            decision = await resolve_route(
                query="Summarize my uploaded file",
                history_text="",
                doc_context="",
                has_documents=False,
                has_images=False,
            )
        assert decision.primary_route == AgentRoute.GENERAL
