import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

import httpx
import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agents.graph.builder import compile_graph
from app.agents.tools.defaults import start_tool_services
from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.integrations import router as integrations_router
from app.api.quota import router as quota_router
from app.api.settings_flags import router as settings_flags_router
from app.api.threads import router as threads_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.rate_limit import build_rate_limits
from app.core.security_headers import SecurityHeadersMiddleware
from app.db.datasets import initialize_datasets_database
from app.db.session import build_engine, build_session_factory
from app.db.startup_checks import run_startup_checks
from app.ingestion.pipeline import IngestionServices
from app.ingestion.pool import ParserPool
from app.ingestion.worker import IngestionSignal, IngestionWorker
from app.llm.fake_openrouter import build_fake_openrouter_client
from app.llm.services import LLMServices, build_llm_services
from app.services.chat import ActiveRuns

logger = structlog.get_logger(__name__)


async def prepare_checkpointer(checkpointer: AsyncSqliteSaver) -> None:
    await checkpointer.conn.execute("PRAGMA journal_mode=WAL")
    await checkpointer.setup()


def openrouter_client(settings: Settings) -> httpx.AsyncClient | None:
    if not settings.e2e_fake_llm:
        return None
    logger.warning("e2e_fake_llm_enabled", detail="Model calls are answered by a canned fake, not OpenRouter")
    return build_fake_openrouter_client(settings)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved_settings.data_dir.mkdir(parents=True, exist_ok=True)
        engine = build_engine(resolved_settings.app_db_path)
        session_factory = build_session_factory(engine)
        app.state.settings = resolved_settings
        app.state.engine = engine
        app.state.session_factory = session_factory
        active_runs = ActiveRuns()
        app.state.active_runs = active_runs
        app.state.ingestion_signal = IngestionSignal()
        llm_services: LLMServices | None = None
        parser_pool: ParserPool | None = None
        worker: IngestionWorker | None = None
        exit_stack = AsyncExitStack()
        try:
            await run_startup_checks(engine, session_factory, resolved_settings)
            initialize_datasets_database(resolved_settings.datasets_db_path)
            llm_services = build_llm_services(
                resolved_settings, engine, session_factory, http_client=openrouter_client(resolved_settings)
            )
            app.state.llm_services = llm_services
            checkpointer = await exit_stack.enter_async_context(
                AsyncSqliteSaver.from_conn_string(str(resolved_settings.checkpoints_db_path))
            )
            await prepare_checkpointer(checkpointer)
            app.state.checkpointer = checkpointer
            tool_services = await start_tool_services(resolved_settings)
            exit_stack.push_async_callback(tool_services.aclose)
            app.state.tool_services = tool_services
            app.state.tool_registry = tool_services.registry
            app.state.chat_graph = compile_graph(checkpointer)
            parser_pool = ParserPool(resolved_settings.ingestion_processes)
            if resolved_settings.ingestion_worker_enabled:
                worker = IngestionWorker(
                    resolved_settings,
                    session_factory,
                    parser_pool,
                    app.state.ingestion_signal,
                    services=IngestionServices(
                        session_factory=session_factory,
                        gateway=llm_services.gateway,
                        embeddings=llm_services.embeddings,
                    ),
                )
                await worker.start()
            logger.info(
                "api_started",
                data_dir=str(resolved_settings.data_dir),
                embedding_model=resolved_settings.embedding_model,
                router_models=resolved_settings.router_models,
                answer_models=resolved_settings.answer_models,
            )
            yield
        finally:
            await active_runs.cancel_all()
            if worker is not None:
                await worker.stop()
            if parser_pool is not None:
                await asyncio.to_thread(parser_pool.shutdown)
            if llm_services is not None:
                await llm_services.close()
            await exit_stack.aclose()
            await engine.dispose()
            logger.info("api_stopped")

    app = FastAPI(title="GenWorxBot API", lifespan=lifespan)
    app.state.rate_limits = build_rate_limits(
        chat_per_minute=resolved_settings.user_chats_per_minute,
        chat_per_day=resolved_settings.user_chats_per_day,
        uploads_per_minute=resolved_settings.user_uploads_per_minute,
        logins_per_minute=resolved_settings.logins_per_minute_per_ip,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[resolved_settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(quota_router)
    app.include_router(threads_router)
    app.include_router(documents_router)
    app.include_router(integrations_router)
    app.include_router(settings_flags_router)
    return app


app = create_app()
