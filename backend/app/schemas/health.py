from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    api: Literal["ok"]
    db: Literal["ok", "error"]
    vector: Literal["ok", "error"]
    fts5: Literal["ok", "error"]
