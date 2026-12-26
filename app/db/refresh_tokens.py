"""
app/db/refresh_tokens.py

Refresh token storage and revocation queries.
"""
from datetime import datetime

import asyncpg


async def save_refresh_token(pool: asyncpg.Pool, user_id: str, token: str, expires_at: datetime) -> None:
    """Persist a refresh token to the DB."""
    await pool.execute(
        """
        INSERT INTO refresh_tokens (user_id, token, expires_at)
        VALUES ($1, $2, $3)
        """,
        user_id, token, expires_at,
    )


async def get_refresh_token(pool: asyncpg.Pool, token: str) -> dict | None:
    """
    Fetch a refresh token row.
    Returns None if not found OR if already expired.
    """
    row = await pool.fetchrow(
        """
        SELECT id, user_id, expires_at
        FROM refresh_tokens
        WHERE token = $1
          AND expires_at > (NOW() AT TIME ZONE 'utc')
        """,
        token,
    )
    return dict(row) if row else None


async def delete_refresh_token(pool: asyncpg.Pool, token: str, user_id: str | None = None) -> None:
    """Revoke a single refresh token (logout current device)."""
    if user_id is not None:
        await pool.execute(
            "DELETE FROM refresh_tokens WHERE token = $1 AND user_id = $2",
            token,
            user_id,
        )
    else:
        await pool.execute(
            "DELETE FROM refresh_tokens WHERE token = $1",
            token,
        )


async def delete_all_user_refresh_tokens(pool: asyncpg.Pool, user_id: str) -> None:
    """Revoke ALL refresh tokens for a user (logout all devices)."""
    await pool.execute(
        "DELETE FROM refresh_tokens WHERE user_id = $1",
        user_id,
    )


async def rotate_refresh_token(
    pool: asyncpg.Pool,
    old_token: str,
    user_id: str,
    new_token: str,
    new_expires_at: datetime,
) -> bool:
    """
    Atomically revoke `old_token` and persist `new_token` inside a single transaction.
    Returns True if rotation succeeded, or False if `old_token` was already consumed/revoked.
    """
    async with pool.acquire() as conn, conn.transaction():
        deleted = await conn.execute(
            """
            DELETE FROM refresh_tokens
            WHERE token = $1
              AND user_id = $2
              AND expires_at > (NOW() AT TIME ZONE 'utc')
            """,
            old_token,
            user_id,
        )
        if deleted != "DELETE 1":
            return False

        await conn.execute(
            """
            INSERT INTO refresh_tokens (user_id, token, expires_at)
            VALUES ($1, $2, $3)
            """,
            user_id,
            new_token,
            new_expires_at,
        )
        return True
