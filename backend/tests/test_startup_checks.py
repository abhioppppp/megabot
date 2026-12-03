from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.startup_checks import StartupCheckError
from app.main import create_app
from tests.conftest import build_test_settings


def start_app(settings: Settings) -> None:
    with TestClient(create_app(settings)):
        pass


def test_startup_refuses_unmigrated_database(settings: Settings) -> None:
    with pytest.raises(StartupCheckError, match="alembic upgrade head"):
        start_app(settings)


def test_startup_refuses_missing_jwt_secret(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", jwt_secret="")
    upgrade_database(settings)

    with pytest.raises(StartupCheckError, match="JWT_SECRET"):
        start_app(settings)


def test_startup_refuses_missing_google_client_id(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", google_client_id="")
    upgrade_database(settings)

    with pytest.raises(StartupCheckError, match="GOOGLE_CLIENT_ID"):
        start_app(settings)


def test_startup_refuses_missing_embedding_model(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", embedding_model="")
    upgrade_database(settings)

    with pytest.raises(StartupCheckError, match="EMBEDDING_MODEL"):
        start_app(settings)


def test_startup_refuses_dimension_that_differs_from_vector_table(tmp_path: Path) -> None:
    upgrade_database(build_test_settings(tmp_path / "data", embedding_dim=1024))

    with pytest.raises(StartupCheckError, match="chunk_vectors"):
        start_app(build_test_settings(tmp_path / "data", embedding_dim=768))


def test_startup_records_and_then_enforces_embedding_model(tmp_path: Path) -> None:
    first_settings = build_test_settings(tmp_path / "data", embedding_model="model-a")
    upgrade_database(first_settings)
    start_app(first_settings)

    with pytest.raises(StartupCheckError, match="model-a"):
        start_app(build_test_settings(tmp_path / "data", embedding_model="model-b"))


def test_startup_accepts_matching_embedding_model(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", embedding_model="model-a")
    upgrade_database(settings)
    start_app(settings)

    start_app(settings)
