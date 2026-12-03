import json
from collections import Counter
from pathlib import Path

import httpx
import pytest
import respx
from pydantic import BaseModel

from app.llm.circuit_breaker import CircuitBreaker, CircuitState
from app.llm.errors import (
    AllModelsFailed,
    LLMConfigurationError,
    LLMStreamInterrupted,
    QuotaExceeded,
    StructuredOutputError,
)
from app.llm.types import ChatMessage
from tests.conftest import build_test_settings
from tests.llm_fakes import (
    CHAT_URL,
    chat_reply,
    error_reply,
    llm_environment,
    request_body,
    request_model,
    sse_delta,
    sse_event,
    sse_finish,
    sse_response,
)

ROUTER_A = "test/router-a:free"
ROUTER_B = "test/router-b:free"
ANSWER_A = "test/answer-a:free"
ANSWER_B = "test/answer-b:free"
QUESTION: list[ChatMessage] = [{"role": "user", "content": "Hello?"}]


class CityFact(BaseModel):
    city: str
    population: int


def count_models(route: respx.Route) -> Counter[str]:
    return Counter(request_model(call.request) for call in route.calls)


async def test_falls_back_to_second_model_on_429(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(
                side_effect=lambda request: error_reply(429, "rate limited upstream")
                if request_model(request) == ROUTER_A
                else chat_reply("hi from b", ROUTER_B)
            )

            result = await env.services.gateway.chat(QUESTION, "router")

        assert result.text == "hi from b"
        assert result.model == ROUTER_B
        assert result.attempts == 3
        assert result.prompt_tokens == 11 and result.completion_tokens == 7
        assert count_models(route) == {ROUTER_A: 2, ROUTER_B: 1}
        assert (await env.services.quota.status()).used == 3


async def test_retry_after_header_sets_the_wait(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        replies = iter([error_reply(429, "slow down", {"Retry-After": "3"}), chat_reply("ok", ROUTER_A)])
        with respx.mock:
            respx.post(CHAT_URL).mock(side_effect=lambda request: next(replies))

            result = await env.services.gateway.chat(QUESTION, "router")

        assert result.model == ROUTER_A
        assert env.clock.sleeps == [3.0]


async def test_long_retry_after_moves_to_next_model_without_waiting(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(
                side_effect=lambda request: error_reply(429, "busy", {"Retry-After": "600"})
                if request_model(request) == ROUTER_A
                else chat_reply("ok", ROUTER_B)
            )

            result = await env.services.gateway.chat(QUESTION, "router")

        assert result.model == ROUTER_B
        assert env.clock.sleeps == []
        assert count_models(route) == {ROUTER_A: 1, ROUTER_B: 1}


async def test_total_attempts_are_capped_per_call(tmp_path: Path) -> None:
    models = ["test/m1:free", "test/m2:free", "test/m3:free"]
    settings = build_test_settings(tmp_path / "data", router_models=models, llm_max_attempts_per_call=4)
    async with llm_environment(settings) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(return_value=error_reply(503, "overloaded"))

            with pytest.raises(AllModelsFailed):
                await env.services.gateway.chat(QUESTION, "router")

        assert route.call_count == 4
        assert (await env.services.quota.status()).used == 4


async def test_invalid_api_key_stops_immediately(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(return_value=error_reply(401, "No auth credentials"))

            with pytest.raises(LLMConfigurationError):
                await env.services.gateway.chat(QUESTION, "router")

        assert route.call_count == 1


async def test_missing_api_key_sends_nothing(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", openrouter_api_key="")
    async with llm_environment(settings) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(return_value=chat_reply("unused", ROUTER_A))

            with pytest.raises(LLMConfigurationError, match="OPENROUTER_API_KEY"):
                await env.services.gateway.chat(QUESTION, "router")

        assert route.call_count == 0
        assert (await env.services.quota.status()).used == 0


async def test_openrouter_daily_limit_raises_quota_exceeded(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(
                return_value=error_reply(429, "Rate limit exceeded: free-models-per-day")
            )

            with pytest.raises(QuotaExceeded):
                await env.services.gateway.chat(QUESTION, "router")

        assert route.call_count == 1


async def test_circuit_breaker_skips_a_failing_model(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(
                side_effect=lambda request: error_reply(500, "boom")
                if request_model(request) == ROUTER_A
                else chat_reply("ok", ROUTER_B)
            )

            await env.services.gateway.chat(QUESTION, "router")
            await env.services.gateway.chat(QUESTION, "router")
            breaker = env.services.breakers.for_model(ROUTER_A)
            assert breaker.state is CircuitState.OPEN
            calls_before = count_models(route)[ROUTER_A]

            await env.services.gateway.chat(QUESTION, "router")
            assert count_models(route)[ROUTER_A] == calls_before

            env.clock.advance(61)
            assert breaker.state is CircuitState.HALF_OPEN
            await env.services.gateway.chat(QUESTION, "router")
            assert count_models(route)[ROUTER_A] == calls_before + 1
            assert breaker.state is CircuitState.OPEN


def test_circuit_breaker_opens_after_three_failures_and_recovers() -> None:
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=3, reset_seconds=60, clock=lambda: now[0])

    for _ in range(3):
        assert breaker.allows_request()
        breaker.record_failure()

    assert breaker.state is CircuitState.OPEN
    assert not breaker.allows_request()
    now[0] = 60.0
    assert breaker.allows_request()
    assert not breaker.allows_request()
    breaker.record_success()
    assert breaker.state is CircuitState.CLOSED
    assert breaker.allows_request()


async def test_structured_output_is_repaired_once(tmp_path: Path) -> None:
    capabilities = {ROUTER_A: {"supports_json_mode": True}}
    settings = build_test_settings(tmp_path / "data", model_capabilities=capabilities)
    async with llm_environment(settings) as env:
        replies = iter(
            [
                chat_reply('{"city": "Paris", "population": "lots"}', ROUTER_A),
                chat_reply('```json\n{"city": "Paris", "population": 2100000}\n```', ROUTER_A),
            ]
        )
        with respx.mock:
            route = respx.post(CHAT_URL).mock(side_effect=lambda request: next(replies))

            result = await env.services.gateway.generate_structured(CityFact, QUESTION, "router")

        assert result.value == CityFact(city="Paris", population=2100000)
        assert len(result.calls) == 2
        first_body = request_body(route.calls[0].request)
        repair_body = request_body(route.calls[1].request)
        assert first_body["response_format"] == {"type": "json_object"}
        assert "JSON Schema" in first_body["messages"][0]["content"]
        assert "population" in repair_body["messages"][-1]["content"]
        assert repair_body["messages"][-2]["role"] == "assistant"


async def test_structured_output_gives_up_after_one_repair(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(return_value=chat_reply("not json at all", ROUTER_A))

            with pytest.raises(StructuredOutputError):
                await env.services.gateway.generate_structured(CityFact, QUESTION, "router")

        assert route.call_count == 2
        assert "response_format" not in request_body(route.calls[0].request)


async def test_stream_yields_deltas_and_reports_metadata(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            respx.post(CHAT_URL).mock(
                return_value=sse_response(
                    ": OPENROUTER PROCESSING\n\n",
                    sse_delta("Hello", ANSWER_A),
                    sse_delta(" world", ANSWER_A),
                    sse_finish(ANSWER_A),
                    "data: [DONE]\n\n",
                )
            )

            stream = env.services.gateway.chat_stream(QUESTION, "answer")
            deltas = [delta async for delta in stream]

        assert deltas == ["Hello", " world"]
        assert stream.result is not None
        assert stream.result.text == "Hello world"
        assert stream.result.model == ANSWER_A
        assert stream.result.completion_tokens == 3


async def test_stream_error_before_first_text_falls_back(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            respx.post(CHAT_URL).mock(
                side_effect=lambda request: sse_response(
                    sse_event({"error": {"code": 502, "message": "provider went away"}})
                )
                if request_model(request) == ANSWER_A
                else sse_response(sse_delta("from b", ANSWER_B), sse_finish(ANSWER_B), "data: [DONE]\n\n")
            )

            stream = env.services.gateway.chat_stream(QUESTION, "answer")
            text = "".join([delta async for delta in stream])

        assert text == "from b"
        assert stream.result is not None and stream.result.model == ANSWER_B


async def test_stream_error_after_text_raises_with_partial_text(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(
                return_value=sse_response(
                    sse_delta("Partial", ANSWER_A),
                    sse_event({"error": {"code": 502, "message": "provider crashed"}}),
                )
            )

            received: list[str] = []
            with pytest.raises(LLMStreamInterrupted) as interrupted:
                async for delta in env.services.gateway.chat_stream(QUESTION, "answer"):
                    received.append(delta)

        assert received == ["Partial"]
        assert interrupted.value.partial_text == "Partial"
        assert interrupted.value.model == ANSWER_A
        assert route.call_count == 1


async def test_stream_sends_stream_flag(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(
                return_value=sse_response(sse_delta("x", ANSWER_A), sse_finish(ANSWER_A))
            )

            [delta async for delta in env.services.gateway.chat_stream(QUESTION, "answer")]

        assert json.loads(route.calls[0].request.content)["stream"] is True


async def test_network_error_is_retried_then_falls_back(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        def reply(request: httpx.Request) -> httpx.Response:
            if request_model(request) == ROUTER_A:
                raise httpx.ConnectError("connection refused")
            return chat_reply("ok", ROUTER_B)

        with respx.mock:
            respx.post(CHAT_URL).mock(side_effect=reply)

            result = await env.services.gateway.chat(QUESTION, "router")

        assert result.model == ROUTER_B
        assert result.attempts == 3
