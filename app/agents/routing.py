"""Expose only the capabilities and attachments available to this turn."""
import re
from collections.abc import Collection

from langchain_core.messages import BaseMessage
from langchain_core.tools import BaseTool, tool

from app.agents.tools import SEARCH_TOOLS
from app.agents.types import AgentRoute
from app.agents.workflows.document_qa import retrieve_document_evidence
from app.agents.workflows.research import run_deep_research

_TRIVIAL = re.compile(
    r"^(hi|hello|hey|yo|sup|thanks|thank you|thx|ok|okay|sure|"
    r"got it|cool|nice|great|good|bye|goodbye|see you|cheers|"
    r"good morning|good evening|good night|gm|gn)[\s!.,?]*$",
    re.IGNORECASE,
)

_FOLLOW_UP = re.compile(
    r"(make it (shorter|longer)|summarize this|explain that|say that again|"
    r"can you clarify|more details|elaborate)[\s!.,?]*",
    re.IGNORECASE,
)


def is_direct_follow_up(query: str, *, has_history: bool, has_documents: bool) -> bool:
    """Only bypass tool selection for complete, unambiguous conversational requests."""
    text = query.strip()
    return bool(_TRIVIAL.fullmatch(text) or (has_history and not has_documents and _FOLLOW_UP.fullmatch(text)))


def build_turn_tools(
    *,
    user_id: str,
    conversation_id: str,
    has_documents: bool,
    history: list[BaseMessage],
    user_tz: str | None,
) -> dict[str, BaseTool]:
    """The model supplies the search query. Identity and conversation state come from the server."""

    @tool
    async def deep_research(query: str) -> str:
        """Investigate an explicit request for a detailed, multi-source research report."""
        return await run_deep_research(query, user_tz=user_tz)

    available = [*SEARCH_TOOLS, deep_research]
    if has_documents:

        @tool
        async def knowledge_base_search(query: str) -> str:
            """Retrieve evidence from this conversation's uploaded files. Include the scope of a summary request."""
            return await retrieve_document_evidence(query, user_id, conversation_id, history)

        available.append(knowledge_base_search)

    return {capability.name: capability for capability in available}


def primary_route(used: Collection[str], has_images: bool) -> AgentRoute:
    """Keep the existing history label without using it to constrain execution."""
    if has_images:
        return AgentRoute.VISION
    if "knowledge_base_search" in used:
        return AgentRoute.KNOWLEDGE
    if "deep_research" in used:
        return AgentRoute.RESEARCH
    return AgentRoute.GENERAL
