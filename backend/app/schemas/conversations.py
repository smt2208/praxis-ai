from pydantic import BaseModel, Field


class NewConversation(BaseModel):
    title: str = Field("New Conversation", min_length=1, max_length=160)
