from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class ModelCapabilities(BaseModel):
    supports_tools: bool = False
    supports_json_mode: bool = False


def split_model_list(value: Any) -> Any:
    if isinstance(value, str):
        return [model_id.strip() for model_id in value.split(",") if model_id.strip()]
    return value


ModelList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    data_dir: Path = REPO_ROOT / "data"
    frontend_origin: str = "http://localhost:5173"
    jwt_secret: str = ""
    jwt_expire_minutes: int = 1440
    google_client_id: str = ""

    openrouter_api_key: str = ""
    openrouter_base_url: str = OPENROUTER_BASE_URL
    router_models: ModelList = []
    answer_models: ModelList = []
    model_capabilities: dict[str, ModelCapabilities] = {}
    embedding_model: str = ""
    embedding_dim: int = 1024
    embed_batch_size: int = 64

    daily_limit: int = 50
    requests_per_minute: int = 20
    quota_max_wait_seconds: float = 30.0
    llm_max_attempts_per_call: int = 4
    llm_attempts_per_model: int = 2
    llm_max_backoff_seconds: float = 20.0
    llm_timeout_seconds: float = 60.0
    circuit_failure_threshold: int = 3
    circuit_reset_seconds: float = 60.0

    @field_validator("data_dir")
    @classmethod
    def resolve_against_repo_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @field_validator("router_models", "answer_models", mode="before")
    @classmethod
    def parse_model_list(cls, value: Any) -> Any:
        return split_model_list(value)

    @property
    def app_db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def datasets_db_path(self) -> Path:
        return self.data_dir / "datasets.db"

    @property
    def app_db_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.app_db_path.as_posix()}"

    def capabilities_for(self, model_id: str) -> ModelCapabilities:
        return self.model_capabilities.get(model_id, ModelCapabilities())


@lru_cache
def get_settings() -> Settings:
    return Settings()
