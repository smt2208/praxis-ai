"""Unit tests for password hashing and JWT/refresh token utilities."""
from datetime import UTC, datetime, timedelta

import pytest
from jose import JWTError, jwt

from app.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_and_verify_roundtrip() -> None:
    hashed = hash_password("StrongPass123!")
    assert hashed != "StrongPass123!"
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass123!", hashed) is False


def test_verify_password_handles_corrupted_hash_safely() -> None:
    assert verify_password("StrongPass123!", "not-a-bcrypt-hash") is False


def test_access_token_roundtrip() -> None:
    token = create_access_token(user_id="user-123", email="alex@example.com")
    payload = decode_access_token(token)
    assert payload["sub"] == "user-123"
    assert payload["email"] == "alex@example.com"
    assert payload["type"] == "access"


def test_decode_access_token_rejects_wrong_token_type() -> None:
    settings = get_settings()
    bad_token = jwt.encode(
        {
            "sub": "user-123",
            "type": "refresh",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    with pytest.raises(JWTError):
        decode_access_token(bad_token)


def test_decode_access_token_rejects_expired_token() -> None:
    settings = get_settings()
    expired = jwt.encode(
        {
            "sub": "user-123",
            "type": "access",
            "exp": datetime.now(UTC) - timedelta(seconds=10),
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    with pytest.raises(JWTError):
        decode_access_token(expired)


def test_create_refresh_token_returns_unique_opaque_token_and_future_expiry() -> None:
    token1, exp1 = create_refresh_token()
    token2, _ = create_refresh_token()
    assert token1 != token2
    assert len(token1) >= 64
    assert exp1.tzinfo is None
    assert exp1 > datetime.now(UTC).replace(tzinfo=None)
