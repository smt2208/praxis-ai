"""
app/agents/types.py

Shared enums and lightweight domain types for the multi-agent orchestrator.
Single source of truth for route identifiers across router, orchestrator, and services.
"""
from enum import StrEnum


class AgentRoute(StrEnum):
    """Canonical specialist routes supported by the CEO router and orchestrator graph."""

    VISION = "vision_agent"
    KNOWLEDGE = "knowledge_team"
    RESEARCH = "research_team"
    FOLLOW_UP = "follow_up"
    GENERAL = "general"
    SUPERVISOR = "supervisor"
