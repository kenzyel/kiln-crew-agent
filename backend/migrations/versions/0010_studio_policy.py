"""Persist per-group routing and permissions without changing legacy defaults."""
import sqlalchemy as sa
from alembic import op

revision = "0010_studio_policy"
down_revision = "0009_studio_identity"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("policy", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("projects", sa.Column("read_enabled", sa.Boolean(), nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("projects", "read_enabled")
    op.drop_column("conversations", "policy")
