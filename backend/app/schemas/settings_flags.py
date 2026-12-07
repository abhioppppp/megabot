from typing import Literal

from pydantic import BaseModel

FlagGroup = Literal["quality", "safety", "memory", "retrieval", "ingestion", "tools"]
FlagValue = bool | int | float | str


class FeatureFlag(BaseModel):
    name: str
    value: FlagValue
    group: FlagGroup
    description: str


class FeatureFlagsResponse(BaseModel):
    flags: list[FeatureFlag]
