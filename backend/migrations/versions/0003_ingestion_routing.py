from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DROP_FTS_TRIGGERS: tuple[str, ...] = (
    "DROP TRIGGER IF EXISTS chunks_fts_after_insert",
    "DROP TRIGGER IF EXISTS chunks_fts_after_delete",
    "DROP TRIGGER IF EXISTS chunks_fts_after_update",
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
    "INSERT INTO chunks_fts(chunks_fts) VALUES ('delete-all')",
    "INSERT INTO chunks_fts(rowid, content) SELECT id, content FROM chunks WHERE parent_chunk_id IS NOT NULL",
)

ALL_ROWS_FTS_TRIGGERS: tuple[str, ...] = (
    """
    CREATE TRIGGER chunks_fts_after_insert AFTER INSERT ON chunks BEGIN
        INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
    END
    """,
    """
    CREATE TRIGGER chunks_fts_after_delete AFTER DELETE ON chunks BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.id, old.content);
    END
    """,
    """
    CREATE TRIGGER chunks_fts_after_update AFTER UPDATE OF content ON chunks BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.id, old.content);
        INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
    END
    """,
    "INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')",
)


def upgrade() -> None:
    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('route_override', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('ingestion_log', sa.JSON(), nullable=True))
        batch_op.create_check_constraint(
            op.f('ck_documents_route_override_allowed'),
            "route_override IN ('structured', 'unstructured')",
        )
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('log', sa.JSON(), nullable=True))
    for statement in (*DROP_FTS_TRIGGERS, *CHILD_ONLY_FTS_TRIGGERS):
        op.execute(statement)


def downgrade() -> None:
    for statement in (*DROP_FTS_TRIGGERS, *ALL_ROWS_FTS_TRIGGERS):
        op.execute(statement)
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_column('log')
    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_documents_route_override_allowed'), type_='check')
        batch_op.drop_column('ingestion_log')
        batch_op.drop_column('route_override')
