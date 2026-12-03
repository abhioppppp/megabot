import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from alembic import context
from sqlalchemy.engine import Connection

from app.core.config import Settings, get_settings
from app.db.migrations import SETTINGS_ATTRIBUTE, is_virtual_table_object
from app.db.session import build_engine
from app.models import Base

target_metadata = Base.metadata


def resolve_settings() -> Settings:
    settings = context.config.attributes.get(SETTINGS_ATTRIBUTE)
    if settings is None:
        settings = get_settings()
        context.config.attributes[SETTINGS_ATTRIBUTE] = settings
    return settings


def include_object(
    obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
) -> bool:
    return not (type_ == "table" and is_virtual_table_object(name))


def configure_context(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
        include_object=include_object,
    )


def run_migrations_on_connection(connection: Connection) -> None:
    configure_context(connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    settings = resolve_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = build_engine(settings.app_db_path)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations_on_connection)
            await connection.commit()
    finally:
        await engine.dispose()


def run_migrations_offline() -> None:
    context.configure(
        url=resolve_settings().app_db_url,
        target_metadata=target_metadata,
        render_as_batch=True,
        literal_binds=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def has_running_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def run_online_migrations_in_any_context() -> None:
    if not has_running_event_loop():
        asyncio.run(run_migrations_online())
        return
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(lambda: asyncio.run(run_migrations_online())).result()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_online_migrations_in_any_context()
