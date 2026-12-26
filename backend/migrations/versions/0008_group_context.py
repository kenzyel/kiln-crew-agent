"""Store explicit group notes and workflow limits."""
import sqlalchemy as sa
from alembic import op

revision = "0008_group_context"
down_revision = "0007_group_policy"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("group_memory", sa.String(), nullable=False, server_default=""))
    op.add_column("conversations", sa.Column("step_limit", sa.Integer(), nullable=False, server_default="12"))


def downgrade() -> None:
    op.drop_column("conversations", "step_limit")
    op.drop_column("conversations", "group_memory")
