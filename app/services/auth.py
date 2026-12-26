"""Account registration, session management and password recovery."""
import asyncio
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import asyncpg

from app.core.security import create_access_token, create_refresh_token, hash_password, verify_password
from app.db import refresh_tokens, users
from app.integrations.email import send_password_reset_email, send_verification_email
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserMeResponse,
)


class EmailAlreadyRegisteredError(Exception):
    """An account already exists for the requested email."""


class AuthenticationError(Exception):
    """Credentials or session no longer identify an active user."""


class EmailNotVerifiedError(Exception):
    """The password is valid but the account is awaiting verification."""


class InvalidLinkError(Exception):
    """A verification or password reset link cannot be used."""


async def register(pool: asyncpg.Pool, body: RegisterRequest, schedule: Callable[..., None]) -> TokenResponse:
    if await users.get_user_by_email(pool, body.email):
        raise EmailAlreadyRegisteredError("An account with this email already exists.")

    hashed = await asyncio.to_thread(hash_password, body.password)
    user_id = await users.create_user(pool, body.email, hashed, body.full_name)
    token = secrets.token_urlsafe(32)
    await users.set_verification_token(pool, user_id, token)
    schedule(send_verification_email, body.email, token)
    return TokenResponse(access_token="", refresh_token="", needs_verification=True)


async def verify_email(pool: asyncpg.Pool, token: str) -> None:
    if not await users.verify_email_token(pool, token):
        raise InvalidLinkError("Verification link is invalid or has already been used.")


async def login(pool: asyncpg.Pool, body: LoginRequest) -> TokenResponse:
    user = await users.get_user_by_email(pool, body.email)
    if not user or not await asyncio.to_thread(verify_password, body.password, user["hashed_password"]):
        raise AuthenticationError("Incorrect email or password.")
    if not user["is_verified"]:
        raise EmailNotVerifiedError("Please verify your email before logging in. Check your inbox for the verification link.")

    user_id = str(user["id"])
    access_token = create_access_token(user_id, user["email"])
    refresh_token, expires_at = create_refresh_token()
    await refresh_tokens.save_refresh_token(pool, user_id, refresh_token, expires_at)
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


async def _require_user(pool: asyncpg.Pool, user_id: str) -> dict:
    user = await users.get_user_by_id(pool, user_id)
    if not user:
        raise AuthenticationError("User no longer exists.")
    return user


async def refresh(pool: asyncpg.Pool, old_token: str) -> TokenResponse:
    token_row = await refresh_tokens.get_refresh_token(pool, old_token)
    if not token_row:
        raise AuthenticationError("Refresh token is invalid or has expired. Please log in again.")

    user = await _require_user(pool, str(token_row["user_id"]))
    user_id = str(user["id"])
    new_token, expires_at = create_refresh_token()
    # Only the transaction that consumes the old token may issue a replacement.
    rotated = await refresh_tokens.rotate_refresh_token(
        pool, old_token=old_token, user_id=user_id, new_token=new_token, new_expires_at=expires_at,
    )
    if not rotated:
        raise AuthenticationError("Refresh token is invalid or has already been used. Please log in again.")
    return TokenResponse(access_token=create_access_token(user_id, user["email"]), refresh_token=new_token)


async def logout(pool: asyncpg.Pool, user_id: str, body: LogoutRequest) -> None:
    if body.logout_all_devices:
        await refresh_tokens.delete_all_user_refresh_tokens(pool, user_id)
    else:
        await refresh_tokens.delete_refresh_token(pool, body.refresh_token, user_id)


async def get_profile(pool: asyncpg.Pool, user_id: str) -> UserMeResponse:
    user = await _require_user(pool, user_id)
    return UserMeResponse(
        user_id=str(user["id"]),
        email=user["email"],
        is_verified=user.get("is_verified", False),
        full_name=user.get("full_name") or "",
        memory_enabled=user.get("memory_enabled") is not False,
        age=user.get("age"),
        profession=user.get("profession") or "",
        city=user.get("city") or "",
        state=user.get("state") or "",
        country=user.get("country") or "",
    )


async def update_profile(pool: asyncpg.Pool, user_id: str, body: UpdateProfileRequest) -> None:
    await users.update_user_profile(pool, user_id, **body.model_dump())


async def request_password_reset(pool: asyncpg.Pool, email: str, schedule: Callable[..., None]) -> None:
    if not await users.get_user_by_email(pool, email):
        return
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=30)
    if await users.set_password_reset_token(pool, email, token, expires_at):
        schedule(send_password_reset_email, email, token)


async def reset_password(pool: asyncpg.Pool, body: ResetPasswordRequest) -> None:
    invalid_link = "This reset link is invalid or has expired. Please request a new one."
    if not await users.get_user_by_reset_token(pool, body.token):
        raise InvalidLinkError(invalid_link)
    hashed = await asyncio.to_thread(hash_password, body.new_password)
    if not await users.reset_user_password(pool, body.token, hashed):
        raise InvalidLinkError(invalid_link)
