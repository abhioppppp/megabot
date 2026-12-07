from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'answer_cache',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('cache_key', sa.String(length=64), nullable=False),
        sa.Column('scope_hash', sa.String(length=64), nullable=False),
        sa.Column('mode', sa.String(length=20), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('route', sa.String(length=20), nullable=True),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('citations', sa.JSON(), nullable=True),
        sa.Column('extra', sa.JSON(), nullable=True),
        sa.Column('embedding', sa.JSON(), nullable=True),
        sa.Column('embedding_model', sa.String(length=200), nullable=True),
        sa.Column('requests_spent', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'], name=op.f('fk_answer_cache_user_id_users'), ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_answer_cache')),
        sa.UniqueConstraint('cache_key', name=op.f('uq_answer_cache_cache_key')),
    )
    with op.batch_alter_table('answer_cache', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_answer_cache_user_id'), ['user_id'], unique=False)
        batch_op.create_index(
            batch_op.f('ix_answer_cache_user_id_scope_hash_mode'), ['user_id', 'scope_hash', 'mode'], unique=False
        )

    with op.batch_alter_table('threads', schema=None) as batch_op:
        batch_op.add_column(sa.Column('summary', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('summarized_count', sa.Integer(), server_default='0', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('threads', schema=None) as batch_op:
        batch_op.drop_column('summarized_count')
        batch_op.drop_column('summary')

    with op.batch_alter_table('answer_cache', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_answer_cache_user_id_scope_hash_mode'))
        batch_op.drop_index(batch_op.f('ix_answer_cache_user_id'))

    op.drop_table('answer_cache')
