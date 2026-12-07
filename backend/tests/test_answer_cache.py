from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_chat_gateway, get_structured_gateway
from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.services.answer_cache import (
    AnswerCache,
    AnswerToStore,
    QueryEmbedding,
    cache_key,
    normalize_question,
)
from tests.conftest import build_test_settings
from tests.llm_fakes import UnexpectedStructuredCall
from tests.test_chat import FakeGateway, bearer_for, insert_user, parse_sse

QUESTION = "What is SQLite?"


@dataclass
class CacheHarness:
    client: TestClient
    gateway: FakeGateway
    settings: Settings
    alice: dict[str, str]
    bob: dict[str, str]
    alice_id: str

    def new_thread(self, headers: dict[str, str]) -> str:
        response = self.client.post("/threads", json={}, headers=headers)
        assert response.status_code == 201
        return str(response.json()["id"])

    def ask(self, content: str, headers: dict[str, str] | None = None, thread_id: str | None = None) -> list[dict[str, Any]]:
        headers = headers or self.alice
        thread = thread_id or self.new_thread(headers)
        response = self.client.post(f"/threads/{thread}/chat", json={"content": content, "mode": "chat"}, headers=headers)
        assert response.status_code == 200
        return parse_sse(response.text)

    def upload_text(self, filename: str, text: str) -> str:
        files = [("files", (filename, text.encode("utf-8"), "text/plain"))]
        response = self.client.post("/documents", files=files, headers=self.alice)
        assert response.status_code == 200
        result = response.json()["results"][0]
        assert result["outcome"] == "created"
        return str(result["document"]["id"])


def trace_ends(events: list[dict[str, Any]], node: str) -> list[dict[str, Any]]:
    return [
        event["payload"]["data"]
        for event in events
        if event["type"] == "trace" and event["payload"]["node"] == node and event["payload"]["status"] == "end"
    ]


def streamed_text(events: list[dict[str, Any]]) -> str:
    return "".join(event["payload"]["text"] for event in events if event["type"] == "token")


def saved_message(events: list[dict[str, Any]]) -> dict[str, Any]:
    return next(event["payload"] for event in events if event["type"] == "message_saved")


async def cache_harness(tmp_path: Path, **flags: Any) -> AsyncIterator[CacheHarness]:
    settings = build_test_settings(tmp_path / "data", **flags)
    upgrade_database(settings)
    alice_id = await insert_user(settings, "alice@example.com")
    bob_id = await insert_user(settings, "bob@example.com")
    gateway = FakeGateway()
    app = create_app(settings)
    app.dependency_overrides[get_chat_gateway] = lambda: gateway
    app.dependency_overrides[get_structured_gateway] = UnexpectedStructuredCall
    with TestClient(app) as client:
        yield CacheHarness(
            client, gateway, settings, bearer_for(alice_id, settings), bearer_for(bob_id, settings), alice_id
        )


@pytest.fixture
async def cached(tmp_path: Path) -> AsyncIterator[CacheHarness]:
    async for harness in cache_harness(tmp_path, cache_enabled=True):
        yield harness


@pytest.fixture
async def uncached(tmp_path: Path) -> AsyncIterator[CacheHarness]:
    async for harness in cache_harness(tmp_path):
        yield harness


def test_normalized_questions_share_one_key() -> None:
    assert normalize_question("  What   is SQLite?? ") == normalize_question("what is sqlite")
    assert cache_key("q", "user-a", "scope", "chat") != cache_key("q", "user-b", "scope", "chat")
    assert cache_key("q", "user-a", "scope", "chat") != cache_key("q", "user-a", "scope", "auto")


