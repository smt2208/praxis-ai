from datetime import timedelta


async def by_email(db, email):
    return await db.fetchrow("SELECT * FROM users WHERE email=$1", email.lower())


async def authenticated(db, user_id, session_id):
    return await db.fetchrow(
        """SELECT u.id, u.email, u.full_name, u.age, u.profession, u.city, u.state, u.country,
                  u.memory_enabled, u.memory_version, s.id AS session_id
           FROM users u JOIN sessions s ON s.user_id=u.id
           WHERE u.id=$1 AND s.id=$2 AND u.verified AND s.expires_at>now()""",
        user_id,
        session_id,
    )


async def register(db, email, encoded, name):
    return await db.fetchval(
        """INSERT INTO users(email, password_hash, full_name) VALUES ($1,$2,$3)
           ON CONFLICT (email) DO NOTHING RETURNING id""",
        email.lower(),
        encoded,
        name,
    )


async def issue_link(db, user_id, purpose, digest):
    lifetime = timedelta(hours=24) if purpose == "verify" else timedelta(minutes=30)
    await db.execute(
        """INSERT INTO email_tokens VALUES ($1,$2,$3,now()+$4::interval)
           ON CONFLICT (user_id, purpose) DO UPDATE
           SET digest=excluded.digest, expires_at=excluded.expires_at""",
        user_id,
        purpose,
        digest,
        lifetime,
    )


# DELETE RETURNING lets only one request redeem a link, even on concurrent clicks.
async def consume_link(db, purpose, digest):
    return await db.fetchval(
        """DELETE FROM email_tokens WHERE purpose=$1 AND digest=$2 AND expires_at>now()
           RETURNING user_id""",
        purpose,
        digest,
    )


async def verify(db, user_id):
    await db.execute("UPDATE users SET verified=true WHERE id=$1", user_id)


async def change_password(db, user_id, encoded):
    await db.execute("UPDATE users SET password_hash=$2 WHERE id=$1", user_id, encoded)


async def update_profile(db, user_id, profile):
    await db.execute(
        """UPDATE users SET full_name=$2, age=$3, profession=$4, city=$5, state=$6, country=$7
           WHERE id=$1""",
        user_id,
        profile.full_name,
        profile.age,
        profile.profession,
        profile.city,
        profile.state,
        profile.country,
    )


# Clearing memory passes None to keep the preference while invalidating queued writes.
async def set_memory(db, user_id, enabled):
    await db.execute(
        """UPDATE users SET memory_enabled=COALESCE($2,memory_enabled),
           memory_version=memory_version+1 WHERE id=$1""",
        user_id,
        enabled,
    )


async def can_remember(db, user_id, version):
    return await db.fetchval(
        "SELECT memory_enabled AND memory_version=$2 FROM users WHERE id=$1",
        user_id,
        version,
    )
