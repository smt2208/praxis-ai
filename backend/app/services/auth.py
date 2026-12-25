import asyncio

from fastapi import HTTPException

import app.db.sessions as sessions
import app.db.users as users
from app.core.security import digest, matches, passwords, random_token
from app.integrations.email import send_link


async def register(state, body):
    encoded = await asyncio.to_thread(passwords.hash, body.password)
    async with state.pool.acquire() as db, db.transaction():
        # Roll back the new account if the verification email cannot be sent.
        user_id = await users.register(db, body.email, encoded, body.full_name)
        if not user_id:
            raise HTTPException(409, "Email already registered.")
        token = random_token()
        await users.issue_link(db, user_id, "verify", digest(token))
        await send_link(state, body.email, "verify", token)


async def request_link(state, email, purpose):
    user = await users.by_email(state.pool, email)
    if user and user["verified"] == (purpose == "reset"):
        token = random_token()
        async with state.pool.acquire() as db, db.transaction():
            await users.issue_link(db, user["id"], purpose, digest(token))
            await send_link(state, email, purpose, token)


async def redeem(state, token, password=None):
    purpose = "reset" if password else "verify"
    async with state.pool.acquire() as db, db.transaction():
        # Consume the link and apply the change in one transaction. Failure leaves the link usable.
        user_id = await users.consume_link(db, purpose, digest(token))
        if not user_id:
            raise HTTPException(400, "Link is invalid or expired.")
        if password:
            encoded = await asyncio.to_thread(passwords.hash, password)
            await users.change_password(db, user_id, encoded)
            await sessions.revoke(db, user_id)
        else:
            await users.verify(db, user_id)


async def login(state, body):
    user = await users.by_email(state.pool, body.email)
    if not user or not await asyncio.to_thread(
        matches, user["password_hash"], body.password
    ):
        raise HTTPException(401, "Invalid email or password.")
    if not user["verified"]:
        raise HTTPException(403, "Verify your email before signing in.")
    token = random_token()
    session = await sessions.create(
        state.pool, user["id"], digest(token), state.settings.refresh_days
    )
    return session, token


async def refresh(state, old_token):
    token = random_token()
    session = await sessions.rotate(
        state.pool, digest(old_token), digest(token), state.settings.refresh_days
    )
    if not session:
        raise HTTPException(401, "Session expired. Please sign in again.")
    return session, token
