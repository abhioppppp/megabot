from collections.abc import Sequence

from alembic import op

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PORTER_TOKENIZER = "porter unicode61"
DEFAULT_TOKENIZER = "unicode61"

DROP_FTS_OBJECTS: tuple[str, ...] = (
    "DROP TRIGGER IF EXISTS chunks_fts_after_insert",
    "DROP TRIGGER IF EXISTS chunks_fts_after_delete",
    "DROP TRIGGER IF EXISTS chunks_fts_after_update",
    "DROP TABLE IF EXISTS chunks_fts",
)

CHILD_ONLY_FTS_TRIGGERS: tuple[str, ...] = (
    """
    CREATE TRIGGER chunks_fts_after_insert AFTER INSERT ON chunks
    WHEN new.parent_chunk_id IS NOT NULL BEGIN
        INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
    END
    """,
    """
    CREATE TRIGGER chunks_fts_after_delete AFTER DELETE ON chunks
    WHEN old.parent_chunk_id IS NOT NULL BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.id, old.content);
    END
    """,
    """
    CREATE TRIGGER chunks_fts_after_update AFTER UPDATE OF content ON chunks
    WHEN old.parent_chunk_id IS NOT NULL BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.id, old.content);
        INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
    END
    """,
)

FILL_FROM_CHILD_CHUNKS = (
    "INSERT INTO chunks_fts(rowid, content) SELECT id, content FROM chunks WHERE parent_chunk_id IS NOT NULL"
)

OPEN_REBUILD_TRANSACTION = "SAVEPOINT rebuild_chunks_fts"


def create_fts_table(tokenizer: str) -> str:
    return (
        "CREATE VIRTUAL TABLE chunks_fts USING fts5("
        f"content, content='chunks', content_rowid='id', tokenize='{tokenizer}')"
    )


def rebuild_chunks_fts(tokenizer: str) -> None:
    op.execute(OPEN_REBUILD_TRANSACTION)
    for statement in (*DROP_FTS_OBJECTS, create_fts_table(tokenizer), *CHILD_ONLY_FTS_TRIGGERS):
        op.execute(statement)
    op.execute(FILL_FROM_CHILD_CHUNKS)


def upgrade() -> None:
    rebuild_chunks_fts(PORTER_TOKENIZER)


def downgrade() -> None:
    rebuild_chunks_fts(DEFAULT_TOKENIZER)
