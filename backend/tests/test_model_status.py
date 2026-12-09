from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.core.config import Settings
from app.llm.circuit_breaker import CircuitBreakerRegistry
from app.services.model_status import models_overview
from tests.conftest import build_test_settings
from tests.test_answer_cache import CacheHarness, cache_harness


class ManualClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return build_test_settings(tmp_path / "data", circuit_failure_threshold=2, circuit_reset_seconds=30.0)


def statuses(settings: Settings, breakers: CircuitBreakerRegistry) -> dict[str, tuple[str, int, float | None]]:
    overview = models_overview(settings, breakers)
    return {
        model.model: (model.circuit, model.consecutive_failures, model.retry_in_seconds)
        for tier in overview.tiers
        for model in tier.models
    }


def test_models_are_listed_per_tier_in_fallback_order(settings: Settings) -> None:
    overview = models_overview(settings, CircuitBreakerRegistry(2, 30.0))

    assert [(tier.tier, [model.model for model in tier.models]) for tier in overview.tiers] == [
        ("router", ["test/router-a:free", "test/router-b:free"]),
        ("answer", ["test/answer-a:free", "test/answer-b:free"]),
        ("embedding", ["test/embedding-model:free"]),
    ]
    assert [model.position for model in overview.tiers[0].models] == [1, 2]
    assert (overview.failure_threshold, overview.reset_seconds) == (2, 30.0)


def test_status_follows_each_circuit_breaker(settings: Settings) -> None:
    clock = ManualClock()
    breakers = CircuitBreakerRegistry(2, 30.0, clock)
    breakers.for_model("test/router-a:free").record_failure()
    breakers.for_model("test/router-a:free").record_failure()
    breakers.for_model("test/answer-a:free").record_failure()
    breakers.for_model("test/answer-b:free").record_success()
    clock.now += 10

    status = statuses(settings, breakers)

    assert status["test/router-a:free"] == ("open", 2, 20.0)
    assert status["test/router-b:free"] == ("unused", 0, None)
    assert status["test/answer-a:free"] == ("closed", 1, None)
    assert status["test/answer-b:free"] == ("closed", 0, None)

    clock.now += 25
    assert statuses(settings, breakers)["test/router-a:free"] == ("half_open", 2, None)


def test_reading_the_status_does_not_create_breakers(settings: Settings) -> None:
    breakers = CircuitBreakerRegistry(2, 30.0)
    models_overview(settings, breakers)
    assert breakers.peek("test/router-a:free") is None


@pytest.fixture
async def harness(tmp_path: Path) -> AsyncIterator[CacheHarness]:
    async for running in cache_harness(tmp_path):
        yield running


def test_models_endpoint_reports_live_breakers_and_needs_sign_in(harness: CacheHarness) -> None:
    assert harness.client.get("/settings/models").status_code == 401
    breakers = harness.client.app.state.llm_services.breakers  # type: ignore[attr-defined]
    for _ in range(3):
        breakers.for_model("test/answer-a:free").record_failure()

    response = harness.client.get("/settings/models", headers=harness.alice)

    assert response.status_code == 200
    body = response.json()
    answer = next(tier for tier in body["tiers"] if tier["tier"] == "answer")
    assert answer["label"] == "Answers"
    assert answer["models"][0]["circuit"] == "open"
    assert answer["models"][0]["retry_in_seconds"] > 0
    assert answer["models"][1]["circuit"] == "unused"
