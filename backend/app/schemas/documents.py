from uuid import UUID

from pydantic import BaseModel, HttpUrl


class ImportDocument(BaseModel):
    conversation_id: UUID
    source_url: HttpUrl
