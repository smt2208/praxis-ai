from uuid import UUID, uuid4

from pydantic import BaseModel, Field, HttpUrl, model_validator


class ChatRequest(BaseModel):
    conversation_id: UUID
    request_id: UUID = Field(default_factory=uuid4)
    message: str = Field("", max_length=32000)
    images: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def validate_content(self):
        self.message = self.message.strip()
        if not self.message and not self.images:
            raise ValueError("Enter a message or attach an image.")
        return self


class Source(BaseModel):
    type: str
    title: str
    url: HttpUrl | None = None
    page: int | None = None


class Answer(BaseModel):
    answer: str
    agents_used: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
