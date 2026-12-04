from collections.abc import Sequence

from alembic import context, op

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BACKUP_TABLE = "chunk_vectors_backup"


def configured_embedding_dimension() -> int:
    dimension = int(context.config.attributes["settings"].embedding_dim)
    if dimension <= 0:
        raise ValueError("EMBEDDING_DIM must be a positive integer")
    return dimension


def scoped_vectors_statement(dimension: int) -> str:
    return (
        "CREATE VIRTUAL TABLE chunk_vectors USING vec0("
        "chunk_id INTEGER PRIMARY KEY, "
        "user_id TEXT PARTITION KEY, "
        "document_id TEXT, "
        f"embedding float[{dimension}] distance_metric=cosine)"
    )


def unscoped_vectors_statement(dimension: int) -> str:
    return (
        "CREATE VIRTUAL TABLE chunk_vectors USING vec0("
        "chunk_id INTEGER PRIMARY KEY, "
        f"embedding float[{dimension}] distance_metric=cosine)"
    )


def back_up_vectors() -> None:
    op.execute(
        f"CREATE TABLE {BACKUP_TABLE} (chunk_id INTEGER PRIMARY KEY, user_id TEXT, document_id TEXT, embedding BLOB)"
    )
    op.execute(
        f"INSERT INTO {BACKUP_TABLE} (chunk_id, user_id, document_id, embedding) "
        "SELECT vectors.chunk_id, chunks.user_id, chunks.document_id, vectors.embedding "
        "FROM chunk_vectors AS vectors JOIN chunks ON chunks.id = vectors.chunk_id"
    )
    op.execute("DROP TABLE chunk_vectors")


def upgrade() -> None:
    back_up_vectors()
    op.execute(scoped_vectors_statement(configured_embedding_dimension()))
    op.execute(
        "INSERT INTO chunk_vectors (chunk_id, user_id, document_id, embedding) "
        f"SELECT chunk_id, user_id, document_id, embedding FROM {BACKUP_TABLE}"
    )
    op.execute(f"DROP TABLE {BACKUP_TABLE}")


def downgrade() -> None:
    back_up_vectors()
    op.execute(unscoped_vectors_statement(configured_embedding_dimension()))
    op.execute(
        f"INSERT INTO chunk_vectors (chunk_id, embedding) SELECT chunk_id, embedding FROM {BACKUP_TABLE}"
    )
    op.execute(f"DROP TABLE {BACKUP_TABLE}")
