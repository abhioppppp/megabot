import math
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass

SECONDS_PER_MINUTE = 60.0
SECONDS_PER_DAY = 86400.0

Clock = Callable[[], float]


@dataclass(frozen=True)
class Window:
    limit: int
    seconds: float


class SlidingWindowLimiter:
    def __init__(self, windows: Sequence[Window], clock: Clock = time.monotonic) -> None:
        self._windows = tuple(window for window in windows if window.limit > 0)
        self._longest_seconds = max((window.seconds for window in self._windows), default=0.0)
        self._hits: dict[str, deque[float]] = {}
        self._clock = clock

    @property
    def enabled(self) -> bool:
        return bool(self._windows)

    def acquire(self, key: str) -> int:
        if not self.enabled:
            return 0
        now = self._clock()
        hits = self._pruned_hits(key, now)
        wait_seconds = max(self._wait_for(window, hits, now) for window in self._windows)
        if wait_seconds > 0:
            return max(math.ceil(wait_seconds), 1)
        hits.append(now)
        return 0

    def _pruned_hits(self, key: str, now: float) -> deque[float]:
        self._forget_idle_keys(now)
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self._longest_seconds:
            hits.popleft()
        return hits

    def _forget_idle_keys(self, now: float) -> None:
        idle_keys = [key for key, hits in self._hits.items() if not hits or hits[-1] <= now - self._longest_seconds]
        for key in idle_keys:
            del self._hits[key]

    @staticmethod
    def _wait_for(window: Window, hits: deque[float], now: float) -> float:
        in_window = [hit for hit in hits if hit > now - window.seconds]
        if len(in_window) < window.limit:
            return 0.0
        unlocking_hit = in_window[len(in_window) - window.limit]
        return unlocking_hit + window.seconds - now


@dataclass(frozen=True)
class RateLimits:
    chat: SlidingWindowLimiter
    upload: SlidingWindowLimiter
    login: SlidingWindowLimiter


def build_rate_limits(
    chat_per_minute: int,
    chat_per_day: int,
    uploads_per_minute: int,
    logins_per_minute: int,
    clock: Clock = time.monotonic,
) -> RateLimits:
    return RateLimits(
        chat=SlidingWindowLimiter(
            [
                Window(chat_per_minute, SECONDS_PER_MINUTE),
                Window(chat_per_day, SECONDS_PER_DAY),
            ],
            clock,
        ),
        upload=SlidingWindowLimiter([Window(uploads_per_minute, SECONDS_PER_MINUTE)], clock),
        login=SlidingWindowLimiter([Window(logins_per_minute, SECONDS_PER_MINUTE)], clock),
    )
