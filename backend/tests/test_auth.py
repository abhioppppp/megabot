import pytest
from fastapi.testclient import TestClient

from app.core import google_identity
from app.core.config import Settings
from app.core.google_identity import GoogleIdentity, InvalidGoogleCredentialError
from app.db.session import build_engine, build_session_factory
from app.models import User


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def mock_google_verifier(monkeypatch: pytest.MonkeyPatch, identity: GoogleIdentity) -> None:
    async def fake_verify(credential: str, client_id: str) -> GoogleIdentity:
        return identity

    monkeypatch.setattr(google_identity, "verify_google_credential", fake_verify)


def google_identity_for(
    email: str = "alice@example.com", sub: str = "google-sub-1", verified: bool = True
) -> GoogleIdentity:
    return GoogleIdentity(
        sub=sub,
        email=email,
        email_verified=verified,
        name="Alice",
        picture="https://example.com/alice.png",
    )


def sign_in(client: TestClient) -> dict[str, object]:
    response = client.post("/auth/google", json={"credential": "valid"})
    assert response.status_code == 200
    return response.json()


async def insert_user_without_google(settings: Settings, email: str) -> str:
    engine = build_engine(settings.app_db_path)
    try:
        async with build_session_factory(engine)() as session:
            user = User(email=email)
            session.add(user)
            await session.commit()
            return user.id
    finally:
        await engine.dispose()


def test_google_creates_new_user(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_google_verifier(monkeypatch, google_identity_for(email="  Alice@Example.com "))

    body = sign_in(client)

    user = body["user"]
    assert isinstance(user, dict)
    assert user["email"] == "alice@example.com"
    assert user["display_name"] == "Alice"
    assert "password_hash" not in user
    assert "google_sub" not in user
    assert body["token_type"] == "bearer"


def test_google_returning_user_is_found_by_sub(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock_google_verifier(monkeypatch, google_identity_for())
    first = sign_in(client)["user"]

    mock_google_verifier(monkeypatch, google_identity_for(email="renamed@example.com"))
    second = sign_in(client)["user"]

    assert isinstance(first, dict) and isinstance(second, dict)
    assert first["id"] == second["id"]


async def test_google_links_existing_email_account(
    client: TestClient, migrated_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    existing_user_id = await insert_user_without_google(migrated_settings, "alice@example.com")
    mock_google_verifier(monkeypatch, google_identity_for())

    response = client.post("/auth/google", json={"credential": "valid"})

    assert response.status_code == 200
    assert response.json()["user"]["id"] == existing_user_id


def test_google_rejects_unverified_email(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock_google_verifier(monkeypatch, google_identity_for(verified=False))

    response = client.post("/auth/google", json={"credential": "valid"})

    assert response.status_code == 401


def test_google_rejects_invalid_token(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def failing_verify(credential: str, client_id: str) -> GoogleIdentity:
        raise InvalidGoogleCredentialError("bad signature")

    monkeypatch.setattr(google_identity, "verify_google_credential", failing_verify)

    response = client.post("/auth/google", json={"credential": "forged"})

    assert response.status_code == 401


def test_google_rejects_empty_credential(client: TestClient) -> None:
    response = client.post("/auth/google", json={"credential": ""})

    assert response.status_code == 422


@pytest.mark.parametrize("path", ["/auth/register", "/auth/login"])
def test_password_endpoints_do_not_exist(client: TestClient, path: str) -> None:
    response = client.post(path, json={"email": "alice@example.com", "password": "password123"})

    assert response.status_code == 404


def test_me_with_token_returns_current_user(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock_google_verifier(monkeypatch, google_identity_for())
    token = sign_in(client)["access_token"]
    assert isinstance(token, str)

    response = client.get("/auth/me", headers=bearer(token))

    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"


def test_me_without_token_is_rejected(client: TestClient) -> None:
    response = client.get("/auth/me")

    assert response.status_code == 401


def test_me_with_invalid_token_is_rejected(client: TestClient) -> None:
    response = client.get("/auth/me", headers=bearer("not-a-real-token"))

    assert response.status_code == 401
