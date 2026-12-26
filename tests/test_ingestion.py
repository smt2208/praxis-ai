"""Ingestion validation, parsing, indexing and temporary file cleanup."""
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.services.ingestion import parsing, pipeline, sources

CONVERSATION = "550e8400-e29b-41d4-a716-446655440000"
UPLOAD = "/api/v1/ingest/file"
FORM = {"conversation_id": CONVERSATION}


async def test_authorization_and_duplicate_checks_precede_upload(api_client, owner, monkeypatch):
    duplicate = AsyncMock(return_value=True)
    index = AsyncMock()
    monkeypatch.setattr(pipeline, "check_document_exists", duplicate)
    monkeypatch.setattr(pipeline, "_index_document", index)
    files = {"file": ("notes.txt", b"private")}
    owner.return_value = False
    assert (await api_client.post(UPLOAD, data=FORM, files=files)).status_code == 404
    duplicate.assert_not_awaited()
    owner.return_value = True
    assert (await api_client.post(UPLOAD, data=FORM, files=files)).status_code == 409
    index.assert_not_awaited()


async def test_invalid_sources_and_oversized_upload(api_client, monkeypatch, owner):
    response = await api_client.post("/api/v1/ingest", json={**FORM, "source_url": "file:///notes.txt"})
    assert response.status_code == 400
    assert (await api_client.post(UPLOAD, data=FORM, files={"file": ("notes.bin", b"bad")})).status_code == 400
    owner.assert_not_awaited()

    monkeypatch.setattr(pipeline, "check_document_exists", AsyncMock(return_value=False))
    monkeypatch.setattr(sources, "get_settings", lambda: MagicMock(max_upload_bytes=3))
    response = await api_client.post(UPLOAD, data=FORM, files={"file": ("notes.txt", b"four")})
    assert response.status_code == 413


@pytest.mark.parametrize("fail", [False, True])
async def test_indexing_precedes_recording_and_temp_file_is_removed(api_client, monkeypatch, fail):
    steps = []
    paths = []

    def parse(path):
        paths.append(path)
        assert path.is_file()
        return ["one", "two"]

    def index(docs, collection_name):
        steps.append("index")
        assert docs[1].metadata == {
            "source": "notes.txt", "page": 2, "conversation_id": CONVERSATION, "user_id": "user-1",
        }
        if fail:
            raise RuntimeError("private failure")
        return len(docs)

    monkeypatch.setattr(pipeline, "check_document_exists", AsyncMock(return_value=False))
    monkeypatch.setattr(pipeline, "parse_document", parse)
    monkeypatch.setattr(pipeline, "upsert_documents", index)
    monkeypatch.setattr(pipeline, "mark_conversation_has_documents", AsyncMock(side_effect=lambda *_: steps.append("mark")))
    monkeypatch.setattr(pipeline, "add_conversation_document", AsyncMock(side_effect=lambda *_: steps.append("record")))
    response = await api_client.post(UPLOAD, data=FORM, files={"file": ("notes.txt", b"one two")})
    assert not paths[0].exists()
    if fail:
        assert response.status_code == 500
        assert "private failure" not in response.text
        assert steps == ["index"]
    else:
        assert response.json()["documents_stored"] == 2
        assert steps == ["index", "mark", "record"]


async def test_url_ingestion_keeps_original_filename(api_client, monkeypatch, pool, tmp_path):
    url = "https://example.com/notes.md?version=2"

    @asynccontextmanager
    async def remote_document(requested_url):
        assert requested_url == url
        yield tmp_path / "download.md"

    record = AsyncMock()
    monkeypatch.setattr("app.routers.ingest.remote_document", remote_document)
    monkeypatch.setattr(pipeline, "check_document_exists", AsyncMock(return_value=False))
    monkeypatch.setattr(pipeline, "_index_document", AsyncMock(return_value=3))
    monkeypatch.setattr(pipeline, "mark_conversation_has_documents", AsyncMock())
    monkeypatch.setattr(pipeline, "add_conversation_document", record)
    response = await api_client.post("/api/v1/ingest", json={**FORM, "source_url": url})
    assert response.json() == {"message": "Document ingested successfully.", "documents_stored": 3}
    record.assert_awaited_once_with(pool, CONVERSATION, "notes.md")


async def test_download_rechecks_redirect_before_following_it(monkeypatch):
    requests = []

    def redirect(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://blocked.example/file"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(redirect))
    monkeypatch.setattr(sources.httpx, "AsyncClient", lambda **kwargs: client)
    validate = MagicMock(side_effect=[None, ValueError("forbidden")])
    monkeypatch.setattr(sources, "validate_safe_url", validate)
    url = "https://example.com/paper.pdf"
    with pytest.raises(ValueError, match="forbidden"):
        async with sources.remote_document(url):
            pytest.fail("A rejected redirect must not produce a document")
    assert requests == [url]
    validate.assert_called_with("https://blocked.example/file")


def test_parser_prefers_substantial_local_text_and_recovers_partial_text(tmp_path, monkeypatch):
    path = tmp_path / "test.md"
    cloud = MagicMock(return_value=[])
    monkeypatch.setattr(parsing, "_llamaparse_extract", cloud)
    path.write_text("x" * 50, encoding="utf-8")
    assert parsing.parse_document(path) == ["x" * 50]
    cloud.assert_not_called()
    path.write_text("partial", encoding="utf-8")
    assert parsing.parse_document(path) == ["partial"]
    cloud.return_value = ["complete"]
    assert parsing.parse_document(path) == ["complete"]
