from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.migrations import upgrade_database
from app.db.startup_checks import StartupCheckError, ensure_graph_settings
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


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"decision_model": ""}, "DECISION_MODEL is empty"),
        ({"decision_model": "vendor/paid-decider"}, "Only free models"),
        (
            {"decision_model": "vendor/decider:free", "decision_guard_allow_threshold": 0.9},
            "DECISION_GUARD_ALLOW_THRESHOLD",
        ),
    ],
)
def test_startup_refuses_a_bad_decision_planner_setup(
    tmp_path: Path, overrides: dict[str, object], message: str
) -> None:
    settings = build_test_settings(tmp_path / "data", planner_mode="decision", **overrides)
    upgrade_database(settings)

    with pytest.raises(StartupCheckError, match=message):
        start_app(settings)


def test_llm_mode_needs_no_decision_model(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", planner_mode="llm", decision_model="")
    upgrade_database(settings)

    start_app(settings)


def test_graph_settings_must_fit_inside_rag_top_n(tmp_path: Path) -> None:
    settings = build_test_settings(tmp_path / "data", graph_enabled=True, graph_normal_slots=6, graph_slots=3)

    with pytest.raises(StartupCheckError, match="RAG_TOP_N"):
        ensure_graph_settings(settings)


def test_graph_settings_report_a_broken_terms_file(tmp_path: Path) -> None:
    terms = tmp_path / "terms.jsonl"
    terms.write_text("not json\n", encoding="utf-8")
    settings = build_test_settings(tmp_path / "data", graph_enabled=True, graph_entity_terms_file=terms)

    with pytest.raises(StartupCheckError, match="line 1"):
        ensure_graph_settings(settings)


def test_graph_settings_are_ignored_when_the_graph_is_off(tmp_path: Path) -> None:
    ensure_graph_settings(build_test_settings(tmp_path / "data", graph_normal_slots=60))
    ensure_graph_settings(build_test_settings(tmp_path / "data", graph_enabled=True))

