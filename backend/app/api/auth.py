from fastapi import APIRouter, HTTPException, Request, Response

import app.services.auth as auth
from app.api.dependencies import User
from app.core.rate_limit import limiter
from app.core.security import access_token
from app.db.sessions import revoke
from app.db.users import update_profile
from app.schemas.auth import (
    Credentials,
    Email,
    EmailToken,
    Logout,
    Profile,
    Register,
    Reset,
)

router = APIRouter(prefix="/auth")
COOKIE_PATH = "/api/v2/auth"


# Browsers attach the refresh cookie automatically, so check the origin on session changes.
def check_origin(request):
    origin = request.headers.get("origin")
    if origin and origin != request.app.state.settings.app_url.rstrip("/"):
        raise HTTPException(403, "Invalid origin.")


def tokens(response, settings, session, refresh):
    # The browser keeps the refresh token in an HttpOnly cookie. React receives only the access token.
    response.set_cookie(
        "refresh",
        refresh,
        httponly=True,
        secure=settings.app_url.startswith("https://"),
        samesite="lax",
        path=COOKIE_PATH,
        max_age=settings.refresh_days * 86400,
    )
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": access_token(settings, session), "token_type": "bearer"}


@router.post("/register", status_code=201)
@limiter.limit("5/minute")
async def register(request: Request, body: Register):
    await auth.register(request.app.state, body)
    return {"needs_verification": True}


@router.post("/verify-email")
@limiter.limit("10/minute")
async def verify(request: Request, body: EmailToken):
    await auth.redeem(request.app.state, body.token)
    return {"message": "Email verified."}


@router.post("/resend-verification")
@limiter.limit("3/minute")
async def resend(request: Request, body: Email):
    await auth.request_link(request.app.state, body.email, "verify")
    return {"message": "Check your inbox for a verification link."}


@router.post("/login")
@limiter.limit("10/minute")
async def login(request: Request, response: Response, body: Credentials):
    check_origin(request)
    state = request.app.state
    return tokens(response, state.settings, *await auth.login(state, body))


@router.post("/refresh")
async def refresh(request: Request, response: Response):
    check_origin(request)
    state = request.app.state
    token = request.cookies.get("refresh")
    if not token:
        raise HTTPException(401, "Missing refresh token.")
    return tokens(response, state.settings, *await auth.refresh(state, token))


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, body: Logout, user: User):
    check_origin(request)
    await revoke(
        request.app.state.pool,
        user["id"],
        None if body.logout_all_devices else user["session_id"],
    )
    response.delete_cookie("refresh", path=COOKIE_PATH)


@router.get("/me")
async def me(user: User):
    return {
        "user_id": user["id"],
        "email": user["email"],
        "is_verified": True,
        "memory_enabled": user["memory_enabled"],
        **Profile(**dict(user)).model_dump(),
    }


@router.patch("/profile")
async def profile(request: Request, body: Profile, user: User):
    await update_profile(request.app.state.pool, user["id"], body)
    return {"message": "Profile updated."}


@router.post("/forgot-password")
@limiter.limit("5/minute")
async def forgot(request: Request, body: Email):
    await auth.request_link(request.app.state, body.email, "reset")
    return {"message": "If your account exists, check your email."}


@router.post("/reset-password")
@limiter.limit("5/minute")
async def reset(request: Request, body: Reset):
    await auth.redeem(request.app.state, body.token, body.new_password)
    return {"message": "Password updated."}
