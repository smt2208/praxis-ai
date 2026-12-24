"""
app/schemas/chat.py

Chat request and response models.
"""
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import UUIDStr


class ChatRequest(BaseModel):
    """Payload for sending a chat message."""

    conversation_id: UUIDStr = Field(description="UUID of the conversation thread.")
    message: str = Field(default="", description="User query text. Can be empty if images are provided.")
    images: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="List of base64 data URIs or image URLs, max 5 images.",
    )


class ChatResponse(BaseModel):
    """Response payload returned by the chat endpoint."""

    answer: str = Field(description="Assistant markdown response.")
    route: str = Field(description="Specialist agent route that handled the request.")


class MessageResponse(BaseModel):
    """Historical message representation returned by conversation history endpoints."""

    role: str = Field(description="Message author role: 'user', 'assistant', or 'system'.")
    content: str = Field(description="Raw markdown message content.")
    images: list[str] = Field(default_factory=list, description="List of image URLs or URIs attached to this message.")
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Arbitrary message metadata including image summaries.",
    )
