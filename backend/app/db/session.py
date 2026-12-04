from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import aiosqlite
import sqlite_vec
from fastapi import Request
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

SQLITE_PRAGMAS: tuple[str, ...] = (
    "PRAGMA journal_mode=WAL",
    "PRAGMA foreign_keys=ON",
    "PRAGMA busy_timeout=5000",
    "PRAGMA synchronous=NORMAL",
)


async def load_sqlite_vec(connection: aiosqlite.Connection) -> None:
    await connection.enable_load_extension(True)
    try:
        await connection.load_extension(sqlite_vec.loadable_path())
    finally:
        await connection.enable_load_extension(False)


def apply_pragmas(dbapi_connection: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        for pragma in SQLITE_PRAGMAS:
            cursor.execute(pragma)
    finally:
        cursor.close()


def prepare_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    dbapi_connection.run_async(load_sqlite_vec)
    apply_pragmas(dbapi_connection)


async def open_autocommit_connection(database_path: Path) -> aiosqlite.Connection:
    connection = await aiosqlite.connect(database_path, isolation_level=None)
    try:
        await load_sqlite_vec(connection)
        for pragma in SQLITE_PRAGMAS:
            await connection.execute(pragma)
    except BaseException:
        await connection.close()
        raise
    return connection


def build_engine(database_path: Path) -> AsyncEngine:
    engine = create_async_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
    event.listen(engine.sync_engine, "connect", prepare_connection)
    return engine


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        yield session
