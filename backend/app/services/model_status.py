from app.core.config import Settings
from app.llm.circuit_breaker import CircuitBreakerRegistry, CircuitState
from app.schemas.settings_models import (
    CircuitStatus,
    ModelsResponse,
    ModelStatus,
    ModelTier,
    ModelTierStatus,
)

TIER_LABELS: dict[ModelTier, str] = {
    "router": "Planner and router",
    "answer": "Answers",
    "embedding": "Embeddings",
}

CIRCUIT_STATUS: dict[CircuitState, CircuitStatus] = {
    CircuitState.CLOSED: "closed",
    CircuitState.OPEN: "open",
    CircuitState.HALF_OPEN: "half_open",
}


def model_status(breakers: CircuitBreakerRegistry, model: str, position: int) -> ModelStatus:
    breaker = breakers.peek(model)
    if breaker is None:
        return ModelStatus(
            model=model, position=position, circuit="unused", consecutive_failures=0, retry_in_seconds=None
        )
    return ModelStatus(
        model=model,
        position=position,
        circuit=CIRCUIT_STATUS[breaker.state],
        consecutive_failures=breaker.consecutive_failures,
        retry_in_seconds=breaker.seconds_until_trial(),
    )


def tier_status(breakers: CircuitBreakerRegistry, tier: ModelTier, models: list[str]) -> ModelTierStatus:
    return ModelTierStatus(
        tier=tier,
        label=TIER_LABELS[tier],
        models=[model_status(breakers, model, index + 1) for index, model in enumerate(models)],
    )


def configured_tiers(settings: Settings) -> list[tuple[ModelTier, list[str]]]:
    embedding = [settings.embedding_model] if settings.embedding_model else []
    return [("router", settings.router_models), ("answer", settings.answer_models), ("embedding", embedding)]


def models_overview(settings: Settings, breakers: CircuitBreakerRegistry) -> ModelsResponse:
    return ModelsResponse(
        tiers=[tier_status(breakers, tier, models) for tier, models in configured_tiers(settings)],
        failure_threshold=settings.circuit_failure_threshold,
        reset_seconds=settings.circuit_reset_seconds,
        embedding_dim=settings.embedding_dim,
    )
