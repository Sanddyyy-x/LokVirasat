from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class VirasatAskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1500)
    history: list[ConversationTurn] = Field(default_factory=list, max_length=8)
    region_id: int | None = None
    category_id: int | None = None
    limit_sources: int = Field(default=5, ge=1, le=8)


class VirasatSourceCitation(BaseModel):
    content_id: UUID
    content_type: str
    title: str | None
    region_name: str | None
    category_name: str | None
    verification_status: str


class VirasatAskResponse(BaseModel):
    answer: str
    provider: str
    model: str
    grounded: bool
    citations: list[VirasatSourceCitation]
