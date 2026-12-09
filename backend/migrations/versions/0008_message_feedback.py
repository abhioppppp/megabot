from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0008'
down_revision: str | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.add_column(sa.Column('feedback', sa.String(length=10), nullable=True))
        batch_op.create_check_constraint(
            op.f('ck_messages_feedback_allowed'), "feedback IN ('up', 'down')"
        )


def downgrade() -> None:
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_messages_feedback_allowed'), type_='check')
        batch_op.drop_column('feedback')
