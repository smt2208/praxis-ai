"""Tests for Settings, AgentRoute, streaming chunk extraction, and tightened request schemas."""
import pytest
from pydantic import ValidationError

from app.agents.streaming import extract_text_chunks
from app.agents.types import AgentRoute
from app.config import Settings
from app.schemas import ChatRequest, IngestRequest

VALID_UUID = "550e8400-e29b-41d4-a716-446655440000"


def _make_settings(**overrides) -> Settings:
    base = {
        "secret_key": "test-secret",
        "postgres_user": "u",
        "postgres_password": "p",
        "postgres_host": "localhost",
        "postgres_db": "db",
        "qdrant_url": "http://localhost:6333",
        "openai_api_key": "sk-test",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


class TestSettings:
    def test_cors_origins_list_parses_csv_and_strips_whitespace(self) -> None:
        cfg = _make_settings(cors_origins=" https://praxisapp.online , http://localhost:5173 , ")
        assert cfg.cors_origins_list == ["https://praxisapp.online", "http://localhost:5173"]

    def test_cors_origins_list_defaults_to_wildcard_when_empty(self) -> None:
        cfg = _make_settings(cors_origins="   ")
        assert cfg.cors_origins_list == ["*"]


class TestAgentRoute:
    def test_route_values_match_orchestrator_contract(self) -> None:
        assert AgentRoute.VISION == "vision_agent"
        assert AgentRoute.KNOWLEDGE == "knowledge_team"
        assert AgentRoute.RESEARCH == "research_team"
        assert AgentRoute.FOLLOW_UP == "follow_up"
        assert AgentRoute.GENERAL == "general"


class TestExtractTextChunks:
    def test_plain_string_and_empty_string(self) -> None:
        assert extract_text_chunks("hello") == ["hello"]
        assert extract_text_chunks("") == []

    def test_multimodal_block_list_filters_non_text_and_empty(self) -> None:
        blocks = [
            {"type": "text", "text": "Part 1"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc"}},
            {"type": "text", "text": ""},
            "Part 2",
            {"type": "text", "text": "Part 3"},
        ]
        assert extract_text_chunks(blocks) == ["Part 1", "Part 2", "Part 3"]

    def test_non_string_non_list_returns_empty(self) -> None:
        assert extract_text_chunks(None) == []
        assert extract_text_chunks(123) == []


class TestRequestSchemas:
    def test_chat_request_accepts_and_normalizes_uuid(self) -> None:
        req = ChatRequest(conversation_id=f"  {VALID_UUID.upper()}  ", message="hi")
        assert req.conversation_id == VALID_UUID

    @pytest.mark.parametrize("bad_id", ["", "not-a-uuid", "12345"])
    def test_chat_request_rejects_invalid_uuid(self, bad_id: str) -> None:
        with pytest.raises(ValidationError):
            ChatRequest(conversation_id=bad_id, message="hi")

    def test_chat_request_enforces_max_five_images(self) -> None:
        req = ChatRequest(conversation_id=VALID_UUID, images=["img"] * 5)
        assert len(req.images) == 5

        with pytest.raises(ValidationError):
            ChatRequest(conversation_id=VALID_UUID, images=["img"] * 6)

    def test_ingest_request_validates_uuid_and_non_empty_url(self) -> None:
        req = IngestRequest(source_url="https://example.com/doc.pdf", conversation_id=VALID_UUID)
        assert req.conversation_id == VALID_UUID

        with pytest.raises(ValidationError):
            IngestRequest(source_url="https://example.com/doc.pdf", conversation_id="invalid")

        with pytest.raises(ValidationError):
            IngestRequest(source_url="", conversation_id=VALID_UUID)
