from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_token
from app.db.users import authenticated

bearer = HTTPBearer(auto_error=False)


async def current_user(
    request: Request, auth: HTTPAuthorizationCredentials | None = Depends(bearer)
):
    if auth:
        try:
            ids = decode_token(request.app.state.settings, auth.credentials)
        except (jwt.InvalidTokenError, ValueError):
            raise HTTPException(401, "Invalid or expired session") from None
        # A revoked session must stop working even while its signed JWT is still valid.
        user = await authenticated(request.app.state.pool, *ids)
        if user:
            return user
    raise HTTPException(401, "Sign in required")


User = Annotated[dict, Depends(current_user)]
