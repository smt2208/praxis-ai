import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from app.config import Settings

passwords = PasswordHasher()


def matches(encoded: str, password: str) -> bool:
    try:
        return passwords.verify(encoded, password)
    except VerificationError:
        return False


def random_token() -> str:
    return secrets.token_urlsafe(32)


# Store a digest for each random token so a database row cannot be used as a login credential.
def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def access_token(settings: Settings, session) -> str:
    claims = {
        "sub": str(session["user_id"]),
        "sid": str(session["id"]),
        "exp": datetime.now(UTC) + timedelta(minutes=settings.access_minutes),
    }
    return jwt.encode(claims, settings.secret_key, algorithm="HS256")


def decode_token(settings: Settings, token: str) -> tuple[UUID, UUID]:
    claims = jwt.decode(
        token,
        settings.secret_key,
        algorithms=["HS256"],
        options={"require": ["exp", "sub", "sid"]},
    )
    return UUID(claims["sub"]), UUID(claims["sid"])
