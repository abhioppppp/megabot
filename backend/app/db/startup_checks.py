import re

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.health import check_vector_extension
from app.db.migrations import current_revision, head_revision
from app.ingestion.entity_extraction import SPACY_MODEL, model_is_installed
from app.llm.local_embeddings import local_model_dimension
from app.models import EmbeddingIndex
from app.services.entity_terms import EntityTermsError, load_entity_terms

VECTOR_DIMENSION_PATTERN = re.compile(r"embedding\s+float\[(\d+)\]", re.IGNORECASE)

EXTENSION_LOADING_HELP = (
    "sqlite-vec could not be loaded. The Python build must allow SQLite extension "
    "loading (sqlite3.Connection.enable_load_extension). Install the python.org "
    "build of Python 3.12 and recreate the backend virtual environment with uv sync."
)


class StartupCheckError(RuntimeError):
    pass


async def ensure_vector_extension(engine: AsyncEngine) -> None:
    if await check_vector_extension(engine) != "ok":
        raise StartupCheckError(EXTENSION_LOADING_HELP)


def ensure_jwt_secret(settings: Settings) -> None:
    if not settings.jwt_secret:
        raise StartupCheckError("JWT_SECRET is not set. Add a long random value to .env.")


def ensure_google_client_id(settings: Settings) -> None:
    if not settings.google_client_id:
        raise StartupCheckError(
            "GOOGLE_CLIENT_ID is not set. Google is the only way to sign in, so add the "
            "OAuth client ID to .env (and the same value to VITE_GOOGLE_CLIENT_ID)."
        )


def ensure_embedding_model(settings: Settings) -> None:
    if not settings.embedding_model:
        raise StartupCheckError(
            "EMBEDDING_MODEL is not set. Pick one with "
            "'uv run python -m app.scripts.list_free_models' and add it to .env."
        )
    if settings.embedding_dim <= 0 or settings.embed_batch_size <= 0:
        raise StartupCheckError("EMBEDDING_DIM and EMBED_BATCH_SIZE must be positive")
    if settings.embedding_provider == "local":
        ensure_local_embedding_model(settings)


def ensure_local_embedding_model(settings: Settings) -> None:
    dimension = local_model_dimension(settings.embedding_model)
    if dimension is None:
        raise StartupCheckError(
            f"EMBEDDING_PROVIDER is local but fastembed does not support {settings.embedding_model!r}."
        )
    if settings.embedding_dim > dimension:
        raise StartupCheckError(
            f"EMBEDDING_DIM is {settings.embedding_dim} but {settings.embedding_model} only makes {dimension}."
        )


FREE_MODEL_SUFFIX = ":free"


def ensure_decision_model(settings: Settings) -> None:
    if settings.planner_mode != "decision":
        return
    if not settings.decision_model:
        raise StartupCheckError(
            "PLANNER_MODE is decision but DECISION_MODEL is empty. Set a free decision model in .env "
            "(list them with: uv run python -m app.scripts.list_decision_models) or set PLANNER_MODE=llm."
        )
    if not settings.decision_model.endswith(FREE_MODEL_SUFFIX):
        raise StartupCheckError(
            f"DECISION_MODEL is {settings.decision_model!r}. Only free models (ids ending in ':free') are allowed."
        )
    if settings.decision_guard_allow_threshold >= settings.decision_guard_block_threshold:
        raise StartupCheckError(
            "DECISION_GUARD_ALLOW_THRESHOLD must be lower than DECISION_GUARD_BLOCK_THRESHOLD."
        )


def ensure_graph_settings(settings: Settings) -> None:
    if not settings.graph_enabled:
        return
    if not model_is_installed():
        raise StartupCheckError(
            f"GRAPH_ENABLED is true but the spaCy model {SPACY_MODEL} is not installed. "
            "Run 'uv sync' inside backend, or set GRAPH_ENABLED=false."
        )
    try:
        load_entity_terms(settings.graph_entity_terms_file)
    except EntityTermsError as error:
        raise StartupCheckError(str(error)) from error


async def ensure_schema_is_current(engine: AsyncEngine, settings: Settings) -> None:
    expected = head_revision(settings)
    actual = await current_revision(engine)
    if actual != expected:
        raise StartupCheckError(
            f"Database schema is at revision {actual!r} but the code expects {expected!r}. "
            "Run 'npm run db:upgrade' from the repo root "
            "(or 'uv run alembic upgrade head' inside backend)."
        )


async def read_vector_table_dimension(engine: AsyncEngine) -> int:
    async with engine.connect() as connection:
        result = await connection.execute(
            text("SELECT sql FROM sqlite_master WHERE name = 'chunk_vectors'")
        )
        definition = result.scalar_one_or_none()
    if definition is None:
        raise StartupCheckError("The chunk_vectors table is missing. Run the migrations.")
    match = VECTOR_DIMENSION_PATTERN.search(definition)
    if match is None:
        raise StartupCheckError(f"Cannot read the vector dimension from: {definition}")
    return int(match.group(1))


async def ensure_vector_table_dimension(engine: AsyncEngine, settings: Settings) -> None:
    table_dimension = await read_vector_table_dimension(engine)
    if table_dimension != settings.embedding_dim:
        raise StartupCheckError(
            f"EMBEDDING_DIM is {settings.embedding_dim} but chunk_vectors stores "
            f"float[{table_dimension}]. Vectors from different sizes cannot be mixed."
        )


async def ensure_embedding_index(
    session_factory: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    async with session_factory() as session:
        active_index = await session.scalar(
            select(EmbeddingIndex).order_by(EmbeddingIndex.created_at.desc()).limit(1)
        )
        if active_index is None:
            session.add(
                EmbeddingIndex(model=settings.embedding_model, dimension=settings.embedding_dim)
            )
            await session.commit()
            return
        if active_index.dimension != settings.embedding_dim:
            raise StartupCheckError(
                f"EMBEDDING_DIM is {settings.embedding_dim} but the active embedding index "
                f"uses {active_index.dimension}."
            )
        if active_index.model != settings.embedding_model:
            raise StartupCheckError(
                f"EMBEDDING_MODEL is {settings.embedding_model!r} but the active embedding "
                f"index uses {active_index.model!r}. Vectors from different models cannot be mixed. "
                "Switch the index with: uv run python -m app.scripts.reembed"
            )


async def run_startup_checks(
    engine: AsyncEngine,
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    ensure_jwt_secret(settings)
    ensure_google_client_id(settings)
    ensure_embedding_model(settings)
    ensure_decision_model(settings)
    ensure_graph_settings(settings)
    await ensure_vector_extension(engine)
    await ensure_schema_is_current(engine, settings)
    await ensure_vector_table_dimension(engine, settings)
    await ensure_embedding_index(session_factory, settings)
