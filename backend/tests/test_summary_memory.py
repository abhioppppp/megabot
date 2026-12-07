import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.api.dependencies import get_sql_planner
from app.core.config import Settings
from app.services.summary_memory import SUMMARY_HEADER, should_summarize
from tests.conftest import build_test_settings
from tests.test_answer_cache import CacheHarness, cache_harness, trace_ends
from tests.test_sql_agent import ScriptedPlanner

FIRST_SUMMARY = "The user is comparing SQLite and Postgres for a hobby project."
SECOND_SUMMARY = "The user picked SQLite and asked about WAL mode."


def summary_triggers(settings: Settings, final_total: int) -> list[int]:
    summarized = 0
    triggered: list[int] = []
    for total in range(1, final_total + 1):
        if should_summarize(total, summarized, settings):
            triggered.append(total)
            summarized = total - settings.summary_keep_recent
    return triggered


def test_summaries_trigger_after_every_n_messages(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", summary_every=10, summary_keep_recent=4)

    assert summary_triggers(settings, 45) == [10, 20, 30, 40]


def test_summaries_follow_the_configured_interval(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", summary_every=4, summary_keep_recent=2)

    assert summary_triggers(settings, 13) == [4, 8, 12]


@pytest.fixture
async def summarizing(tmp_path: Path) -> AsyncIterator[tuple[CacheHarness, ScriptedPlanner]]:
    planner = ScriptedPlanner(replies=[FIRST_SUMMARY, SECOND_SUMMARY])
    async for harness in cache_harness(tmp_path, summary_memory=True, summary_every=4, summary_keep_recent=2):
        harness.client.app.dependency_overrides[get_sql_planner] = lambda: planner
        yield harness, planner


def thread_summary(settings: Settings, thread_id: str) -> tuple[str | None, int]:
    with sqlite3.connect(settings.app_db_path) as connection:
        row = connection.execute("SELECT summary, summarized_count FROM threads WHERE id = ?", (thread_id,)).fetchone()
    return row[0], int(row[1])


def test_summary_memory_runs_at_the_right_count_and_feeds_later_turns(
    summarizing: tuple[CacheHarness, ScriptedPlanner],
) -> None:
    harness, planner = summarizing
    thread_id = harness.new_thread(harness.alice)

    harness.ask("SQLite or Postgres for a hobby app?", thread_id=thread_id)
    assert planner.calls == []
    second = harness.ask("Which one is simpler to back up?", thread_id=thread_id)
    assert len(planner.calls) == 1
    assert trace_ends(second, "summary_memory")[0]["summarized_until"] == 2
    assert thread_summary(harness.settings, thread_id) == (FIRST_SUMMARY, 2)

    harness.ask("Tell me about WAL mode", thread_id=thread_id)
    later_prompt = harness.gateway.prompts[2]
    assert later_prompt[1] == {"role": "system", "content": f"{SUMMARY_HEADER}\n{FIRST_SUMMARY}"}
    contents = [message["content"] for message in later_prompt]
    assert "SQLite or Postgres for a hobby app?" not in contents
    assert "Which one is simpler to back up?" in contents
    assert len(planner.calls) == 1

    harness.ask("Does WAL help readers?", thread_id=thread_id)
    assert len(planner.calls) == 2
    assert FIRST_SUMMARY in planner.calls[1][1]["content"]
    assert thread_summary(harness.settings, thread_id) == (SECOND_SUMMARY, 6)


@pytest.fixture
async def plain(tmp_path: Path) -> AsyncIterator[tuple[CacheHarness, ScriptedPlanner]]:
    planner = ScriptedPlanner()
    async for harness in cache_harness(tmp_path, summary_every=4, summary_keep_recent=2):
        harness.client.app.dependency_overrides[get_sql_planner] = lambda: planner
        yield harness, planner


def test_summary_memory_off_never_summarizes(plain: tuple[CacheHarness, ScriptedPlanner]) -> None:
    harness, planner = plain
    thread_id = harness.new_thread(harness.alice)

    for question in ("One", "Two", "Three", "Four"):
        harness.ask(question, thread_id=thread_id)

    assert planner.calls == []
    assert thread_summary(harness.settings, thread_id) == (None, 0)
    assert [message["content"] for message in harness.gateway.prompts[3][1:]] == [
        "One", "Hello there!", "Two", "Hello there!", "Three", "Hello there!", "Four"
    ]
