from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENTITY_TYPE_CHECK = "type IN ('person', 'organisation', 'product', 'place', 'event', 'work')"
JOB_KIND_CHECK = "kind IN ('ingest', 'entities')"


def upgrade() -> None:
    op.create_table(
        'entities',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('normalized_name', sa.Text(), nullable=False),
        sa.Column('type', sa.String(length=20), nullable=False),
        sa.CheckConstraint(ENTITY_TYPE_CHECK, name=op.f('ck_entities_type_allowed')),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'], name=op.f('fk_entities_user_id_users'), ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_entities')),
        sa.UniqueConstraint('user_id', 'normalized_name', name=op.f('uq_entities_user_id_normalized_name')),
        sqlite_autoincrement=True,
    )
    op.create_table(
        'chunk_entities',
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('chunk_id', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ['chunk_id'], ['chunks.id'], name=op.f('fk_chunk_entities_chunk_id_chunks'), ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['entity_id'], ['entities.id'], name=op.f('fk_chunk_entities_entity_id_entities'), ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'], name=op.f('fk_chunk_entities_user_id_users'), ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('chunk_id', 'entity_id', name=op.f('pk_chunk_entities')),
    )
    op.create_index(
        op.f('ix_chunk_entities_entity_id_chunk_id'), 'chunk_entities', ['entity_id', 'chunk_id'], unique=False
    )
    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('entities_version', sa.String(length=32), nullable=True))
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(length=20), server_default='ingest', nullable=False))
        batch_op.create_check_constraint(op.f('ck_jobs_kind_allowed'), JOB_KIND_CHECK)


def downgrade() -> None:
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_jobs_kind_allowed'), type_='check')
        batch_op.drop_column('kind')
    with op.batch_alter_table('documents', schema=None) as batch_op:
        batch_op.drop_column('entities_version')
    op.drop_index(op.f('ix_chunk_entities_entity_id_chunk_id'), table_name='chunk_entities')
    op.drop_table('chunk_entities')
    op.drop_table('entities')
