from datetime import datetime
from typing import Any

from pydantic import BaseModel


class StoredTraceEvent(BaseModel):
    seq: int
    type: str
    payload: dict[str, Any]
    created_at: datetime


class TraceListResponse(BaseModel):
    run_id: str
    message_id: str
    events: list[StoredTraceEvent]
