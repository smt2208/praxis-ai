"""
app/agents/streaming.py

Shared streaming utilities for extracting text tokens from LangChain message chunks.
"""
from typing import Any


def extract_text_chunks(content: Any) -> list[str]:
    """
    Normalize LangChain AIMessageChunk content into a list of non-empty text strings.

    Handles both plain string chunks and structured multimodal content-block lists
    (e.g. [{"type": "text", "text": "..."}]).
    """
    if isinstance(content, str):
        return [content] if content else []

    if isinstance(content, list):
        chunks: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str) and text:
                    chunks.append(text)
            elif isinstance(block, str) and block:
                chunks.append(block)
        return chunks

    return []
