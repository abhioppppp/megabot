import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import OPENROUTER_BASE_URL, Settings
from app.db.migrations import upgrade_database
from app.db.session import build_engine, build_session_factory
from app.llm.services import LLMServices, build_llm_services

CHAT_URL = f"{OPENROUTER_BASE_URL}/chat/completions"
EMBEDDINGS_URL = f"{OPENROUTER_BASE_URL}/embeddings"
FIXED_UTC_NOW = datetime(2026, 12, 3, 15, 30, tzinfo=UTC)


@dataclass
class FakeClock:
    now: float = 1000.0
    sleeps: list[float] = field(default_factory=list)

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass
class LLMTestEnvironment:
    services: LLMServices
    clock: FakeClock
    settings: Settings


@asynccontextmanager
async def llm_environment(
    settings: Settings, utc_now: Callable[[], datetime] = lambda: FIXED_UTC_NOW
) -> AsyncIterator[LLMTestEnvironment]:
    upgrade_database(settings)
    engine = build_engine(settings.app_db_path)
    clock = FakeClock()
    http_client = httpx.AsyncClient(base_url=f"{OPENROUTER_BASE_URL}/")
    services = build_llm_services(
        settings,
        engine,
        build_session_factory(engine),
        http_client=http_client,
        clock=clock,
        sleep=clock.sleep,
        utc_clock=utc_now,
    )
    try:
        yield LLMTestEnvironment(services, clock, settings)
    finally:
        await services.close()
        await engine.dispose()


def request_model(request: httpx.Request) -> str:
    return str(json.loads(request.content)["model"])


def request_body(request: httpx.Request) -> dict[str, Any]:
    body = json.loads(request.content)
    assert isinstance(body, dict)
    return body


def chat_reply(text: str, model: str, prompt_tokens: int = 11, completion_tokens: int = 7) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        },
    )


def error_reply(status_code: int, message: str = "upstream error", headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(
        status_code, json={"error": {"code": status_code, "message": message}}, headers=headers
    )


def sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def sse_delta(text: str, model: str) -> str:
    return sse_event({"model": model, "choices": [{"delta": {"content": text}, "finish_reason": None}]})


def sse_finish(model: str) -> str:
    return sse_event(
        {
            "model": model,
            "choices": [{"delta": {}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 3},
        }
    )


def sse_response(*events: str) -> httpx.Response:
    return httpx.Response(
        200,
        headers={"Content-Type": "text/event-stream"},
        content="".join(events).encode("utf-8"),
    )


def embedding_reply(vectors: list[list[float]], shuffle: bool = False) -> httpx.Response:
    items = [{"object": "embedding", "index": index, "embedding": vector} for index, vector in enumerate(vectors)]
    if shuffle:
        items.reverse()
    return httpx.Response(200, json={"data": items, "usage": {"prompt_tokens": 3 * len(vectors)}})


class UnexpectedStructuredCall:
    async def generate_structured(self, schema: object, messages: object, tier: object) -> object:
        raise AssertionError("This test must not call the planner")
