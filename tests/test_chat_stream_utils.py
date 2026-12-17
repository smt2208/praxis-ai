"""Unit tests for SSE formatting and image summary helpers."""
import json

from app.services.chat_stream import _extract_image_summary, format_sse


def test_format_sse_follows_w3c_wire_format() -> None:
    raw = format_sse("token", {"agent": "general", "content": "Hello"})
    assert raw.startswith("event: token\ndata: ")
    assert raw.endswith("\n\n")
    data_line = raw.splitlines()[1].removeprefix("data: ")
    assert json.loads(data_line) == {"agent": "general", "content": "Hello"}


def test_extract_image_summary_handles_empty_short_and_long_text() -> None:
    assert _extract_image_summary("") == ""
    assert _extract_image_summary("First paragraph.\n\nSecond paragraph.") == "First paragraph."

    long_para = "A" * 250
    summary = _extract_image_summary(long_para, max_length=200)
    assert len(summary) == 203
    assert summary.endswith("...")
