from pathlib import Path

import asyncpg

from app.config import Settings


async def open_pool(settings: Settings) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=settings.postgres_user,
        password=settings.postgres_password,
        database=settings.postgres_db,
        # V1 tables may already exist in public on EC2. Keep v2 data and migrations separate.
        server_settings={"search_path": "praxis_v2"},
        min_size=1,
        max_size=10,
        command_timeout=30,
    )


async def migrate(pool: asyncpg.Pool) -> None:
    directory = Path(__file__).with_name("migrations")
    async with pool.acquire() as connection, connection.transaction():
        # Only one starting worker may check and apply pending migrations at a time.
        await connection.execute("SELECT pg_advisory_xact_lock(271815)")
        await connection.execute("CREATE SCHEMA IF NOT EXISTS praxis_v2")
        await connection.execute(
            "CREATE TABLE IF NOT EXISTS migrations (name text PRIMARY KEY)"
        )
        applied = await connection.fetch("SELECT name FROM migrations")
        names = {row["name"] for row in applied}
        for path in sorted(directory.glob("*.sql")):
            if path.name not in names:
                await connection.execute(path.read_text(encoding="utf-8"))
                await connection.execute(
                    "INSERT INTO migrations VALUES ($1)", path.name
                )
