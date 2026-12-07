from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.critic import CriticVerdict
from app.agents.graph.builder import compile_graph
from app.agents.planner.schema import Plan
from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine
from app.llm.errors import AllModelsFailed
from tests.conftest import build_test_settings
from tests.test_graph import (
    FakeRetrieval,
    GraphHarness,
    ScriptedAnswers,
    ScriptedStructured,
    add_prose_document,
)
from tests.test_sql_agent import GOOD_SQL, ScriptedPlanner, plan_reply, seed_data

EMPTY_SQL = "SELECT region, SUM(revenue) AS total FROM ds_alice_sales WHERE region = 'Atlantis' GROUP BY region"
NULL_SQL = "SELECT SUM(revenue) AS total FROM ds_alice_sales WHERE region = 'Atlantis'"
UNSUPPORTED = CriticVerdict(grounded=False, unsupported_claims=["Ada founded the company in 1990."])


def critic_settings(tmp_path: Path, **flags: Any) -> Settings:
    settings = build_test_settings(tmp_path / "data", **flags)
    upgrade_database(settings)
    seed_data(settings)
    add_prose_document(settings)
    return settings


async def graph_harness(settings: Settings) -> AsyncIterator[GraphHarness]:
    engine = build_engine(settings.app_db_path)
    try:
        yield GraphHarness(
            settings=settings,
            engine=engine,
            structured=ScriptedStructured(),
            answers=ScriptedAnswers(),
            sql=ScriptedPlanner(),
            retrieval=FakeRetrieval(),
            graph=compile_graph(InMemorySaver()),
        )
    finally:
        await engine.dispose()


@pytest.fixture
async def critic(tmp_path: Path) -> AsyncIterator[GraphHarness]:
    async for harness in graph_harness(critic_settings(tmp_path, critic_enabled=True)):
        yield harness


@pytest.fixture
async def deeper_critic(tmp_path: Path) -> AsyncIterator[GraphHarness]:
    settings = critic_settings(tmp_path, critic_enabled=True, critic_retry_strategy="deeper_retrieval")
    async for harness in graph_harness(settings):
        yield harness


@pytest.fixture
async def twice_critic(tmp_path: Path) -> AsyncIterator[GraphHarness]:
    async for harness in graph_harness(critic_settings(tmp_path, critic_enabled=True, critic_max_retries=2)):
        yield harness


@pytest.fixture
async def no_critic(tmp_path: Path) -> AsyncIterator[GraphHarness]:
    async for harness in graph_harness(critic_settings(tmp_path)):
        yield harness


def trace_ends(harness: GraphHarness, node: str) -> list[dict[str, Any]]:
    return [
        payload["data"]
        for kind, payload in harness.emitter.events
        if kind == "trace" and payload["node"] == node and payload["status"] == "end"
    ]


def resets(harness: GraphHarness) -> list[dict[str, Any]]:
    return [payload for kind, payload in harness.emitter.events if kind == "answer_reset"]


async def test_a_grounded_answer_is_checked_once_and_kept(critic: GraphHarness) -> None:
    critic.structured.replies = [Plan(route="rag"), CriticVerdict(grounded=True)]

    _, context = await critic.turn("Who runs the North region?")

    assert critic.structured.schemas == ["Plan", "CriticVerdict"]
    assert len(critic.answers.prompts) == 1
    assert trace_ends(critic, "critic_verdict")[0]["grounded"] is True
    assert not trace_ends(critic, "critic_retry") and not resets(critic)
    assert context.output.critic_grounded is True
    assert "The North region is run by presidents Ada and Grace." in critic.structured.prompts[1][1]["content"]


