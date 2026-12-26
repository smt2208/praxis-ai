"""Prepare one model conversation for direct answers, tool use and multimodal input."""
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.context import format_current_time, text_content
from app.agents.prompts.general import FOLLOW_UP_SYSTEM, GENERAL_SYSTEM
from app.agents.prompts.vision import VISION_SYSTEM
from app.agents.workflows.vision import build_image_message
from app.core.llm import get_chat_llm


def build_chat_messages(
    query: str,
    history: list[BaseMessage],
    images: list[str],
    user_tz: str | None,
    user_context: str,
) -> list[BaseMessage]:
    instructions = [GENERAL_SYSTEM, f"Current date and time: {format_current_time(user_tz)}"]
    if images:
        instructions.append(VISION_SYSTEM)
    if user_context:
        instructions.append(user_context)
    latest = build_image_message(query, images) if images else HumanMessage(content=query)
    return [SystemMessage(content="\n\n".join(instructions)), *(history[-10:] if images else history), latest]


@traceable(name="Conversational follow-up", run_type="chain")
async def run_follow_up(query: str, history: list[BaseMessage], user_context: str = "") -> str:
    messages: list[BaseMessage] = [SystemMessage(content=FOLLOW_UP_SYSTEM)]
    if user_context:
        messages.append(SystemMessage(content=user_context))
    messages.extend(history[-10:])
    messages.append(HumanMessage(content=query))
    response = await get_chat_llm(temperature=0.7).ainvoke(messages)
    return text_content(response.content)
