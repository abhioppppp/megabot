from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = REPO_ROOT / "data"
    frontend_origin: str = "http://localhost:5173"
    openrouter_api_key: str = ""
    chat_model: str = ""
    planner_model: str = ""
    embedding_model: str = ""
    embedding_dim: int = 1024
    jwt_secret: str = ""
    jwt_expire_minutes: int = 1440
    google_client_id: str = ""

    @field_validator("data_dir")
    @classmethod
    def resolve_against_repo_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @property
    def app_db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def datasets_db_path(self) -> Path:
        return self.data_dir / "datasets.db"

    @property
    def app_db_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.app_db_path.as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
