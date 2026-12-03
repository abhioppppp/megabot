from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.datasets import initialize_datasets_database
from app.db.session import build_engine, build_session_factory
from app.db.startup_checks import run_startup_checks

logger = structlog.get_logger(__name__)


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
        try:
            await run_startup_checks(engine, session_factory, resolved_settings)
            initialize_datasets_database(resolved_settings.datasets_db_path)
            logger.info("api_started", data_dir=str(resolved_settings.data_dir))
            yield
        finally:
            await engine.dispose()
            logger.info("api_stopped")

    app = FastAPI(title="Megabot API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[resolved_settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(auth_router)
    return app


app = create_app()
