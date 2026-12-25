from dataclasses import dataclass, field
from typing import Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.chat import Answer, Source

Agent = Literal["documents", "vision", "web", "academic"]


class Task(BaseModel):
    agent: Agent
    query: str = Field(min_length=1, max_length=2000)
    overview: bool


class Plan(BaseModel):
    tasks: list[Task]


@dataclass
class Finding:
    agent: Agent
    text: str
    sources: list[Source] = field(default_factory=list)
    failed: bool = False


@dataclass
class Turn:
    user_id: UUID
    cid: UUID
    prompt: str
    context: list[dict]
    # The server supplies document IDs, current image data URLs and historical S3 keys.
    documents: dict[UUID, str]
    images: list[str]
    previous_images: list[str]


# LangGraph carries these values between nodes for one chat request.
class GraphState(TypedDict):
    turn: Turn
    tasks: list[Task]
    findings: list[Finding]
    seen: list[tuple[str, str]]
    rounds: int
    review: bool
    answer: Answer
