import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.attempts import FallbackRunner
from app.llm.circuit_breaker import CircuitBreakerRegistry
from app.llm.errors import LLMConfigurationError, ModelRejected, StructuredOutputError
from app.llm.responses import (
    raise_for_embedded_error,
    raise_for_failed_response,
    read_json_body,
    transport_failure,
)
from app.llm.streaming import LLMStream, OpenedStream, read_until_first_delta
from app.llm.structured import (
    InvalidStructuredOutput,
    parse_structured_output,
    repair_messages,
    schema_instruction,
)
from app.llm.telemetry import CallMeter, report_call
from app.llm.types import ChatMessage, LLMResult, MonotonicClock, StructuredResult, Tier

CHAT_COMPLETIONS_PATH = "chat/completions"


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None


def read_completion(model: str, body: Any) -> Completion:
    if not isinstance(body, dict):
        raise ModelRejected(model, "response body is not a JSON object")
    raise_for_embedded_error(model, body)
    choices = body.get("choices") or []
    message = choices[0].get("message", {}) if choices else {}
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise ModelRejected(model, "the model returned an empty reply")
    usage = body.get("usage")
    usage_values: dict[str, Any] = usage if isinstance(usage, dict) else {}
    reported_model = body.get("model")
    return Completion(
        text=content,
        model=reported_model if isinstance(reported_model, str) else model,
        prompt_tokens=usage_values.get("prompt_tokens"),
        completion_tokens=usage_values.get("completion_tokens"),
    )


class LLMGateway:
    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient,
        runner: FallbackRunner,
        breakers: CircuitBreakerRegistry,
        clock: MonotonicClock = time.perf_counter,
    ) -> None:
        self._settings = settings
        self._http = http_client
        self._runner = runner
        self._breakers = breakers
        self._clock = clock

    def _models_for(self, tier: Tier) -> list[str]:
        if not self._settings.openrouter_api_key:
            raise LLMConfigurationError("OPENROUTER_API_KEY is not set in .env")
        models = self._settings.router_models if tier == "router" else self._settings.answer_models
        if not models:
            raise LLMConfigurationError(f"{tier.upper()}_MODELS is empty in .env")
        return models

    def _payload(
        self, model: str, messages: Sequence[ChatMessage], stream: bool, json_output: bool
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"model": model, "messages": list(messages), "stream": stream}
        if json_output and self._settings.capabilities_for(model).supports_json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def _send_chat(
        self, model: str, messages: Sequence[ChatMessage], json_output: bool
    ) -> Completion:
        try:
            response = await self._http.post(
                CHAT_COMPLETIONS_PATH, json=self._payload(model, messages, False, json_output)
            )
        except httpx.HTTPError as error:
            raise transport_failure(model, error) from error
        body = read_json_body(response)
        if response.status_code != 200:
            raise_for_failed_response(model, response, body)
        return read_completion(model, body)

    async def chat(
        self, messages: Sequence[ChatMessage], tier: Tier, json_output: bool = False
    ) -> LLMResult:
        models = self._models_for(tier)
        started = self._clock()
        meter = CallMeter(first_model=models[0])

        async def send(model: str) -> Completion:
            return await self._send_chat(model, messages, json_output)

        try:
            completion, attempts = await self._runner.run(models, send, meter)
        except BaseException as error:
            elapsed = round((self._clock() - started) * 1000)
            await report_call(meter.build_record("chat", tier, elapsed, error=error))
            raise
        result = LLMResult(
            text=completion.text,
            model=completion.model,
            latency_ms=round((self._clock() - started) * 1000),
            attempts=attempts,
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
        )
        await report_call(
            meter.build_record(
                "chat",
                tier,
                result.latency_ms,
                final_model=result.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )
        )
        return result

    async def _open_stream(self, model: str, messages: Sequence[ChatMessage]) -> OpenedStream:
        request = self._http.build_request(
            "POST", CHAT_COMPLETIONS_PATH, json=self._payload(model, messages, True, False)
        )
        try:
            response = await self._http.send(request, stream=True)
        except httpx.HTTPError as error:
            raise transport_failure(model, error) from error
        try:
            if response.status_code != 200:
                await response.aread()
                raise_for_failed_response(model, response, read_json_body(response))
            opened = await read_until_first_delta(model, response)
        except httpx.HTTPError as error:
            await response.aclose()
            raise transport_failure(model, error) from error
        except BaseException:
            await response.aclose()
            raise
        if opened is None:
            await response.aclose()
            raise ModelRejected(model, "the stream ended without any text")
        return opened

    def chat_stream(self, messages: Sequence[ChatMessage], tier: Tier) -> LLMStream:
        async def open_stream(meter: CallMeter) -> tuple[OpenedStream, int]:
            models = self._models_for(tier)
            meter.first_model = models[0]

            async def send(model: str) -> OpenedStream:
                return await self._open_stream(model, messages)

            return await self._runner.run(models, send, meter)

        return LLMStream(open_stream, self._breakers, self._clock, tier)

    async def generate_structured[SchemaType: BaseModel](
        self, schema: type[SchemaType], messages: Sequence[ChatMessage], tier: Tier
    ) -> StructuredResult[SchemaType]:
        prompt = [schema_instruction(schema), *messages]
        first_call = await self.chat(prompt, tier, json_output=True)
        try:
            return StructuredResult(parse_structured_output(schema, first_call.text), [first_call])
        except InvalidStructuredOutput as first_problem:
            repair_prompt = repair_messages(prompt, first_call.text, str(first_problem))
        repair_call = await self.chat(repair_prompt, tier, json_output=True)
        try:
            value = parse_structured_output(schema, repair_call.text)
        except InvalidStructuredOutput as second_problem:
            raise StructuredOutputError(str(second_problem), repair_call.text) from second_problem
        return StructuredResult(value, [first_call, repair_call])
