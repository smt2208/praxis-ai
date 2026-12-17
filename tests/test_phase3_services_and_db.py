"""Unit tests for Phase 3 data layer boundaries and consolidated services."""
from contextlib import asynccontextmanager
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from app.db.messages import attach_message_image_urls, save_message
from app.db.refresh_tokens import rotate_refresh_token
from app.services.conversations import delete_conversation_with_assets
from app.services.email import _mask_token, _render_template, send_password_reset_email, send_verification_email


def _make_mock_pool(conn: AsyncMock) -> MagicMock:
    @asynccontextmanager
    async def _acquire():
        yield conn

    @asynccontextmanager
    async def _transaction():
        yield

    conn.transaction = _transaction
    pool = MagicMock()
    pool.acquire = _acquire
    pool.execute = AsyncMock()
    return pool


class TestEmailService:
    def test_mask_token_hides_middle_and_short_tokens(self) -> None:
        assert _mask_token("short") == "[REDACTED]"
        assert _mask_token("1234567890abcdef") == "1234...cdef"

    def test_render_template_substitutes_placeholder_and_falls_back_when_missing(self) -> None:
        rendered = _render_template(
            template_name="verify_email.html",
            placeholder="{{VERIFY_URL}}",
            url="https://example.com/verify?token=abc",
            fallback_html="<p>fallback</p>",
        )
        assert "https://example.com/verify?token=abc" in rendered

        fallback = _render_template(
            template_name="does_not_exist.html",
            placeholder="{{URL}}",
            url="https://example.com",
            fallback_html="<p>fallback</p>",
        )
        assert fallback == "<p>fallback</p>"

    def test_send_emails_without_api_key_logs_without_raising(self) -> None:
        # Default test settings have resend_api_key == ""
        send_verification_email("user@example.com", "token-1234567890")
        send_password_reset_email("user@example.com", "token-1234567890")


class TestConversationCleanupService:
    async def test_delete_conversation_with_assets_runs_all_cleanups(self) -> None:
        pool = MagicMock()
        with (
            patch("app.services.conversations.delete_conversation_chunks", new=AsyncMock()) as mock_qdrant,
            patch("app.services.conversations.delete_conversation_s3_images") as mock_s3,
            patch("app.services.conversations.delete_conversation", new=AsyncMock(return_value=True)) as mock_db,
        ):
            deleted = await delete_conversation_with_assets(pool, "conv-1", "user-1")

        assert deleted is True
        mock_qdrant.assert_awaited_once_with("conv-1")
        mock_s3.assert_called_once_with("conv-1")
        mock_db.assert_awaited_once_with(pool, "conv-1", "user-1")


class TestRefreshTokenRotation:
    async def test_rotate_refresh_token_commits_when_old_token_deleted(self) -> None:
        conn = AsyncMock()
        conn.execute.side_effect = ["DELETE 1", "INSERT 0 1"]
        pool = _make_mock_pool(conn)

        ok = await rotate_refresh_token(pool, "old-tok", "user-1", "new-tok", datetime(2030, 1, 1))
        assert ok is True
        assert conn.execute.await_count == 2

    async def test_rotate_refresh_token_returns_false_when_already_used(self) -> None:
        conn = AsyncMock()
        conn.execute.return_value = "DELETE 0"
        pool = _make_mock_pool(conn)

        ok = await rotate_refresh_token(pool, "stale-tok", "user-1", "new-tok", datetime(2030, 1, 1))
        assert ok is False
        assert conn.execute.await_count == 1


class TestMessagePersistence:
    async def test_save_message_returns_inserted_id(self) -> None:
        conn = AsyncMock()
        conn.fetchrow.return_value = {"id": "msg-uuid-123"}
        pool = _make_mock_pool(conn)

        msg_id = await save_message(pool, "conv-1", "user", "hello", metadata={"image_count": 1})
        assert msg_id == "msg-uuid-123"
        conn.fetchrow.assert_awaited_once()
        conn.execute.assert_awaited_once()

    async def test_attach_message_image_urls_skips_empty_and_updates_by_id(self) -> None:
        pool = MagicMock()
        pool.execute = AsyncMock()

        await attach_message_image_urls(pool, "msg-1", [])
        pool.execute.assert_not_awaited()

        await attach_message_image_urls(pool, "msg-1", ["https://s3/a.png"])
        pool.execute.assert_awaited_once()
        args = pool.execute.await_args.args
        assert "WHERE id = $2" in args[0]
        assert args[2] == "msg-1"
