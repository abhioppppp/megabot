from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator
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

ParserBackend = Literal["pymupdf", "docling"]
CriticRetryStrategy = Literal["stricter_prompt", "deeper_retrieval"]
PlannerMode = Literal["llm", "decision"]
EmbeddingProvider = Literal["openrouter", "local"]
Probability = Annotated[float, Field(ge=0.0, le=1.0)]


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
    e2e_fake_llm: bool = False
    router_models: ModelList = []
    answer_models: ModelList = []
    model_capabilities: dict[str, ModelCapabilities] = {}
    embedding_provider: EmbeddingProvider = "openrouter"
    embedding_model: str = ""
    embedding_document_prefix: str = ""
    embedding_query_prefix: str = ""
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

    chat_history_messages: int = 12
    chat_max_input_chars: int = 8000
    user_chats_per_minute: int = 10
    user_chats_per_day: int = 200
    user_uploads_per_minute: int = 10
    logins_per_minute_per_ip: int = 20
    trace_flush_interval_seconds: float = 0.25

    max_upload_bytes: int = 25 * 1024 * 1024
    max_files_per_upload: int = 20
    parser_backend: ParserBackend = "pymupdf"
    ocr_enabled: bool = True
    ocr_min_confidence: float = 0.5
    ocr_max_images: int = 100
    ocr_min_image_side: int = 64
    ingestion_processes: int = 1
    ingestion_max_attempts: int = 3
    ingestion_retry_base_seconds: float = 5.0
    ingestion_job_timeout_seconds: float = 600.0
    ingestion_poll_seconds: float = 1.0
    ingestion_worker_enabled: bool = True
    router_confidence_threshold: float = 0.6
    describe_columns: bool = False
    parent_chunk_chars: int = 1500
    child_chunk_chars: int = 400
    child_chunk_overlap: int = 50
    dataset_sample_rows: int = 5
    rag_search_k: int = 20
    rag_top_n: int = 8
    rag_context_tokens: int = 3000
    rag_max_vector_distance: float = 0.6
    rag_min_fused_score: float = 1 / 61
    rerank_with_llm: bool = False
    grade_chunks: bool = False
    sql_max_rows: int = 200
    sql_timeout_seconds: float = 5.0
    sql_repair_attempts: int = 1
    sql_summarize: bool = True
    sql_summary_rows: int = 20
    sql_link_max_tables: int = 5
    sql_link_all_columns: int = 40
    planner_history_messages: int = 6
    planner_catalog_characters: int = 4000
    planner_columns_per_table: int = 12
    planner_mode: PlannerMode = "llm"
    decision_model: str = ""
    decision_confidence_threshold: Probability = 0.7
    decision_timeout_seconds: float = Field(default=10.0, gt=0)
    decision_rate_limit_retry_seconds: float = Field(default=2.0, ge=0)
    decision_guard_allow_threshold: Probability = 0.2
    decision_guard_block_threshold: Probability = 0.8
    decision_rewrite_threshold: Probability = 0.5
    decision_state_characters: int = Field(default=6000, ge=2500)
    graph_history_messages: int = 20
    hybrid_document_context_characters: int = 3000
    graph_enabled: bool = False
    graph_max_hops: int = Field(default=2, ge=1, le=4)
    graph_slots: int = Field(default=3, ge=1)
    graph_seed_passages: int = Field(default=5, ge=0)
    graph_restart_probability: float = Field(default=0.3, gt=0.0, lt=1.0)
    graph_hint_threshold: Probability = 0.3
    graph_entity_terms_file: Path | None = None
    cache_enabled: bool = False
    semantic_cache: bool = False
    semantic_cache_threshold: float = 0.92
    critic_enabled: bool = False
    critic_max_retries: int = 1
    critic_retry_strategy: CriticRetryStrategy = "stricter_prompt"
    critic_retrieval_multiplier: int = 2
    output_guard: bool = True
    summary_memory: bool = False
    summary_every: int = 10
    summary_keep_recent: int = 4
    tool_timeout_seconds: float = 8.0
    tool_output_max_characters: int = 4000
    wikipedia_enabled: bool = True
    wikipedia_contact: str = ""
    github_mcp_enabled: bool = False
    github_mcp_command: str = ""
    github_mcp_args: ModelList = ["stdio", "--read-only"]
    github_mcp_tools: ModelList = [
        "get_me",
        "search_repositories",
        "list_branches",
        "list_commits",
        "get_file_contents",
    ]
    github_mcp_startup_timeout_seconds: float = 20.0
    github_token: str = ""

    @field_validator("data_dir")
    @classmethod
    def resolve_against_repo_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @field_validator("graph_entity_terms_file")
    @classmethod
    def resolve_terms_file(cls, value: Path | None) -> Path | None:
        if value is None or value.is_absolute():
            return value
        return (REPO_ROOT / value).resolve()

    @field_validator("router_models", "answer_models", "github_mcp_args", "github_mcp_tools", mode="before")
    @classmethod
    def parse_model_list(cls, value: Any) -> Any:
        return split_model_list(value)

    @property
    def local_models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def app_db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def datasets_db_path(self) -> Path:
        return self.data_dir / "datasets.db"

    @property
    def checkpoints_db_path(self) -> Path:
        return self.data_dir / "checkpoints.db"

    @property
    def app_db_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.app_db_path.as_posix()}"

    def capabilities_for(self, model_id: str) -> ModelCapabilities:
        return self.model_capabilities.get(model_id, ModelCapabilities())


@lru_cache
def get_settings() -> Settings:
    return Settings()
