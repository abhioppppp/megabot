import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.llm.errors import QuotaExceeded, RateLimitWaitExceeded
from app.llm.types import MonotonicClock, SleepFunction

OPENROUTER_FREE_BUCKET = "openrouter_free"
SECONDS_PER_MINUTE = 60.0

INCREMENT_DAILY_COUNT = text(
    """
    INSERT INTO quota_usage (day, bucket, count) VALUES (:day, :bucket, 1)
    ON CONFLICT (day, bucket) DO UPDATE SET count = quota_usage.count + 1
    WHERE quota_usage.count < :limit
    RETURNING count
    """
)

READ_DAILY_COUNT = text("SELECT count FROM quota_usage WHERE day = :day AND bucket = :bucket")

UtcClock = Callable[[], datetime]


def current_utc_time() -> datetime:
    return datetime.now(UTC)


def next_utc_midnight(moment: datetime) -> datetime:
    tomorrow = moment.astimezone(UTC).date() + timedelta(days=1)
    return datetime.combine(tomorrow, day_time.min, tzinfo=UTC)


@dataclass(frozen=True)
class QuotaStatus:
    used: int
    limit: int
    resets_at: datetime

    @property
    def remaining(self) -> int:
        return max(self.limit - self.used, 0)


class TokenBucket: #how many requests per minute
    def __init__(
        self,
        capacity: int,
        refill_per_second: float,
        max_wait_seconds: float,
        clock: MonotonicClock = time.monotonic,
        sleep: SleepFunction = asyncio.sleep,
    ) -> None:
        self._capacity = float(capacity)
        self._refill_per_second = refill_per_second
        self._max_wait_seconds = max_wait_seconds
        self._clock = clock
        self._sleep = sleep
        self._tokens = float(capacity)
        self._last_refill = clock()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = self._clock()
        elapsed = max(now - self._last_refill, 0.0)
        self._tokens = min(self._capacity, self._tokens + elapsed * self._refill_per_second)
        self._last_refill = now

    async def acquire(self) -> None:
        async with self._lock:
            waited = 0.0
            while True:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait_seconds = (1.0 - self._tokens) / self._refill_per_second
                if waited + wait_seconds > self._max_wait_seconds:
                    raise RateLimitWaitExceeded(waited)
                await self._sleep(wait_seconds)
                waited += wait_seconds


class DailyQuota: #how many requests per day
    def __init__(
        self,
        engine: AsyncEngine,
        limit: int,
        bucket: str = OPENROUTER_FREE_BUCKET,
        utc_clock: UtcClock = current_utc_time,
    ) -> None:
        self._engine = engine
        self._limit = limit
        self._bucket = bucket
        self._utc_clock = utc_clock

    def _today(self) -> date:
        return self._utc_clock().astimezone(UTC).date()

    async def consume_one(self) -> int:
        resets_at = next_utc_midnight(self._utc_clock())
        if self._limit <= 0:
            raise QuotaExceeded(resets_at)
        async with self._engine.begin() as connection:
            result = await connection.execute(
                INCREMENT_DAILY_COUNT,
                {"day": self._today().isoformat(), "bucket": self._bucket, "limit": self._limit},
            )
            new_count = result.scalar_one_or_none()
        if new_count is None:
            raise QuotaExceeded(resets_at)
        return int(new_count)

    async def status(self) -> QuotaStatus:
        async with self._engine.connect() as connection:
            result = await connection.execute(
                READ_DAILY_COUNT, {"day": self._today().isoformat(), "bucket": self._bucket}
            )
            used = result.scalar_one_or_none() or 0
        return QuotaStatus(
            used=int(used), limit=self._limit, resets_at=next_utc_midnight(self._utc_clock())
        )


class QuotaController:
    def __init__(self, minute_bucket: TokenBucket, daily_quota: DailyQuota) -> None:
        self._minute_bucket = minute_bucket
        self._daily_quota = daily_quota

    async def acquire(self) -> None:
        await self._minute_bucket.acquire()
        await self._daily_quota.consume_one()

    async def status(self) -> QuotaStatus:
        return await self._daily_quota.status()


def build_quota_controller(
    engine: AsyncEngine,
    daily_limit: int,
    requests_per_minute: int,
    max_wait_seconds: float,
    clock: MonotonicClock = time.monotonic,
    sleep: SleepFunction = asyncio.sleep,
    utc_clock: UtcClock = current_utc_time,
) -> QuotaController:
    minute_bucket = TokenBucket(
        capacity=requests_per_minute,
        refill_per_second=requests_per_minute / SECONDS_PER_MINUTE,
        max_wait_seconds=max_wait_seconds,
        clock=clock,
        sleep=sleep,
    )
    return QuotaController(minute_bucket, DailyQuota(engine, daily_limit, utc_clock=utc_clock))
