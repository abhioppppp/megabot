from typing import Literal

from pydantic import BaseModel, Field

IntegrationState = Literal["connected", "failed", "disabled"]


class IntegrationStatus(BaseModel):
    name: str
    label: str
    state: IntegrationState
    detail: str | None = None
    tools: list[str] = Field(default_factory=list)
    account: str | None = None


class IntegrationsResponse(BaseModel):
    tools: list[str]
    integrations: list[IntegrationStatus]
