"""
app/schemas/ingest.py

Document ingestion request and response models.
"""
from pydantic import BaseModel, Field

from app.schemas.common import UUIDStr


class IngestRequest(BaseModel):
    """Trigger document ingestion from an S3 URL or public HTTP(S) URL."""

    source_url: str = Field(..., min_length=1, description="S3 URL or public URL of the document to ingest")
    conversation_id: UUIDStr = Field(..., description="The conversation ID to scope this document to")


class IngestResponse(BaseModel):
    message: str
    documents_stored: int
