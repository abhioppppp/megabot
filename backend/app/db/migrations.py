from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI_PATH = BACKEND_ROOT / "alembic.ini"
SETTINGS_ATTRIBUTE = "settings"

VIRTUAL_TABLE_PREFIXES: tuple[str, ...] = ("chunk_vectors", "chunks_fts")


def build_alembic_config(settings: Settings) -> Config:
    config = Config(str(ALEMBIC_INI_PATH))
    config.attributes[SETTINGS_ATTRIBUTE] = settings
    return config


def upgrade_database(settings: Settings, revision: str = "head") -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    command.upgrade(build_alembic_config(settings), revision)


def downgrade_database(settings: Settings, revision: str = "base") -> None:
    command.downgrade(build_alembic_config(settings), revision)


def head_revision(settings: Settings) -> str | None:
    return ScriptDirectory.from_config(build_alembic_config(settings)).get_current_head()


def read_current_revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


async def current_revision(engine: AsyncEngine) -> str | None:
    async with engine.connect() as connection:
        return await connection.run_sync(read_current_revision)


def is_virtual_table_object(name: str | None) -> bool:
    return name is not None and name.startswith(VIRTUAL_TABLE_PREFIXES)
