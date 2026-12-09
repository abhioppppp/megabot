from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_THREAD_TITLE_LENGTH = 200


class ThreadResponse(BaseModel):
    id: str
    title: str
    pinned_at: datetime | None = None
    created_at: datetime


class ThreadListResponse(BaseModel):
    threads: list[ThreadResponse]


class CreateThreadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UpdateThreadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=MAX_THREAD_TITLE_LENGTH)
    pinned: bool | None = None

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        collapsed = " ".join(value.split())
        if not collapsed:
            raise ValueError("Title cannot be empty")
        return collapsed

    @model_validator(mode="after")
    def require_a_change(self) -> "UpdateThreadRequest":
        if self.title is None and self.pinned is None:
            raise ValueError("Provide a title or a pinned value")
        return self


ChatMode = Literal["auto", "chat", "documents", "data", "tools"]
MAX_SCOPED_DOCUMENTS = 200


class Citation(BaseModel):
    n: int
    document_id: str
    filename: str
    page: int | None = None
    snippet: str
    chunk_id: int
    score: float


SqlValue = int | float | str | None


class SqlTableRef(BaseModel):
    table_name: str
    document_id: str
    label: str


class SqlResultExtra(BaseModel):
    kind: Literal["sql"] = "sql"
    sql: str
    explanation: str = ""
    columns: list[str] = Field(default_factory=list)
    rows: list[list[SqlValue]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    tables_used: list[SqlTableRef] = Field(default_factory=list)
    elapsed_ms: int | None = None
    error: str | None = None


ChartKind = Literal["bar", "line", "pie"]


class ChartPoint(BaseModel):
    label: str
    value: float


class ChartResult(BaseModel):
    type: Literal["chart"] = "chart"
    kind: ChartKind
    title: str
    x_label: str
    y_label: str
    data: list[ChartPoint] = Field(default_factory=list)


class WebLink(BaseModel):
    title: str
    url: str


class ToolResultExtra(BaseModel):
    kind: Literal["tool"] = "tool"
    tool: str
    chart: ChartResult | None = None
    links: list[WebLink] = Field(default_factory=list)


MessageFeedback = Literal["up", "down"]


class MessageResponse(BaseModel):
    id: str
    role: Literal["user", "assistant", "system"]
    content: str
    citations: list[Citation] = Field(default_factory=list)
    extra: SqlResultExtra | None = None
    tool: ToolResultExtra | None = None
    feedback: MessageFeedback | None = None
    created_at: datetime


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: MessageFeedback | None


class FeedbackResponse(BaseModel):
    message_id: str
    feedback: MessageFeedback | None


class MessageListResponse(BaseModel):
    messages: list[MessageResponse]


class RegenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ChatMode = "auto"
    document_ids: list[str] | None = Field(default=None, max_length=MAX_SCOPED_DOCUMENTS)


class ChatRequest(BaseModel):
    content: str = Field(min_length=1)
    mode: ChatMode = "auto"
    document_ids: list[str] | None = Field(default=None, max_length=MAX_SCOPED_DOCUMENTS)

    @field_validator("content")
    @classmethod
    def reject_blank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message cannot be empty")
        return value
