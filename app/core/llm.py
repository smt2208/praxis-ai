"""
app/core/llm.py

Lazy, cached ChatOpenAI factories.

Replaces import-time `ChatOpenAI(...)` module globals so:
  - Importing application modules never requires OPENAI_API_KEY in os.environ.
  - Identical (model, temperature) configurations reuse a single client instance.
  - Tests can override settings or clear caches cleanly via `clear_llm_caches()`.
"""
from functools import lru_cache
from typing import Any

from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from app.config import get_settings


@lru_cache(maxsize=16)
def get_chat_llm(model: str | None = None, temperature: float = 0.0) -> ChatOpenAI:
    """Return a cached ChatOpenAI client configured from application Settings."""
    settings = get_settings()
    resolved_model = model or settings.default_model
    return ChatOpenAI(
        model=resolved_model,
        temperature=temperature,
        api_key=SecretStr(settings.openai_api_key),
    )


def get_fast_llm(temperature: float = 0.0) -> ChatOpenAI:
    """Return a cached lightweight/fast ChatOpenAI client for utility tasks."""
    return get_chat_llm(model=get_settings().fast_model, temperature=temperature)


@lru_cache(maxsize=16)
def get_structured_llm(
    schema: type[BaseModel],
    model: str | None = None,
    temperature: float = 0.0,
) -> Any:
    """Return a cached ChatOpenAI runnable bound to a Pydantic structured output schema."""
    return get_chat_llm(model=model, temperature=temperature).with_structured_output(schema)


def clear_llm_caches() -> None:
    """Clear all cached LLM instances (useful in tests or credential rotation)."""
    get_structured_llm.cache_clear()
    get_chat_llm.cache_clear()
