import json
import sqlite3
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_chat_gateway, get_structured_gateway
from app.core.config import Settings
from app.core.security import create_access_token
from app.db.session import build_engine, build_session_factory
from app.llm.errors import QuotaExceeded
from app.llm.types import ChatMessage, Tier
from app.main import create_app
from app.models import User
from tests.llm_fakes import UnexpectedStructuredCall

QUOTA_RESET = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)


@dataclass
class FakeGateway:
    tokens: list[str] = field(default_factory=lambda: ["Hel", "lo", " there", "!"])
    error: Exception | None = None
    prompts: list[list[ChatMessage]] = field(default_factory=list)
    tiers: list[Tier] = field(default_factory=list)

    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> AsyncIterator[str]:
        self.prompts.append(list(messages))
        self.tiers.append(tier)
        return self._deltas()

    async def _deltas(self) -> AsyncIterator[str]:
        if self.error is not None:
            raise self.error
        for token in self.tokens:
            yield token


@dataclass
class ChatHarness:
    client: TestClient
    app: FastAPI
    gateway: FakeGateway
    settings: Settings
    alice: dict[str, str]
    bob: dict[str, str]


async def insert_user(settings: Settings, email: str) -> str:
    engine = build_engine(settings.app_db_path)
    try:
        async with build_session_factory(engine)() as session:
            user = User(email=email)
            session.add(user)
            await session.commit()
            return user.id
    finally:
        await engine.dispose()


def bearer_for(user_id: str, settings: Settings) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id, settings)}"}


@pytest.fixture
async def harness(migrated_settings: Settings) -> AsyncIterator[ChatHarness]:
    alice_id = await insert_user(migrated_settings, "alice@example.com")
    bob_id = await insert_user(migrated_settings, "bob@example.com")
    gateway = FakeGateway()
    app = create_app(migrated_settings)
    app.dependency_overrides[get_chat_gateway] = lambda: gateway
    app.dependency_overrides[get_structured_gateway] = UnexpectedStructuredCall
    with TestClient(app) as client:
        yield ChatHarness(
            client=client,
            app=app,
            gateway=gateway,
            settings=migrated_settings,
            alice=bearer_for(alice_id, migrated_settings),
            bob=bearer_for(bob_id, migrated_settings),
        )


