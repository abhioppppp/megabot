from fastapi.testclient import TestClient

from app.core.config import Settings


def test_health_reports_all_checks_ok(client: TestClient, migrated_settings: Settings) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"api": "ok", "db": "ok", "vector": "ok", "fts5": "ok"}
    assert migrated_settings.app_db_path.exists()
    assert migrated_settings.datasets_db_path.exists()
