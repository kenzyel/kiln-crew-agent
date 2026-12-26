"""Keep Studio group identity separate from model context."""
import sqlalchemy as sa
from alembic import op

revision = "0009_studio_identity"
down_revision = "0008_group_context"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default="1"))
    op.add_column("conversations", sa.Column("context_limit", sa.Integer(), nullable=True))
    for field in ("initials", "description"):
        op.add_column("conversations", sa.Column(field, sa.String(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("conversations", "context_limit")
    op.drop_column("conversations", "memory_enabled")
    for field in ("description", "initials"):
        op.drop_column("conversations", field)
