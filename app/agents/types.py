"""
app/agents/types.py

Shared enums and lightweight domain types for the multi-agent orchestrator.
Single source of truth for route identifiers across router, orchestrator, and services.
"""
from enum import StrEnum


class AgentRoute(StrEnum):
    """Stable primary labels for chat responses and stored metadata."""

    VISION = "vision_agent"
    KNOWLEDGE = "knowledge_team"
    RESEARCH = "research_team"
    FOLLOW_UP = "follow_up"
    GENERAL = "general"
