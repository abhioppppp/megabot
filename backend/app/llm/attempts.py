import asyncio
import random
from collections.abc import Awaitable, Callable, Sequence

import structlog
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
)
from tenacity.stop import stop_base

from app.llm.circuit_breaker import CircuitBreakerRegistry
from app.llm.errors import (
    AllModelsFailed,
    CircuitOpen,
    FailedAttempt,
    InputRejected,
    LLMConfigurationError,
    ModelFailure,
    ModelRejected,
    RetryableModelError,
)
from app.llm.quota import QuotaController
from app.llm.telemetry import CallMeter
from app.llm.types import SleepFunction

BASE_BACKOFF_SECONDS = 1.0

logger = structlog.get_logger(__name__)


class AttemptBudget:
    def __init__(self, max_attempts: int) -> None:
        self._max_attempts = max_attempts
        self.used = 0

    @property
    def exhausted(self) -> bool:
        return self.used >= self._max_attempts

    def take(self) -> None:
        self.used += 1


class StopWhenBudgetExhausted(stop_base):
    def __init__(self, budget: AttemptBudget) -> None:
        self._budget = budget

    def __call__(self, retry_state: RetryCallState) -> bool:
        return self._budget.exhausted


class BackoffWithRetryAfter:
    def __init__(self, max_backoff_seconds: float, jitter: Callable[[], float] = random.random) -> None:
        self._max_backoff_seconds = max_backoff_seconds
        self._jitter = jitter

    def __call__(self, retry_state: RetryCallState) -> float:
        error = retry_state.outcome.exception() if retry_state.outcome else None
        if isinstance(error, RetryableModelError) and error.retry_after is not None:
            return min(error.retry_after, self._max_backoff_seconds)
        exponential = BASE_BACKOFF_SECONDS * (2 ** (retry_state.attempt_number - 1))
        return min(exponential + self._jitter(), self._max_backoff_seconds)


def log_failed_attempt(
    model: str,
    budget: AttemptBudget,
    failure: ModelFailure,
    retryable: bool,
    breaker_state: str,
) -> None:
    logger.warning(
        "llm_attempt_failed",
        model=model,
        attempt=budget.used,
        reason=failure.reason,
        retryable=retryable,
        retry_after=getattr(failure, "retry_after", None),
        circuit=str(breaker_state),
    )


def log_fallback_success(model: str, budget: AttemptBudget, failures: list[FailedAttempt]) -> None:
    logger.info(
        "llm_fallback_succeeded",
        model=model,
        attempts=budget.used,
        failed_models=[failure.model for failure in failures],
    )


def log_all_models_failed(budget: AttemptBudget, failures: list[FailedAttempt]) -> None:
    logger.warning(
        "llm_all_models_failed",
        attempts=budget.used,
        failures=[f"{failure.model}: {failure.reason}" for failure in failures],
    )


class FallbackRunner:
    def __init__(
        self,
        quota: QuotaController,
        breakers: CircuitBreakerRegistry,
        attempts_per_model: int,
        max_attempts_per_call: int,
        max_backoff_seconds: float,
        sleep: SleepFunction = asyncio.sleep,
    ) -> None:
        self._quota = quota
        self._breakers = breakers
        self._attempts_per_model = attempts_per_model
        self._max_attempts_per_call = max_attempts_per_call
        self._max_backoff_seconds = max_backoff_seconds
        self._sleep = sleep

    def _retrying(self, budget: AttemptBudget) -> AsyncRetrying:
        return AsyncRetrying(
            stop=stop_after_attempt(self._attempts_per_model) | StopWhenBudgetExhausted(budget),
            wait=BackoffWithRetryAfter(self._max_backoff_seconds),
            retry=retry_if_exception_type(RetryableModelError),
            sleep=self._sleep,
            reraise=True,
        )

    def _reject_long_retry_after(self, error: RetryableModelError) -> None:
        if error.retry_after is not None and error.retry_after > self._max_backoff_seconds:
            raise ModelRejected(
                error.model, f"{error.reason} (asked to wait {error.retry_after:.0f}s)"
            ) from error

    async def _attempt_once[ResultType](
        self,
        model: str,
        budget: AttemptBudget,
        send: Callable[[str], Awaitable[ResultType]],
        meter: CallMeter | None,
    ) -> ResultType:
        breaker = self._breakers.for_model(model)
        if not breaker.allows_request():
            logger.info("llm_model_skipped", model=model, reason="circuit breaker is open")
            raise CircuitOpen(model, "circuit breaker is open")
        try:
            budget.take()
            await self._quota.acquire()
            if meter is not None:
                meter.record_request(model)
            result = await send(model)
        except RetryableModelError as error:
            breaker.record_failure()
            log_failed_attempt(model, budget, error, retryable=True, breaker_state=breaker.state)
            self._reject_long_retry_after(error)
            raise
        except InputRejected as rejection:
            breaker.record_success()
            log_failed_attempt(model, budget, rejection, retryable=False, breaker_state=breaker.state)
            raise
        except ModelFailure as failure:
            breaker.record_failure()
            log_failed_attempt(model, budget, failure, retryable=False, breaker_state=breaker.state)
            raise
        except BaseException:
            breaker.release_trial()
            raise
        breaker.record_success()
        return result

    async def _run_model[ResultType](
        self,
        model: str,
        budget: AttemptBudget,
        send: Callable[[str], Awaitable[ResultType]],
        meter: CallMeter | None,
    ) -> ResultType:
        async for attempt in self._retrying(budget):
            with attempt:
                return await self._attempt_once(model, budget, send, meter)
        raise AssertionError("tenacity ended without a result or an error")

    async def run[ResultType](
        self,
        models: Sequence[str],
        send: Callable[[str], Awaitable[ResultType]],
        meter: CallMeter | None = None,
    ) -> tuple[ResultType, int]:
        if not models:
            raise LLMConfigurationError("No models are configured for this call")
        budget = AttemptBudget(self._max_attempts_per_call)
        failures: list[FailedAttempt] = []
        for model in models:
            if budget.exhausted:
                failures.append(FailedAttempt(model, "attempt budget for this call is used up"))
                break
            try:
                result = await self._run_model(model, budget, send, meter)
            except ModelFailure as failure:
                failures.append(FailedAttempt(model, failure.reason, isinstance(failure, InputRejected)))
                continue
            if failures:
                log_fallback_success(model, budget, failures)
            return result, budget.used
        log_all_models_failed(budget, failures)
        raise AllModelsFailed(failures)
