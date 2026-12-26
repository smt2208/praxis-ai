"""Account, session and profile endpoints."""
import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from app.middleware.rate_limit import limiter
from app.routers.dependencies import get_current_user, get_pool
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserMeResponse,
    VerifyEmailRequest,
)
from app.services import auth

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
async def register(
    request: Request,
    body: RegisterRequest,
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Register a new user account and send a verification email.
    Returns empty tokens with `needs_verification=True` until email verification completes.
    """
    try:
        return await auth.register(pool, body, background_tasks.add_task)
    except auth.EmailAlreadyRegisteredError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/verify-email", status_code=status.HTTP_200_OK)
async def verify_email(body: VerifyEmailRequest, pool: asyncpg.Pool = Depends(get_pool)):
    """
    Activate a user account using the token from the verification email link.
    The token is consumed (set to NULL) on first use — cannot be reused.
    """
    try:
        await auth.verify_email(pool, body.token)
    except auth.InvalidLinkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"message": "Email verified successfully. You can now log in."}


@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute")
async def login(request: Request, body: LoginRequest, pool: asyncpg.Pool = Depends(get_pool)):
    """
    Authenticate with email + password.
    Blocks login if the email has not been verified yet.
    Returns both tokens on success.
    """
    try:
        return await auth.login(pool, body)
    except auth.AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except auth.EmailNotVerifiedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, pool: asyncpg.Pool = Depends(get_pool)):
    """
    Exchange a valid refresh token for a new access token + new refresh token.

    Rotation strategy: the old refresh token is deleted and a brand-new one
    is issued (refresh token rotation). This limits the damage if a refresh
    token is ever stolen — each token can only be used once.
    """
    try:
        return await auth.refresh(pool, body.refresh_token)
    except auth.AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    body: LogoutRequest,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """
    Revoke refresh token(s) to invalidate sessions.

    - logout_all_devices=False (default) → revoke only the provided token
    - logout_all_devices=True            → revoke ALL tokens for this user
    """
    await auth.logout(pool, current_user["id"], body)


@router.get("/me", response_model=UserMeResponse)
async def me(
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Return the currently authenticated user's info."""
    try:
        return await auth.get_profile(pool, current_user["id"])
    except auth.AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.patch("/profile", status_code=status.HTTP_200_OK)
async def update_profile(
    body: UpdateProfileRequest,
    pool: asyncpg.Pool = Depends(get_pool),
    current_user: dict = Depends(get_current_user),
):
    """Update mutable profile fields."""
    await auth.update_profile(pool, current_user["id"], body)
    return {"detail": "Profile updated."}


@router.post("/forgot-password", status_code=status.HTTP_200_OK)
@limiter.limit("5/minute")
async def forgot_password(
    request: Request,
    body: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Request a password reset email.

    Always returns 200 OK — even if the email is not registered.
    This prevents user enumeration attacks (attacker cannot tell if an
    email exists by observing a different response).
    """
    await auth.request_password_reset(pool, body.email, background_tasks.add_task)
    return {"message": "If an account exists for this email, a password reset link has been sent."}


@router.post("/reset-password", status_code=status.HTTP_200_OK)
async def reset_password(body: ResetPasswordRequest, pool: asyncpg.Pool = Depends(get_pool)):
    """
    Reset the user's password using a valid one-time token from the reset email.
    The token is consumed immediately after use — it cannot be reused.
    """
    try:
        await auth.reset_password(pool, body)
    except auth.InvalidLinkError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"message": "Password reset successfully. You can now log in with your new password."}
