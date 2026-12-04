from datetime import UTC, datetime
from pathlib import Path

import pytest
import respx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import create_access_token
from app.db.session import build_engine, build_session_factory
from app.llm.errors import AllModelsFailed, QuotaExceeded, RateLimitWaitExceeded
from app.llm.quota import TokenBucket, next_utc_midnight
from app.models import User
from tests.conftest import build_test_settings
from tests.llm_fakes import (
    CHAT_URL,
    FIXED_UTC_NOW,
    FakeClock,
    error_reply,
    llm_environment,
)


def test_next_utc_midnight_is_start_of_next_day() -> None:
    assert next_utc_midnight(datetime(2026, 12, 3, 23, 59, tzinfo=UTC)) == datetime(
        2026, 12, 4, tzinfo=UTC
    )


async def test_daily_limit_raises_quota_exceeded_with_reset_time(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", daily_limit=2)
    async with llm_environment(settings) as env:
        await env.services.quota.acquire()
        await env.services.quota.acquire()

        with pytest.raises(QuotaExceeded) as exceeded:
            await env.services.quota.acquire()

        assert exceeded.value.resets_at == datetime(2026, 12, 4, tzinfo=UTC)
        status = await env.services.quota.status()
        assert (status.used, status.limit, status.remaining) == (2, 2, 0)


async def test_quota_is_checked_before_sending(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", daily_limit=1)
    async with llm_environment(settings) as env:
        await env.services.quota.acquire()
        with respx.mock:
            route = respx.post(CHAT_URL).mock(return_value=error_reply(500))

            with pytest.raises(QuotaExceeded):
                await env.services.gateway.chat([{"role": "user", "content": "hi"}], "router")

        assert route.call_count == 0


async def test_failed_requests_count_against_the_daily_quota(tmp_path: Path) -> None:
    async with llm_environment(build_test_settings(tmp_path / "data")) as env:
        with respx.mock:
            route = respx.post(CHAT_URL).mock(return_value=error_reply(503))

            with pytest.raises(AllModelsFailed):
                await env.services.gateway.chat([{"role": "user", "content": "hi"}], "router")

        assert (await env.services.quota.status()).used == route.call_count == 4


async def test_daily_counter_starts_fresh_on_a_new_utc_day(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", daily_limit=1)
    today = [FIXED_UTC_NOW]
    async with llm_environment(settings, utc_now=lambda: today[0]) as env:
        await env.services.quota.acquire()
        today[0] = datetime(2026, 12, 4, 0, 0, 1, tzinfo=UTC)

        await env.services.quota.acquire()

        assert (await env.services.quota.status()).used == 1


async def test_token_bucket_waits_for_a_token() -> None:
    clock = FakeClock(now=0.0)
    bucket = TokenBucket(
        capacity=2, refill_per_second=2 / 60, max_wait_seconds=60, clock=clock, sleep=clock.sleep
    )

    await bucket.acquire()
    await bucket.acquire()
    await bucket.acquire()

    assert clock.sleeps == [pytest.approx(30.0)]


async def test_token_bucket_gives_up_after_max_wait() -> None:
    clock = FakeClock(now=0.0)
    bucket = TokenBucket(
        capacity=1, refill_per_second=1 / 60, max_wait_seconds=10, clock=clock, sleep=clock.sleep
    )
    await bucket.acquire()

    with pytest.raises(RateLimitWaitExceeded):
        await bucket.acquire()

    assert clock.sleeps == []


async def create_user(settings: Settings) -> str:
    engine = build_engine(settings.app_db_path)
    try:
        async with build_session_factory(engine)() as session:
            user = User(email="quota@example.com")
            session.add(user)
            await session.commit()
            return user.id
    finally:
        await engine.dispose()


async def test_quota_endpoint_reports_usage(client: TestClient, migrated_settings: Settings) -> None:
    token = create_access_token(await create_user(migrated_settings), migrated_settings)

    response = client.get("/quota", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert body["used"] == 0
    assert body["limit"] == migrated_settings.daily_limit
    assert body["remaining"] == migrated_settings.daily_limit
    assert body["resets_at"].endswith("Z") or body["resets_at"].endswith("+00:00")


def test_quota_endpoint_requires_sign_in(client: TestClient) -> None:
    assert client.get("/quota").status_code == 401
