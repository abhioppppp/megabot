from datetime import datetime

from pydantic import BaseModel


class QuotaResponse(BaseModel):
    used: int
    limit: int
    remaining: int
    resets_at: datetime