def test_a_repeated_question_is_answered_from_cache_with_zero_requests(cached: CacheHarness) -> None:
    first = cached.ask(QUESTION)
    second = cached.ask("  what is sqlite ")

    assert len(cached.gateway.prompts) == 1
    assert trace_ends(first, "cache_miss")
    hit = trace_ends(second, "cache_hit")
    assert hit and hit[0]["match"] == "exact" and hit[0]["cached_question"] == QUESTION
    assert streamed_text(second) == streamed_text(first) == "Hello there!"
    assert saved_message(second)["message_id"]
    summary = trace_ends(second, "run_summary")[0]
    assert summary["requests"] == 0 and summary["llm_calls"] == 0
    assert summary["route"] == "chat"


def test_cached_answers_are_not_shared_between_users(cached: CacheHarness) -> None:
    cached.ask(QUESTION)
    events = cached.ask(QUESTION, headers=cached.bob)

    assert len(cached.gateway.prompts) == 2
    assert trace_ends(events, "cache_miss") and not trace_ends(events, "cache_hit")


def test_a_reupload_invalidates_the_users_cached_answers(cached: CacheHarness) -> None:
    cached.ask(QUESTION)
    cached.upload_text("notes.txt", "SQLite keeps a whole database in one file.")
    events = cached.ask(QUESTION)

    assert len(cached.gateway.prompts) == 2
    assert trace_ends(events, "cache_miss")


def test_deleting_a_document_invalidates_the_users_cached_answers(cached: CacheHarness) -> None:
    document_id = cached.upload_text("notes.txt", "SQLite keeps a whole database in one file.")
    cached.ask(QUESTION)
    assert trace_ends(cached.ask(QUESTION), "cache_hit")

    assert cached.client.delete(f"/documents/{document_id}", headers=cached.alice).status_code == 204
    events = cached.ask(QUESTION)

    assert len(cached.gateway.prompts) == 2
    assert trace_ends(events, "cache_miss")


def test_a_follow_up_in_the_same_thread_is_not_stored(cached: CacheHarness) -> None:
    thread_id = cached.new_thread(cached.alice)
    cached.ask("Hello", thread_id=thread_id)
    cached.ask("Tell me more", thread_id=thread_id)
    events = cached.ask("Tell me more")

    assert len(cached.gateway.prompts) == 3
    assert trace_ends(events, "cache_miss")


def test_failed_answers_are_not_cached(cached: CacheHarness) -> None:
    cached.gateway.error = RuntimeError("model crashed")
    cached.ask(QUESTION)
    cached.gateway.error = None
    events = cached.ask(QUESTION)

    assert trace_ends(events, "cache_miss")
    assert streamed_text(events) == "Hello there!"


def test_with_the_cache_off_nothing_changes(uncached: CacheHarness) -> None:
    first = uncached.ask(QUESTION)
    uncached.ask(QUESTION)

    assert len(uncached.gateway.prompts) == 2
    assert not trace_ends(first, "cache_miss") and not trace_ends(first, "cache_hit")


async def test_semantic_lookup_matches_similar_embeddings_above_the_threshold(cached: CacheHarness) -> None:
    engine = build_engine(cached.settings.app_db_path)
    try:
        cache = AnswerCache(build_session_factory(engine))
        user_id = cached.alice_id
        scope = await cache.scope_for(user_id, "chat", "How big can a SQLite file get?", None)
        stored = AnswerToStore("How big can a SQLite file get?", "chat", "About 281 TB.", [], None, 1, QueryEmbedding([1.0, 0.0, 0.0], "embed-a"))
        await cache.store(scope, stored)
        other = await cache.scope_for(user_id, "chat", "What is the largest SQLite database size?", None)

        close = await cache.find_similar(other, QueryEmbedding([0.98, 0.15, 0.0], "embed-a"), 0.92)
        far = await cache.find_similar(other, QueryEmbedding([0.2, 0.98, 0.0], "embed-a"), 0.92)
        other_model = await cache.find_similar(other, QueryEmbedding([1.0, 0.0, 0.0], "embed-b"), 0.92)

        assert close is not None and close.kind == "semantic" and close.answer.answer == "About 281 TB."
        assert close.similarity is not None and close.similarity >= 0.92
        assert far is None
        assert other_model is None
    finally:
        await engine.dispose()

