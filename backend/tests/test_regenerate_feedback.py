from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from tests.test_answer_cache import (
    CacheHarness,
    cache_harness,
    saved_message,
    streamed_text,
    trace_ends,
)
from tests.test_chat import parse_sse

QUESTION = "What is SQLite?"


@pytest.fixture
async def chat(tmp_path: Path) -> AsyncIterator[CacheHarness]:
    async for harness in cache_harness(tmp_path, cache_enabled=True):
        yield harness


def regenerate(harness: CacheHarness, thread_id: str, headers: dict[str, str] | None = None) -> Any:
    return harness.client.post(
        f"/threads/{thread_id}/regenerate", json={"mode": "chat"}, headers=headers or harness.alice
    )


def messages(harness: CacheHarness, thread_id: str) -> list[dict[str, Any]]:
    response = harness.client.get(f"/threads/{thread_id}/messages", headers=harness.alice)
    return list(response.json()["messages"])


def rate(harness: CacheHarness, thread_id: str, message_id: str, value: str | None, headers: dict[str, str] | None = None) -> Any:
    return harness.client.put(
        f"/threads/{thread_id}/messages/{message_id}/feedback", json={"value": value}, headers=headers or harness.alice
    )


def stored_trace_nodes(harness: CacheHarness, thread_id: str, message_id: str) -> list[str]:
    response = harness.client.get(f"/threads/{thread_id}/traces", params={"message_id": message_id}, headers=harness.alice)
    return [event["payload"]["node"] for event in response.json()["events"] if event["payload"].get("status") == "end"]


def test_regenerate_replaces_the_last_reply_without_a_second_question(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.ask(QUESTION, thread_id=thread_id)
    first_reply = messages(chat, thread_id)[-1]
    chat.gateway.tokens = ["A ", "fresh ", "answer."]

    response = regenerate(chat, thread_id)

    assert response.status_code == 200
    events = parse_sse(response.text)
    assert streamed_text(events) == "A fresh answer."
    stored = messages(chat, thread_id)
    assert [message["role"] for message in stored] == ["user", "assistant"]
    assert stored[0]["content"] == QUESTION
    assert stored[1]["content"] == "A fresh answer."
    assert stored[1]["id"] != first_reply["id"]
    assert saved_message(events)["message_id"] == stored[1]["id"]


def test_regenerate_skips_the_cache_and_stores_the_new_answer(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.ask(QUESTION, thread_id=thread_id)
    chat.gateway.tokens = ["Second ", "try."]

    events = parse_sse(regenerate(chat, thread_id).text)
    repeat = chat.ask(QUESTION)

    assert len(chat.gateway.prompts) == 2
    miss = trace_ends(events, "cache_miss")
    assert miss and miss[0]["bypassed"] is True
    assert trace_ends(repeat, "cache_hit")
    assert streamed_text(repeat) == "Second try."


def test_regenerate_keeps_only_the_new_runs_trace(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.ask(QUESTION, thread_id=thread_id)
    regenerate(chat, thread_id)

    reply_id = messages(chat, thread_id)[-1]["id"]
    nodes = stored_trace_nodes(chat, thread_id, reply_id)

    assert nodes.count("run_summary") == 1
    assert nodes.count("cache_miss") == 1


def test_regenerate_answers_a_question_whose_reply_failed(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.gateway.error = RuntimeError("boom")
    chat.ask(QUESTION, thread_id=thread_id)
    assert [message["role"] for message in messages(chat, thread_id)] == ["user"]
    chat.gateway.error = None

    response = regenerate(chat, thread_id)

    assert response.status_code == 200
    assert [message["role"] for message in messages(chat, thread_id)] == ["user", "assistant"]


def test_regenerate_needs_a_question(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)

    response = regenerate(chat, thread_id)

    assert response.status_code == 409
    assert chat.gateway.prompts == []


def test_regenerate_is_scoped_to_the_owner(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.ask(QUESTION, thread_id=thread_id)

    response = regenerate(chat, thread_id, headers=chat.bob)

    assert response.status_code == 404
    assert len(messages(chat, thread_id)) == 2


def test_feedback_is_stored_changed_and_cleared(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.ask(QUESTION, thread_id=thread_id)
    reply_id = messages(chat, thread_id)[-1]["id"]

    up = rate(chat, thread_id, reply_id, "up")
    assert up.status_code == 200
    assert up.json() == {"message_id": reply_id, "feedback": "up"}
    assert messages(chat, thread_id)[-1]["feedback"] == "up"

    rate(chat, thread_id, reply_id, None)
    assert messages(chat, thread_id)[-1]["feedback"] is None


def test_thumbs_down_drops_the_answer_from_the_cache(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.ask(QUESTION, thread_id=thread_id)
    reply_id = messages(chat, thread_id)[-1]["id"]

    rate(chat, thread_id, reply_id, "down")
    repeat = chat.ask(QUESTION)

    assert trace_ends(repeat, "cache_miss") and not trace_ends(repeat, "cache_hit")
    assert len(chat.gateway.prompts) == 2


def test_feedback_rejects_user_messages_bad_values_and_strangers(chat: CacheHarness) -> None:
    thread_id = chat.new_thread(chat.alice)
    chat.ask(QUESTION, thread_id=thread_id)
    question_id, reply_id = (message["id"] for message in messages(chat, thread_id))

    assert rate(chat, thread_id, question_id, "up").status_code == 422
    assert rate(chat, thread_id, reply_id, "meh").status_code == 422
    assert rate(chat, thread_id, reply_id, "up", headers=chat.bob).status_code == 404
    assert rate(chat, thread_id, "missing", "up").status_code == 404
    assert messages(chat, thread_id)[-1]["feedback"] is None
