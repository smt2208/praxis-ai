from datetime import timedelta


async def create(db, user_id, digest, days):
    await db.execute(
        "DELETE FROM sessions WHERE user_id=$1 AND expires_at<=now()", user_id
    )
    return await db.fetchrow(
        """INSERT INTO sessions(user_id, refresh_digest, expires_at)
           VALUES ($1, $2, now() + $3::interval) RETURNING id, user_id""",
        user_id,
        digest,
        timedelta(days=days),
    )


# A replayed token revokes its original session. An unknown token matches no session.
async def rotate(pool, previous, replacement, days):
    async with pool.acquire() as db, db.transaction():
        # Matching the old digest in the UPDATE lets only one request rotate it.
        session = await db.fetchrow(
            """UPDATE sessions SET refresh_digest=$2, expires_at=now()+$3::interval
               WHERE refresh_digest=$1 AND expires_at>now() RETURNING id, user_id""",
            previous,
            replacement,
            timedelta(days=days),
        )
        if session:
            await db.execute(
                "INSERT INTO used_refresh_tokens VALUES ($1,$2)",
                previous,
                session["id"],
            )
        else:
            await db.execute(
                "DELETE FROM sessions WHERE id=(SELECT session_id FROM used_refresh_tokens WHERE digest=$1)",
                previous,
            )
        return session


async def revoke(db, user_id, session_id=None):
    await db.execute(
        "DELETE FROM sessions WHERE user_id=$1 AND ($2::uuid IS NULL OR id=$2)",
        user_id,
        session_id,
    )