async def test_the_critic_retries_at_most_once_with_a_stricter_prompt(critic: GraphHarness) -> None:
    critic.structured.replies = [Plan(route="rag"), UNSUPPORTED]
    critic.answers.reply = "Ada runs the North region [1]."

    _, context = await critic.turn("Who runs the North region?")

    assert critic.structured.schemas == ["Plan", "CriticVerdict"]
    assert len(critic.answers.prompts) == 2
    assert "Ada founded the company in 1990." in critic.answers.prompts[1][0]["content"]
    assert len(trace_ends(critic, "critic_retry")) == 1
    assert resets(critic) == [{"reason": "critic_retry"}]
    assert context.output.text() == "Ada runs the North region [1]."
    assert context.output.critic_grounded is False


async def test_max_retries_bounds_the_number_of_critic_rounds(twice_critic: GraphHarness) -> None:
    twice_critic.structured.replies = [Plan(route="rag"), UNSUPPORTED, UNSUPPORTED]

    await twice_critic.turn("Who runs the North region?")

    assert twice_critic.structured.schemas == ["Plan", "CriticVerdict", "CriticVerdict"]
    assert len(twice_critic.answers.prompts) == 3
    assert len(trace_ends(twice_critic, "critic_retry")) == 2


async def test_deeper_retrieval_searches_again_before_regenerating(deeper_critic: GraphHarness) -> None:
    deeper_critic.structured.replies = [Plan(route="rag"), UNSUPPORTED]

    await deeper_critic.turn("Who runs the North region?")

    assert len(deeper_critic.retrieval.searches) == 2
    assert len(deeper_critic.answers.prompts) == 2
    assert trace_ends(deeper_critic, "critic_retry")[0]["sources"] == 1


async def test_a_failing_critic_call_keeps_the_answer(critic: GraphHarness) -> None:
    critic.structured.replies = [Plan(route="rag"), AllModelsFailed([])]

    _, context = await critic.turn("Who runs the North region?")

    assert len(critic.answers.prompts) == 1
    assert "skipped" in trace_ends(critic, "critic_verdict")[0]
    assert context.output.critic_grounded is None


async def test_with_the_critic_off_no_check_runs(no_critic: GraphHarness) -> None:
    no_critic.structured.replies = [Plan(route="rag")]

    await no_critic.turn("Who runs the North region?")

    assert no_critic.structured.schemas == ["Plan"]
    assert not trace_ends(no_critic, "critic_verdict")


async def test_an_empty_sql_result_is_repaired_once(critic: GraphHarness) -> None:
    critic.structured.replies = [Plan(route="sql")]
    critic.sql.replies = [plan_reply(EMPTY_SQL), plan_reply(GOOD_SQL)]

    _, context = await critic.turn("Revenue for Atlantis?")

    assert len(critic.sql.calls) == 2
    verdict = trace_ends(critic, "critic_verdict")[0]
    assert verdict["grounded"] is False and "no rows" in verdict["problem"]
    assert "no rows" in critic.sql.calls[1][-1]["content"]
    assert context.output.extra is not None and context.output.extra.rows == [["North", 150.0], ["South", 80.5]]


async def test_an_all_null_result_that_stays_empty_keeps_the_original_query(critic: GraphHarness) -> None:
    critic.structured.replies = [Plan(route="sql")]
    critic.sql.replies = [plan_reply(NULL_SQL), plan_reply(EMPTY_SQL)]

    _, context = await critic.turn("Total revenue?")

    assert len(critic.sql.calls) == 2
    assert "null" in trace_ends(critic, "critic_verdict")[0]["problem"]
    assert trace_ends(critic, "critic_retry")[0]["kept_original"] is True
    assert context.output.extra is not None and context.output.extra.sql.startswith(NULL_SQL)


async def test_an_empty_sql_result_is_not_retried_with_the_critic_off(no_critic: GraphHarness) -> None:
    no_critic.structured.replies = [Plan(route="sql")]
    no_critic.sql.replies = [plan_reply(EMPTY_SQL)]

    await no_critic.turn("Revenue for Atlantis?")

    assert len(no_critic.sql.calls) == 1
    assert not trace_ends(no_critic, "critic_verdict")
