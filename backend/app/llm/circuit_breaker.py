import time
from enum import StrEnum

from app.llm.types import MonotonicClock


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int,
        reset_seconds: float,
        clock: MonotonicClock = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._reset_seconds = reset_seconds
        self._clock = clock
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at = 0.0
        self._trial_in_flight = False

    @property
    def state(self) -> CircuitState:
        if self._state is CircuitState.OPEN and self._cooldown_elapsed():
            return CircuitState.HALF_OPEN
        return self._state

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    def seconds_until_trial(self) -> float | None:
        if self._state is not CircuitState.OPEN:
            return None
        remaining = self._reset_seconds - (self._clock() - self._opened_at)
        return remaining if remaining > 0 else None

    def _cooldown_elapsed(self) -> bool:
        return self._clock() - self._opened_at >= self._reset_seconds

    def allows_request(self) -> bool:
        if self._state is CircuitState.CLOSED:
            return True
        if self._state is CircuitState.OPEN:
            if not self._cooldown_elapsed():
                return False
            self._state = CircuitState.HALF_OPEN
            self._trial_in_flight = False
        if self._trial_in_flight:
            return False
        self._trial_in_flight = True
        return True

    def record_success(self) -> None:
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._trial_in_flight = False

    def release_trial(self) -> None:
        self._trial_in_flight = False

    def record_failure(self) -> None:
        self._consecutive_failures += 1
        self._trial_in_flight = False
        if self._state is CircuitState.HALF_OPEN or (
            self._consecutive_failures >= self._failure_threshold
        ):
            self._state = CircuitState.OPEN
            self._opened_at = self._clock()


class CircuitBreakerRegistry:
    def __init__(
        self,
        failure_threshold: int,
        reset_seconds: float,
        clock: MonotonicClock = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._reset_seconds = reset_seconds
        self._clock = clock
        self._breakers: dict[str, CircuitBreaker] = {}

    def for_model(self, model: str) -> CircuitBreaker:
        breaker = self._breakers.get(model)
        if breaker is None:
            breaker = CircuitBreaker(self._failure_threshold, self._reset_seconds, self._clock)
            self._breakers[model] = breaker
        return breaker

    def peek(self, model: str) -> CircuitBreaker | None:
        return self._breakers.get(model)
