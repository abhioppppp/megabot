from typing import Literal

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

CheckStatus = Literal["ok", "error"]

logger = structlog.get_logger(__name__)


async def check_database(engine: AsyncEngine) -> CheckStatus:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        logger.exception("database_check_failed")
        return "error"


async def check_vector_extension(engine: AsyncEngine) -> CheckStatus:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT vec_version()"))
        return "ok"
    except Exception:
        logger.exception("vector_check_failed")
        return "error"


async def check_fts5(engine: AsyncEngine) -> CheckStatus:
    try:
        async with engine.connect() as connection:
            await connection.execute(
                text("CREATE VIRTUAL TABLE temp.fts5_probe USING fts5(content)")
            )
            await connection.execute(text("DROP TABLE temp.fts5_probe"))
        return "ok"
    except Exception:
        logger.exception("fts5_check_failed")
        return "error"
