from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
import respx

from app.llm.errors import AllModelsFailed
from app.llm.telemetry import LLMCallRecord, recording_calls
from app.llm.types import ChatMessage
from tests.conftest import build_test_settings
from tests.llm_fakes import (
    CHAT_URL,
    EMBEDDINGS_URL,
    chat_reply,
    embedding_reply,
    error_reply,
    llm_environment,
    request_body,
    request_model,
    sse_delta,
    sse_finish,
    sse_response,
)

ROUTER_A = "test/router-a:free"
ROUTER_B = "test/router-b:free"
ANSWER_A = "test/answer-a:free"
QUESTION: list[ChatMessage] = [{"role": "user", "content": "Hello?"}]
EMBEDDING_DIM = 8


@dataclass
class CollectingRecorder:
    records: list[LLMCallRecord] = field(default_factory=list)

    async def record_llm_call(self, record: LLMCallRecord) -> None:
        self.records.append(record)


def replies_in_order(*responses: httpx.Response) -> object:
    queue = list(responses)
    return lambda request: queue.pop(0)


async def test_retry_on_the_same_model_is_counted(tmp_path: Path) -> None:
    recorder = CollectingRecorder()
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock, recording_calls(recorder):
            respx.post(CHAT_URL).mock(
                side_effect=replies_in_order(error_reply(503, "overloaded"), chat_reply("ok", ROUTER_A))
            )
            await env.services.gateway.chat(QUESTION, "router")

    [record] = recorder.records
    assert record.kind == "chat" and record.tier == "router" and record.ok
    assert record.requests == 2 and record.retries == 1
    assert record.model == ROUTER_A and record.first_model == ROUTER_A and not record.fallback
    assert record.prompt_tokens == 11 and record.completion_tokens == 7


async def test_fallback_to_another_model_is_flagged(tmp_path: Path) -> None:
    recorder = CollectingRecorder()
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock, recording_calls(recorder):
            respx.post(CHAT_URL).mock(
                side_effect=lambda request: error_reply(429, "rate limited upstream")
                if request_model(request) == ROUTER_A
                else chat_reply("hi from b", ROUTER_B)
            )
            await env.services.gateway.chat(QUESTION, "router")

    [record] = recorder.records
    assert record.requests == 3 and record.retries == 2
    assert record.fallback and record.model == ROUTER_B and record.first_model == ROUTER_A


async def test_failed_call_is_reported_with_its_error(tmp_path: Path) -> None:
    recorder = CollectingRecorder()
    settings = build_test_settings(tmp_path / "data", llm_max_attempts_per_call=2)
    async with llm_environment(settings) as env:
        with respx.mock, recording_calls(recorder):
            respx.post(CHAT_URL).mock(return_value=error_reply(503, "overloaded"))
            with pytest.raises(AllModelsFailed):
                await env.services.gateway.chat(QUESTION, "router")

    [record] = recorder.records
    assert not record.ok and record.error is not None and "AllModelsFailed" in record.error
    assert record.requests == 2


async def test_stream_reports_one_call_after_it_closes(tmp_path: Path) -> None:
    recorder = CollectingRecorder()
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock, recording_calls(recorder):
            respx.post(CHAT_URL).mock(
                return_value=sse_response(
                    sse_delta("Hello", ANSWER_A), sse_finish(ANSWER_A), "data: [DONE]\n\n"
                )
            )
            text = "".join([delta async for delta in env.services.gateway.chat_stream(QUESTION, "answer")])

    assert text == "Hello"
    [record] = recorder.records
    assert record.kind == "stream" and record.tier == "answer" and record.ok
    assert record.requests == 1 and record.model == ANSWER_A


async def test_embedding_call_reports_cache_hits(tmp_path: Path) -> None:
    recorder = CollectingRecorder()
    settings = build_test_settings(tmp_path / "data", embedding_dim=EMBEDDING_DIM)
    vector = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    async with llm_environment(settings) as env:
        with respx.mock:
            respx.post(EMBEDDINGS_URL).mock(
                side_effect=lambda request: embedding_reply([vector for _ in request_body(request)["input"]])
            )
            await env.services.embeddings.embed_texts(["known"])
            with recording_calls(recorder):
                await env.services.embeddings.embed_texts(["known", "new one"])

    [record] = recorder.records
    assert record.kind == "embedding" and record.ok
    assert record.requests == 1 and record.cache_hits == 1 and record.prompt_tokens == 3


async def test_nothing_is_reported_without_a_recorder(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            respx.post(CHAT_URL).mock(return_value=chat_reply("ok", ROUTER_A))
            result = await env.services.gateway.chat(QUESTION, "router")

    assert result.text == "ok"
