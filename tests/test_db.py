"""PostgreSQL transactions and message metadata."""
from contextlib import asynccontextmanager
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db import connection
from app.db.messages import attach_message_image_urls, save_chat_turn
from app.db.refresh_tokens import rotate_refresh_token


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
    async def test_save_chat_turn_returns_inserted_id(self) -> None:
        conn = AsyncMock()
        conn.fetchval.return_value = "msg-uuid-123"
        pool = _make_mock_pool(conn)

        msg_id = await save_chat_turn(pool, "conv-1", "hello", "hi", {"image_count": 1}, {})
        assert msg_id == "msg-uuid-123"
        assert conn.fetchval.await_args.args[1:] == ("conv-1", "hello", '{"image_count": 1}')
        assert conn.execute.await_count == 2
        assert conn.execute.await_args_list[0].args[1:] == ("conv-1", "hi", "{}")
        assert "UPDATE conversations" in conn.execute.await_args.args[0]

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


async def test_migration_failure_closes_the_pool(monkeypatch):
    pool = _make_mock_pool(AsyncMock())
    pool.close = AsyncMock()
    monkeypatch.setattr(connection.asyncpg, "create_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(connection, "run_migrations", AsyncMock(side_effect=RuntimeError("migration failed")))
    with pytest.raises(RuntimeError, match="migration failed"):
        await connection.init_db_pool(MagicMock())
    pool.close.assert_awaited_once()
