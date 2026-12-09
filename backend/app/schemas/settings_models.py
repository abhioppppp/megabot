from typing import Literal

from pydantic import BaseModel

ModelTier = Literal["router", "answer", "embedding"]
CircuitStatus = Literal["unused", "closed", "open", "half_open"]


class ModelStatus(BaseModel):
    model: str
    position: int
    circuit: CircuitStatus
    consecutive_failures: int
    retry_in_seconds: float | None


class ModelTierStatus(BaseModel):
    tier: ModelTier
    label: str
    models: list[ModelStatus]


class ModelsResponse(BaseModel):
    tiers: list[ModelTierStatus]
    failure_threshold: int
    reset_seconds: float
    embedding_dim: int
