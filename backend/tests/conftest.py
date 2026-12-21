from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.main import create_app

TEST_JWT_SECRET = "test-secret-that-is-long-enough-for-hs256-signing"
TEST_GOOGLE_CLIENT_ID = "test-client-id.apps.googleusercontent.com"


def build_test_settings(data_dir: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "data_dir": data_dir,
        "jwt_secret": TEST_JWT_SECRET,
        "embedding_model": "test/embedding-model:free",
        "embedding_dim": 1024,
        "google_client_id": TEST_GOOGLE_CLIENT_ID,
        "openrouter_api_key": "test-openrouter-key",
        "router_models": ["test/router-a:free", "test/router-b:free"],
        "answer_models": ["test/answer-a:free", "test/answer-b:free"],
        "model_capabilities": {},
        "ingestion_worker_enabled": False,
        "output_guard": False,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return build_test_settings(tmp_path / "data")


@pytest.fixture
def migrated_settings(settings: Settings) -> Settings:
    upgrade_database(settings)
    return settings


@pytest.fixture
def client(migrated_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(migrated_settings)) as test_client:
        yield test_client
