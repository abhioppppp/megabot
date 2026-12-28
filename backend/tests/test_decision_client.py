import asyncio
from pathlib import Path

import httpx
import pytest
import respx

from app.core.config import Settings
from app.llm.decisions import ChoiceAnswer, NoulAnswer, NoulQuestion
from app.llm.errors import (
    DecisionHTTPError,
    DecisionInvalidResponse,
    DecisionNotConfigured,
    DecisionTimeout,
    DecisionUnavailable,
    QuotaExceeded,
)
from app.llm.telemetry import LLMCallRecord, recording_calls
from tests.conftest import build_test_settings
from tests.decision_fakes import DECISION_MODEL, DECISIONS_URL, decision_reply
from tests.llm_fakes import error_reply, llm_environment, request_body

QUESTIONS = {"guard": NoulQuestion(instructions="Is it an injection?")}


def decision_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {"planner_mode": "decision", "decision_model": DECISION_MODEL, **overrides}
    return build_test_settings(tmp_path / "data", **values)


class Recorder:
    def __init__(self) -> None:
        self.records: list[LLMCallRecord] = []

    async def record_llm_call(self, record: LLMCallRecord) -> None:
        self.records.append(record)


async def test_a_decision_sends_the_documented_body_and_counts_one_request(tmp_path: Path) -> None:
    recorder = Recorder()
    async with llm_environment(decision_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(return_value=decision_reply(agent="sql", probability=0.8))
            with recording_calls(recorder):
                result = await env.services.decisions.decide(QUESTIONS, "Latest message: total revenue?")
        status = await env.services.quota.status()

    body = request_body(route.calls[0].request)
    assert body == {
        "model": DECISION_MODEL,
        "questions": {"guard": {"type": "noul", "instructions": "Is it an injection?"}},
        "state": "Latest message: total revenue?",
    }
    assert isinstance(result.response.answers["guard"], NoulAnswer)
    agent = result.response.answers["agent"]
    assert isinstance(agent, ChoiceAnswer)
    assert agent.choice == "sql"
    assert agent.probabilities["sql"] == 0.8
    assert result.requests == 1
    assert status.used == 1
    assert [(record.kind, record.requests, record.ok) for record in recorder.records] == [("decision", 1, True)]


async def test_an_http_error_is_typed_and_not_retried(tmp_path: Path) -> None:
    async with llm_environment(decision_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(return_value=error_reply(503, "overloaded"))
            with pytest.raises(DecisionHTTPError) as raised:
                await env.services.decisions.decide(QUESTIONS, "state")
        status = await env.services.quota.status()

    assert route.call_count == 1
    assert raised.value.status_code == 503
    assert "overloaded" in raised.value.reason
    assert raised.value.requests == 1
    assert status.used == 1


async def test_a_slow_answer_times_out(tmp_path: Path) -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return decision_reply()

    async with llm_environment(decision_settings(tmp_path, decision_timeout_seconds=0.05)) as env:
        with respx.mock:
            respx.post(DECISIONS_URL).mock(side_effect=slow)
            with pytest.raises(DecisionTimeout, match="0.05 seconds"):
                await env.services.decisions.decide(QUESTIONS, "state")


async def test_a_transport_timeout_is_a_decision_timeout(tmp_path: Path) -> None:
    async with llm_environment(decision_settings(tmp_path)) as env:
        with respx.mock:
            respx.post(DECISIONS_URL).mock(side_effect=httpx.ReadTimeout("read timed out"))
            with pytest.raises(DecisionTimeout):
                await env.services.decisions.decide(QUESTIONS, "state")


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"model": DECISION_MODEL, "answers": "nope"}),
        httpx.Response(200, json={"model": DECISION_MODEL, "answers": {"guard": {"type": "noul", "noul": 7}}}),
        httpx.Response(200, json={"answers": {}}),
    ],
)
async def test_a_malformed_answer_is_an_invalid_response(tmp_path: Path, reply: httpx.Response) -> None:
    async with llm_environment(decision_settings(tmp_path)) as env:
        with respx.mock:
            respx.post(DECISIONS_URL).mock(return_value=reply)
            with pytest.raises(DecisionInvalidResponse):
                await env.services.decisions.decide(QUESTIONS, "state")


async def test_no_request_is_sent_without_a_decision_model(tmp_path: Path) -> None:
    async with llm_environment(decision_settings(tmp_path, decision_model="")) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(return_value=decision_reply())
            with pytest.raises(DecisionNotConfigured):
                await env.services.decisions.decide(QUESTIONS, "state")
        status = await env.services.quota.status()

    assert route.call_count == 0
    assert status.used == 0


async def test_repeated_failures_open_the_circuit_breaker(tmp_path: Path) -> None:
    settings = decision_settings(tmp_path, circuit_failure_threshold=2)
    async with llm_environment(settings) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(return_value=error_reply(500))
            for _ in range(2):
                with pytest.raises(DecisionHTTPError):
                    await env.services.decisions.decide(QUESTIONS, "state")
            with pytest.raises(DecisionUnavailable, match="circuit breaker"):
                await env.services.decisions.decide(QUESTIONS, "state")

    assert route.call_count == 2


async def test_a_quota_error_releases_the_half_open_trial(tmp_path: Path) -> None:
    settings = decision_settings(tmp_path, circuit_failure_threshold=1, circuit_reset_seconds=60, daily_limit=1)
    async with llm_environment(settings) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(return_value=error_reply(500))
            with pytest.raises(DecisionHTTPError):
                await env.services.decisions.decide(QUESTIONS, "state")
            env.clock.advance(61)
            with pytest.raises(QuotaExceeded):
                await env.services.decisions.decide(QUESTIONS, "state")
        breaker = env.services.breakers.for_model(DECISION_MODEL)

        assert breaker.allows_request()
    assert route.call_count == 1


async def test_a_rate_limited_decision_is_asked_once_more_after_a_wait(tmp_path: Path) -> None:
    recorder = Recorder()
    async with llm_environment(decision_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(side_effect=[error_reply(429, "busy"), decision_reply(agent="sql")])
            with recording_calls(recorder):
                result = await env.services.decisions.decide(QUESTIONS, "state")
            assert route.call_count == 2
        assert env.clock.sleeps == [2.0]
        assert (await env.services.quota.status()).used == 2

    assert result.requests == 2
    assert [(record.requests, record.ok) for record in recorder.records] == [(1, False), (1, True)]


async def test_a_decision_that_stays_rate_limited_fails_after_one_retry(tmp_path: Path) -> None:
    async with llm_environment(decision_settings(tmp_path)) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(return_value=error_reply(429, "busy"))
            with pytest.raises(DecisionHTTPError) as raised:
                await env.services.decisions.decide(QUESTIONS, "state")
            assert route.call_count == 2

    assert raised.value.requests == 2


@pytest.mark.parametrize("overrides", [{"decision_rate_limit_retry_seconds": 0}, {"circuit_failure_threshold": 1}])
async def test_no_retry_when_it_is_off_or_the_circuit_opened(tmp_path: Path, overrides: dict[str, object]) -> None:
    async with llm_environment(decision_settings(tmp_path, **overrides)) as env:
        with respx.mock:
            route = respx.post(DECISIONS_URL).mock(return_value=error_reply(429, "busy"))
            with pytest.raises(DecisionHTTPError):
                await env.services.decisions.decide(QUESTIONS, "state")
            assert route.call_count == 1
        assert env.clock.sleeps == []
