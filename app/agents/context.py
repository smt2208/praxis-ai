"""Prepare messages and context for the orchestrator and workflows."""
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage


def format_current_time(user_tz: str | None = None) -> str:
    """Use the server's local time when the client's timezone is absent or invalid."""
    if user_tz:
        try:
            now = datetime.now(ZoneInfo(user_tz))
            return f"{now:%A, %B %d, %Y %H:%M:%S} ({user_tz} Time)"
        except (ValueError, ZoneInfoNotFoundError):
            pass
    return datetime.now().strftime("%A, %B %d, %Y %H:%M:%S")


def history_to_messages(history: list[dict]) -> list[BaseMessage]:
    """Convert stored messages without adding the latest query or user context."""
    messages: list[BaseMessage] = []
    for row in history:
        role = row.get("role")
        content = row.get("content", "")
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "system":
            messages.append(SystemMessage(content=content))
        else:
            messages.append(AIMessage(content=content))
    return messages


def build_image_history_context(history: list[dict]) -> str:
    """Include at most five recent image summaries or upload counts from earlier turns."""
    summaries: list[str] = []
    for message in history:
        metadata = message.get("metadata") or {}
        if metadata.get("image_summaries"):
            summaries.extend(metadata["image_summaries"])
        elif metadata.get("image_count") and message.get("role") == "user":
            summaries.append(f"User uploaded {metadata['image_count']} image(s) in a previous turn.")

    if not summaries:
        return ""
    return "PREVIOUS IMAGE CONTEXT:\n" + "\n".join(f"- {item}" for item in summaries[-5:])


def text_content(content: str | list, *, separator: str = "") -> str:
    """Read visible text from plain or multimodal messages, excluding tool and image blocks."""
    if isinstance(content, str):
        return content

    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
    return separator.join(parts)


def format_history(history: list, last_n: int = 8, max_chars_per_msg: int = 500) -> str:
    """
    Format a list of messages (dicts or BaseMessage objects) into a compact
    text summary for injection into LLM prompts.

    Args:
        history: List of message dicts ({"role": ..., "content": ...})
                 or LangChain BaseMessage objects.
        last_n:  Number of most recent messages to include. Keeps prompts
                 focused and within token budgets.
        max_chars_per_msg: Truncate individual messages beyond this length
                          to prevent token budget blowouts from large responses.

    Returns:
        A newline-joined string like "USER: ...\nASSISTANT: ..."
        or empty string if history is empty.
    """
    if not history:
        return ""

    formatted = []
    for m in history[-last_n:]:
        if isinstance(m, dict):
            role = m.get("role", "user").upper()
            content = m.get("content", "")
        else:
            role = getattr(m, "type", "human").upper()
            content = getattr(m, "content", "")

        content = text_content(content or "", separator=" ")
        if not content:
            continue

        # Truncate excessively long messages to keep router prompt within budget
        if len(content) > max_chars_per_msg:
            content = content[:max_chars_per_msg] + "…"

        formatted.append(f"{role}: {content}")

    return "\n".join(formatted)


def build_user_profile_context(user_row: dict | None) -> str:
    """Format user profile metadata (name, age, profession, location) into prompt context."""
    if not user_row:
        return ""

    parts = []
    if user_row.get("full_name"):
        parts.append(f"Name: {user_row['full_name']}")
    if user_row.get("age"):
        parts.append(f"Age: {user_row['age']}")
    if user_row.get("profession"):
        parts.append(f"Profession: {user_row['profession']}")

    location_items = [str(user_row[k]) for k in ("city", "state", "country") if user_row.get(k)]
    if location_items:
        parts.append(f"Location: {', '.join(location_items)}")

    if not parts:
        return ""

    return "User Profile Details:\n" + "\n".join(f"- {p}" for p in parts)
