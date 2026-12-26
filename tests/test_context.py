"""Unit tests for shared agent context builders."""
from langchain_core.messages import AIMessage, HumanMessage

from app.agents.context import (
    build_image_history_context,
    build_user_profile_context,
    format_history,
    text_content,
)


def test_format_history_truncates_and_respects_last_n() -> None:
    history = [
        {"role": "user", "content": "msg 1"},
        {"role": "assistant", "content": "x" * 100},
        {"role": "user", "content": "msg 3"},
    ]
    formatted = format_history(history, last_n=2, max_chars_per_msg=10)
    lines = formatted.splitlines()
    assert len(lines) == 2
    assert lines[0] == "ASSISTANT: " + ("x" * 10) + "…"
    assert lines[1] == "USER: msg 3"


def test_format_history_handles_multimodal_base_messages() -> None:
    messages = [
        HumanMessage(content=[{"type": "text", "text": "Inspect this"}, {"type": "image_url", "image_url": {"url": "x"}}]),
        AIMessage(content="Looks good."),
    ]
    formatted = format_history(messages)
    assert "HUMAN: Inspect this" in formatted
    assert "AI: Looks good." in formatted


def test_build_image_history_context() -> None:
    assert build_image_history_context([]) == ""
    history = [
        {"role": "user", "metadata": {"image_count": 2}},
        {"role": "assistant", "metadata": {"image_summaries": ["Two diagrams."]}},
    ]
    context = build_image_history_context(history)
    assert "2 image(s)" in context
    assert "Two diagrams." in context


def test_build_user_profile_context() -> None:
    assert build_user_profile_context(None) == ""
    assert build_user_profile_context({}) == ""

    profile = build_user_profile_context(
        {"full_name": "Alex", "age": 28, "profession": "Engineer", "city": "Austin", "country": "USA"}
    )
    assert "Name: Alex" in profile
    assert "Age: 28" in profile
    assert "Profession: Engineer" in profile
    assert "Location: Austin, USA" in profile


def test_text_content_preserves_spacing_and_excludes_nontext_blocks():
    blocks = ["A", {"type": "text", "text": " result"}, {"type": "tool_use", "text": "internal"}]
    assert text_content(blocks) == "A result"
    assert text_content("Plain text") == "Plain text"
