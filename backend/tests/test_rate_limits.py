from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import SECONDS_PER_DAY, SlidingWindowLimiter, Window
from app.core.security_headers import SECURITY_HEADERS
from app.db.migrations import upgrade_database
from app.main import create_app
from tests.conftest import build_test_settings
from tests.test_auth import bearer, google_identity_for, mock_google_verifier, sign_in


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_limiter_allows_up_to_limit_then_reports_wait() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter([Window(2, 60.0)], clock)

    assert limiter.acquire("alice") == 0
    clock.now += 10
    assert limiter.acquire("alice") == 0
    assert limiter.acquire("alice") == 50


def test_limiter_frees_a_slot_once_the_oldest_hit_expires() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter([Window(1, 60.0)], clock)

    assert limiter.acquire("alice") == 0
    assert limiter.acquire("alice") > 0
    clock.now += 60
    assert limiter.acquire("alice") == 0


def test_limiter_denials_do_not_reset_history() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter([Window(1, 60.0)], clock)

    limiter.acquire("alice")
    assert limiter.acquire("alice") == 60
    assert limiter.acquire("alice") == 60


def test_limiter_tracks_keys_separately() -> None:
    limiter = SlidingWindowLimiter([Window(1, 60.0)], FakeClock())

    assert limiter.acquire("alice") == 0
    assert limiter.acquire("bob") == 0
    assert limiter.acquire("alice") > 0


def test_limiter_applies_the_strictest_window() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter([Window(5, 60.0), Window(2, SECONDS_PER_DAY)], clock)

    assert limiter.acquire("alice") == 0
    clock.now += 120
    assert limiter.acquire("alice") == 0
    clock.now += 120
    assert limiter.acquire("alice") == SECONDS_PER_DAY - 240


def test_limiter_with_zero_limits_is_disabled() -> None:
    limiter = SlidingWindowLimiter([Window(0, 60.0)], FakeClock())

    assert not limiter.enabled
    assert all(limiter.acquire("alice") == 0 for _ in range(100))


@pytest.fixture
def strict_client(tmp_path: Path) -> Iterator[TestClient]:
    settings = build_test_settings(
        tmp_path / "data", user_chats_per_minute=1, user_uploads_per_minute=1, logins_per_minute_per_ip=2
    )
    upgrade_database(settings)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_login_is_limited_per_client(strict_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_google_verifier(monkeypatch, google_identity_for())

    assert strict_client.post("/auth/google", json={"credential": "valid"}).status_code == 200
    assert strict_client.post("/auth/google", json={"credential": "valid"}).status_code == 200
    blocked = strict_client.post("/auth/google", json={"credential": "valid"})

    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    assert "sign-in attempts" in blocked.json()["detail"]


def test_chat_is_limited_per_user(strict_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_google_verifier(monkeypatch, google_identity_for())
    headers = bearer(str(sign_in(strict_client)["access_token"]))

    first = strict_client.post("/threads/missing/chat", json={"content": "hi"}, headers=headers)
    second = strict_client.post("/threads/missing/regenerate", json={}, headers=headers)

    assert first.status_code == 404
    assert second.status_code == 429
    assert "messages" in second.json()["detail"]


def test_unauthenticated_chat_is_rejected_before_counting(strict_client: TestClient) -> None:
    for _ in range(3):
        assert strict_client.post("/threads/missing/chat", json={"content": "hi"}).status_code == 401


def test_responses_carry_security_headers(strict_client: TestClient) -> None:
    response = strict_client.get("/health")

    for name, value in SECURITY_HEADERS:
        assert response.headers[name] == value
