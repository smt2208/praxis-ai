"""Unit tests for shared agent context builders."""
from langchain_core.messages import AIMessage, HumanMessage

from app.agents.context import (
    build_doc_context,
    build_image_context,
    build_user_profile_context,
    format_history,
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


def test_build_doc_and_image_context() -> None:
    assert "Do NOT route to `knowledge_team`" in build_doc_context(False)
    assert "knowledge_team" in build_doc_context(True)
    assert "both" in build_image_context(has_images=True, count=2, has_documents=True)
    assert "No images" in build_image_context(has_images=False)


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
