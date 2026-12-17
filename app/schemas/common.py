"""
app/schemas/common.py

Shared Pydantic v2 annotated types and validators used across request/response schemas.
"""
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator


def _validate_uuid_str(value: str) -> str:
    """Validate that a string is a valid UUID and return its canonical lowercase form."""
    try:
        return str(UUID(value.strip()))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Must be a valid UUID string.") from exc


UUIDStr = Annotated[str, AfterValidator(_validate_uuid_str)]
