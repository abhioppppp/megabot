from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def normalize_email(email: str) -> str:
    return email.strip().lower()


class GoogleLoginRequest(BaseModel):
    credential: str = Field(min_length=1)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str | None
    avatar_url: str | None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserResponse
