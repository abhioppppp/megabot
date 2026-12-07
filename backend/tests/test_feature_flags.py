from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.services.feature_flags import FLAG_SPECS
from tests.test_answer_cache import CacheHarness, cache_harness

PHASE_FLAGS = {
    "CACHE_ENABLED": False,
    "SEMANTIC_CACHE": False,
    "SEMANTIC_CACHE_THRESHOLD": 0.92,
    "CRITIC_ENABLED": False,
    "CRITIC_MAX_RETRIES": 1,
    "CRITIC_RETRY_STRATEGY": "stricter_prompt",
    "OUTPUT_GUARD": False,
    "SUMMARY_MEMORY": False,
    "SUMMARY_EVERY": 10,
    "SUMMARY_KEEP_RECENT": 4,
}


@pytest.fixture
async def defaults(tmp_path: Path) -> AsyncIterator[CacheHarness]:
    async for harness in cache_harness(tmp_path):
        yield harness


@pytest.fixture
async def enabled(tmp_path: Path) -> AsyncIterator[CacheHarness]:
    async for harness in cache_harness(tmp_path, cache_enabled=True, critic_retry_strategy="deeper_retrieval"):
        yield harness


def flag_values(harness: CacheHarness) -> dict[str, object]:
    response = harness.client.get("/settings/flags", headers=harness.alice)
    assert response.status_code == 200
    return {flag["name"]: flag["value"] for flag in response.json()["flags"]}


def test_every_new_flag_is_listed_with_its_safe_default(defaults: CacheHarness) -> None:
    values = flag_values(defaults)

    assert {name: values[name] for name in PHASE_FLAGS} == PHASE_FLAGS
    assert len(values) == len(FLAG_SPECS)
    for name in ("RERANK_WITH_LLM", "GRADE_CHUNKS", "DESCRIBE_COLUMNS", "SQL_SUMMARIZE", "OCR_ENABLED"):
        assert name in values


def test_flags_show_the_running_values(enabled: CacheHarness) -> None:
    values = flag_values(enabled)

    assert values["CACHE_ENABLED"] is True
    assert values["CRITIC_RETRY_STRATEGY"] == "deeper_retrieval"


def test_flags_require_sign_in(defaults: CacheHarness) -> None:
    assert defaults.client.get("/settings/flags").status_code == 401