def parse_sse(body: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in body.split("\n\n"):
        data_lines = [line[len("data:") :].strip() for line in block.splitlines() if line.startswith("data:")]
        if data_lines:
            events.append(json.loads("\n".join(data_lines)))
    return events


def new_thread(harness: ChatHarness, headers: dict[str, str]) -> str:
    response = harness.client.post("/threads", json={}, headers=headers)
    assert response.status_code == 201
    return str(response.json()["id"])


def send_chat(harness: ChatHarness, thread_id: str, content: str, headers: dict[str, str]) -> Iterator[dict[str, Any]]:
    response = harness.client.post(
        f"/threads/{thread_id}/chat", json={"content": content, "mode": "chat"}, headers=headers
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return iter(parse_sse(response.text))


def stored_trace_events(settings: Settings, thread_id: str) -> list[tuple[int, str, str | None]]:
    with sqlite3.connect(settings.app_db_path) as connection:
        rows = connection.execute(
            "SELECT seq, type, message_id FROM trace_events WHERE thread_id = ? ORDER BY seq",
            (thread_id,),
        ).fetchall()
    return [(int(seq), str(event_type), message_id) for seq, event_type, message_id in rows]


def without_trace(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event for event in events if event["type"] != "trace"]


def run_summaries(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        event["payload"]["data"]
        for event in events
        if event["type"] == "trace" and event["payload"]["node"] == "run_summary"
    ]


def test_chat_streams_ordered_tokens_then_done(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    all_events = list(send_chat(harness, thread_id, "Say hello", harness.alice))
    events = without_trace(all_events)

    assert [event["type"] for event in events] == ["token"] * 4 + ["message_saved", "done"]
    assert [event["seq"] for event in all_events] == list(range(1, len(all_events) + 1))
    assert "".join(event["payload"]["text"] for event in events[:4]) == "Hello there!"
    assert events[-1]["payload"] == {}
    assert harness.gateway.tiers == ["answer"]
    assert harness.gateway.prompts[0][0]["role"] == "system"
    assert harness.gateway.prompts[0][-1] == {"role": "user", "content": "Say hello"}
    [summary] = run_summaries(all_events)
    assert summary["status"] == "ok" and summary["route"] == "chat"
    offsets = [event["payload"]["at_ms"] for event in all_events if event["type"] == "trace"]
    assert offsets == sorted(offsets) and all(isinstance(offset, int) for offset in offsets)
    assert all_events[-2]["payload"]["node"] == "run_summary"


def test_chat_persists_both_messages_and_trace_events(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    events = list(send_chat(harness, thread_id, "Say hello", harness.alice))

    messages = harness.client.get(f"/threads/{thread_id}/messages", headers=harness.alice).json()["messages"]
    assert [(message["role"], message["content"]) for message in messages] == [
        ("user", "Say hello"),
        ("assistant", "Hello there!"),
    ]
    saved_event = next(event for event in events if event["type"] == "message_saved")
    assert saved_event["payload"]["message_id"] == messages[1]["id"]
    trace = stored_trace_events(harness.settings, thread_id)
    assert [(seq, event_type) for seq, event_type, _ in trace] == [
        (event["seq"], event["type"]) for event in events
    ]
    assert {message_id for _, _, message_id in trace} == {messages[0]["id"]}


def test_seq_continues_across_turns_and_history_is_sent(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)
    first = list(send_chat(harness, thread_id, "First question", harness.alice))

    second = list(send_chat(harness, thread_id, "Second question", harness.alice))

    assert second[0]["seq"] == first[-1]["seq"] + 1
    roles = [message["role"] for message in harness.gateway.prompts[1]]
    assert roles == ["system", "user", "assistant", "user"]


def test_history_is_limited_by_settings(harness: ChatHarness) -> None:
    harness.settings.chat_history_messages = 2
    thread_id = new_thread(harness, harness.alice)
    send_chat(harness, thread_id, "One", harness.alice)
    send_chat(harness, thread_id, "Two", harness.alice)

    prompt = harness.gateway.prompts[-1]

    assert [message["content"] for message in prompt[1:]] == ["Hello there!", "Two"]


def test_thread_title_is_first_fifty_characters_of_first_message(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)
    long_message = "Explain how\nthe planner picks an agent " + "x" * 80

    send_chat(harness, thread_id, long_message, harness.alice)
    send_chat(harness, thread_id, "A later message", harness.alice)

    threads = harness.client.get("/threads", headers=harness.alice).json()["threads"]
    assert threads[0]["title"] == " ".join(long_message.split())[:50]
    assert len(threads[0]["title"]) == 50


def test_quota_exceeded_becomes_error_event_with_reset_time(harness: ChatHarness) -> None:
    harness.gateway.error = QuotaExceeded(QUOTA_RESET)
    thread_id = new_thread(harness, harness.alice)

    events = without_trace(list(send_chat(harness, thread_id, "Hi", harness.alice)))

    assert [event["type"] for event in events] == ["error", "done"]
    payload = events[0]["payload"]
    assert payload["code"] == "quota_exceeded"
    assert datetime.fromisoformat(payload["reset_at"]) == QUOTA_RESET
    messages = harness.client.get(f"/threads/{thread_id}/messages", headers=harness.alice).json()["messages"]
    assert [message["role"] for message in messages] == ["user"]


def test_unexpected_failure_becomes_readable_error(harness: ChatHarness) -> None:
    harness.gateway.error = RuntimeError("boom")
    thread_id = new_thread(harness, harness.alice)

    all_events = list(send_chat(harness, thread_id, "Hi", harness.alice))
    events = without_trace(all_events)

    [summary] = run_summaries(all_events)
    assert summary["status"] == "error"
    assert events[0]["type"] == "error"
    assert events[0]["payload"]["code"] == "internal_error"
    assert "boom" not in events[0]["payload"]["message"]
    assert events[-1]["type"] == "done"


def test_threads_are_listed_newest_first_and_only_for_owner(harness: ChatHarness) -> None:
    older = new_thread(harness, harness.alice)
    newer = new_thread(harness, harness.alice)
    bobs = new_thread(harness, harness.bob)

    alice_threads = harness.client.get("/threads", headers=harness.alice).json()["threads"]
    bob_threads = harness.client.get("/threads", headers=harness.bob).json()["threads"]

    assert [thread["id"] for thread in alice_threads] == [newer, older]
    assert [thread["id"] for thread in bob_threads] == [bobs]


def test_user_cannot_read_or_write_another_users_thread(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)
    send_chat(harness, thread_id, "Private question", harness.alice)
    calls_before = len(harness.gateway.prompts)

    read = harness.client.get(f"/threads/{thread_id}/messages", headers=harness.bob)
    write = harness.client.post(f"/threads/{thread_id}/chat", json={"content": "Hijack"}, headers=harness.bob)
    remove = harness.client.delete(f"/threads/{thread_id}", headers=harness.bob)

    assert (read.status_code, write.status_code, remove.status_code) == (404, 404, 404)
    assert len(harness.gateway.prompts) == calls_before
    messages = harness.client.get(f"/threads/{thread_id}/messages", headers=harness.alice).json()["messages"]
    assert [message["content"] for message in messages] == ["Private question", "Hello there!"]


def test_delete_removes_thread_and_messages(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)
    send_chat(harness, thread_id, "Hi", harness.alice)

    response = harness.client.delete(f"/threads/{thread_id}", headers=harness.alice)

    assert response.status_code == 204
    assert harness.client.get(f"/threads/{thread_id}/messages", headers=harness.alice).status_code == 404
    with sqlite3.connect(harness.settings.app_db_path) as connection:
        remaining = connection.execute(
            "SELECT COUNT(*) FROM messages WHERE thread_id = ?", (thread_id,)
        ).fetchone()[0]
    assert remaining == 0


def test_chat_rejects_blank_and_oversized_messages(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)
    harness.settings.chat_max_input_chars = 10

    blank = harness.client.post(f"/threads/{thread_id}/chat", json={"content": "   "}, headers=harness.alice)
    too_long = harness.client.post(f"/threads/{thread_id}/chat", json={"content": "x" * 11}, headers=harness.alice)

    assert (blank.status_code, too_long.status_code) == (422, 422)
    assert harness.gateway.prompts == []


def test_endpoints_require_authentication(harness: ChatHarness) -> None:
    assert harness.client.get("/threads").status_code == 401
    assert harness.client.post("/threads", json={}).status_code == 401
