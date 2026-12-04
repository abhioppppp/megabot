from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ThreadResponse(BaseModel):
    id: str
    title: str
    created_at: datetime


class ThreadListResponse(BaseModel):
    threads: list[ThreadResponse]


class CreateThreadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


RetrievalMode = Literal["none", "rag"]
MAX_SCOPED_DOCUMENTS = 200


class Citation(BaseModel):
    n: int
    document_id: str
    filename: str
    page: int | None = None
    snippet: str
    chunk_id: int
    score: float


class MessageResponse(BaseModel):
    id: str
    role: Literal["user", "assistant", "system"]
    content: str
    citations: list[Citation] = Field(default_factory=list)
    created_at: datetime


class MessageListResponse(BaseModel):
    messages: list[MessageResponse]


class ChatRequest(BaseModel):
    content: str = Field(min_length=1)
    retrieval: RetrievalMode = "none"
    document_ids: list[str] | None = Field(default=None, max_length=MAX_SCOPED_DOCUMENTS)

    @field_validator("content")
    @classmethod
    def reject_blank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message cannot be empty")
        return value
