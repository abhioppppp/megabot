import asyncio
import time
from dataclasses import dataclass, replace
from typing import Annotated, Any, Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.llm.circuit_breaker import CircuitBreaker, CircuitBreakerRegistry, CircuitState
from app.llm.errors import (
    DecisionError,
    DecisionHTTPError,
    DecisionInvalidResponse,
    DecisionNotConfigured,
    DecisionTimeout,
    DecisionUnavailable,
)
from app.llm.quota import QuotaController
from app.llm.responses import describe_error_body, read_json_body
from app.llm.telemetry import CallMeter, report_call
from app.llm.types import MonotonicClock, SleepFunction

DECISIONS_PATH = "decisions"
DECISION_TIER = "decision"
MAX_REASON_CHARACTERS = 300
RATE_LIMITED_STATUS_CODE = 429


class NoulCriteria(BaseModel):
    true: str
    false: str


class NoulQuestion(BaseModel):
    type: Literal["noul"] = "noul"
    instructions: str
    criteria: NoulCriteria | None = None


class ChoiceQuestion(BaseModel):
    type: Literal["choice"] = "choice"
    instructions: str
    criteria: dict[str, str] = Field(min_length=1)


DecisionQuestion = NoulQuestion | ChoiceQuestion


class DecisionRequest(BaseModel):
    model: str
    questions: dict[str, DecisionQuestion] = Field(min_length=1)
    state: str


class AnswerModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class NoulAnswer(AnswerModel):
    type: Literal["noul"]
    noul: float = Field(ge=0.0, le=1.0)
    confidence: float | None = None


class ChoiceAnswer(AnswerModel):
    type: Literal["choice"]
    choice: str
    probabilities: dict[str, float] = Field(default_factory=dict)
    confidence: float | None = None


class RefusalAnswer(AnswerModel):
    type: Literal["refusal"]


class OtherAnswer(AnswerModel):
    type: Literal["score", "box", "multi_choice"]


DecisionAnswer = Annotated[NoulAnswer | ChoiceAnswer | RefusalAnswer | OtherAnswer, Field(discriminator="type")]


class DecisionUsage(AnswerModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: float | None = None


class DecisionResponse(AnswerModel):
    id: str | None = None
    model: str
    answers: dict[str, DecisionAnswer]
    usage: DecisionUsage | None = None


@dataclass(frozen=True)
class DecisionResult:
    response: DecisionResponse
    latency_ms: int
    requests: int


class DecisionGateway(Protocol):
    async def decide(self, questions: dict[str, DecisionQuestion], state: str) -> DecisionResult: ...


def parse_decision_response(model: str, body: Any) -> DecisionResponse:
    if not isinstance(body, dict):
        raise DecisionInvalidResponse(model, "the response body is not a JSON object", requests=1)
    try:
        return DecisionResponse.model_validate(body)
    except ValidationError as error:
        reason = f"the response does not match the decision schema: {error}"[:MAX_REASON_CHARACTERS]
        raise DecisionInvalidResponse(model, reason, requests=1) from error


class DecisionClient:
    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient,
        quota: QuotaController,
        breakers: CircuitBreakerRegistry,
        clock: MonotonicClock = time.perf_counter,
        sleep: SleepFunction = asyncio.sleep,
    ) -> None:
        self._settings = settings
        self._http = http_client
        self._quota = quota
        self._breakers = breakers
        self._clock = clock
        self._sleep = sleep

    def _configured_model(self) -> str:
        model = self._settings.decision_model
        if not model:
            raise DecisionNotConfigured("decision", "DECISION_MODEL is empty in .env", requests=0)
        if not self._settings.openrouter_api_key:
            raise DecisionNotConfigured(model, "OPENROUTER_API_KEY is not set in .env", requests=0)
        return model

    def _open_breaker(self, model: str) -> CircuitBreaker:
        breaker = self._breakers.for_model(model)
        if not breaker.allows_request():
            raise DecisionUnavailable(model, "circuit breaker is open", requests=0)
        return breaker

    async def _post(self, request: DecisionRequest) -> httpx.Response:
        model = request.model
        payload = request.model_dump(mode="json", exclude_none=True)
        try:
            async with asyncio.timeout(self._settings.decision_timeout_seconds):
                return await self._http.post(DECISIONS_PATH, json=payload)
        except TimeoutError as error:
            reason = f"no answer within {self._settings.decision_timeout_seconds:g} seconds"
            raise DecisionTimeout(model, reason, requests=1) from error
        except httpx.TimeoutException as error:
            reason = f"{type(error).__name__}: {error}"[:MAX_REASON_CHARACTERS]
            raise DecisionTimeout(model, reason, requests=1) from error
        except httpx.HTTPError as error:
            reason = f"{type(error).__name__}: {error}"[:MAX_REASON_CHARACTERS]
            raise DecisionHTTPError(model, reason, requests=1, status_code=None) from error

    async def _send(self, request: DecisionRequest, breaker: CircuitBreaker) -> DecisionResponse:
        try:
            response = await self._post(request)
            body = read_json_body(response)
            if response.status_code != 200:
                reason = f"HTTP {response.status_code}: {describe_error_body(body)}"
                raise DecisionHTTPError(request.model, reason, requests=1, status_code=response.status_code)
            parsed = parse_decision_response(request.model, body)
        except DecisionError:
            breaker.record_failure()
            raise
        except BaseException:
            breaker.release_trial()
            raise
        breaker.record_success()
        return parsed

    def _may_retry(self, error: DecisionHTTPError) -> bool:
        return (
            error.status_code == RATE_LIMITED_STATUS_CODE
            and self._settings.decision_rate_limit_retry_seconds > 0
            and self._breakers.for_model(error.model).state is CircuitState.CLOSED
        )

    async def decide(self, questions: dict[str, DecisionQuestion], state: str) -> DecisionResult:
        model = self._configured_model()
        request = DecisionRequest(model=model, questions=questions, state=state)
        started = self._clock()
        try:
            return await self._decide_once(request)
        except DecisionHTTPError as error:
            if not self._may_retry(error):
                raise
        await self._sleep(self._settings.decision_rate_limit_retry_seconds)
        try:
            result = await self._decide_once(request)
        except DecisionError as error:
            error.requests += 1
            raise
        return replace(result, requests=result.requests + 1, latency_ms=self._elapsed_ms(started))

    async def _decide_once(self, request: DecisionRequest) -> DecisionResult:
        model = request.model
        breaker = self._open_breaker(model)
        try:
            await self._quota.acquire()
        except BaseException:
            breaker.release_trial()
            raise
        meter = CallMeter(first_model=model)
        meter.record_request(model)
        started = self._clock()
        try:
            response = await self._send(request, breaker)
        except BaseException as error:
            await report_call(meter.build_record("decision", DECISION_TIER, self._elapsed_ms(started), error=error))
            raise
        latency_ms = self._elapsed_ms(started)
        usage = response.usage or DecisionUsage()
        await report_call(
            meter.build_record(
                "decision",
                DECISION_TIER,
                latency_ms,
                final_model=response.model,
                prompt_tokens=usage.input_tokens,
                completion_tokens=usage.output_tokens,
            )
        )
        return DecisionResult(response=response, latency_ms=latency_ms, requests=1)

    def _elapsed_ms(self, started: float) -> int:
        return round((self._clock() - started) * 1000)
