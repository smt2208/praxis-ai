"""Run a bounded conversation between the chat model and this turn's tools."""
import logging

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolCall, ToolMessage
from langchain_core.tools import BaseTool
from langsmith import traceable

from app.agents.context import (
    build_image_history_context,
    build_user_profile_context,
    history_to_messages,
    text_content,
)
from app.agents.prompts.general import FINISH_SYSTEM
from app.agents.routing import build_turn_tools, is_direct_follow_up, primary_route
from app.agents.types import AgentRoute
from app.agents.workflows.general import build_chat_messages, run_follow_up
from app.config import get_settings
from app.core.llm import get_chat_llm

logger = logging.getLogger(__name__)


async def _invoke_tool(call: ToolCall, tools: dict[str, BaseTool], attempted: dict[str, set[str]]) -> str:
    """Accept only a query. Server-owned arguments never come from the model."""
    name, args = call["name"], call["args"]
    if name not in tools:
        return "This tool is unavailable for the current conversation."

    query = args.get("query")
    if set(args) != {"query"} or not isinstance(query, str) or not query.strip():
        return "Supply a single non-empty query."

    query = query.strip()
    previous = attempted.setdefault(name, set())
    if query in previous or (name == "deep_research" and previous):
        return "Already attempted. Use the earlier result."
    previous.add(query)

    logger.info("Invoking chat tool %s", name)
    try:
        result = await tools[name].ainvoke({"query": query})
    except Exception as exc:
        logger.warning("Chat tool %s failed (%s)", name, type(exc).__name__)
        return "Lookup failed. Do not infer evidence from this result."
    return result if isinstance(result, str) and result.strip() else "No results available."


async def _answer_with_tools(
    messages: list[BaseMessage], tools: dict[str, BaseTool], *, has_images: bool,
) -> tuple[AgentRoute, str]:
    settings = get_settings()
    remaining = settings.max_tool_calls_per_turn
    context_left = settings.max_context_chars
    attempted: dict[str, set[str]] = {}
    model = get_chat_llm(temperature=0.2)
    agent = model.bind_tools(list(tools.values()))

    while remaining and context_left:
        reply = await agent.ainvoke(messages)
        if not isinstance(reply, AIMessage) or reply.invalid_tool_calls:
            raise ValueError("Invalid assistant tool response")
        if not reply.tool_calls:
            return primary_route(attempted.keys(), has_images), text_content(reply.content)

        messages.append(reply)
        # Complete the whole batch, including skipped calls, before asking the model again.
        for call in reply.tool_calls:
            call_id = call.get("id")
            if not call_id:
                raise ValueError("Missing tool call ID")
            if remaining and context_left:
                remaining -= 1
                result = await _invoke_tool(call, tools, attempted)
                result = result[:context_left]
                context_left -= len(result)
            else:
                result = "Tool budget exhausted. Use the available evidence."
            messages.append(ToolMessage(content=result, tool_call_id=call_id))

    # Finish with the unbound model to prevent further tool calls.
    final = await model.ainvoke([*messages, SystemMessage(content=FINISH_SYSTEM)])
    if not isinstance(final, AIMessage) or final.tool_calls or final.invalid_tool_calls:
        raise ValueError("Expected a final assistant answer")
    return primary_route(attempted.keys(), has_images), text_content(final.content)


@traceable(name="Orchestrator", run_type="chain")
async def run_orchestrator(
    query: str,
    history: list[dict],
    user_id: str,
    conversation_id: str,
    has_documents: bool,
    images: list[str] | None = None,
    user_tz: str | None = None,
    memory_context: str = "",
    user_profile: dict | None = None,
) -> tuple[AgentRoute, str]:
    """Keep the model, evidence and scoped tools local to one authenticated turn."""
    dialogue = history_to_messages(history)
    context = [build_user_profile_context(user_profile), memory_context, build_image_history_context(history)]
    user_context = "\n\n".join(filter(None, context))

    if not images and is_direct_follow_up(query, has_history=bool(dialogue), has_documents=has_documents):
        return AgentRoute.FOLLOW_UP, await run_follow_up(query, dialogue, user_context)

    tools = build_turn_tools(
        user_id=user_id,
        conversation_id=conversation_id,
        has_documents=has_documents,
        history=dialogue,
        user_tz=user_tz,
    )
    messages = build_chat_messages(query, dialogue, images or [], user_tz, user_context)
    return await _answer_with_tools(messages, tools, has_images=bool(images))
