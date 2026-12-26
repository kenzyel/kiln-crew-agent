"""Store the fixed roster of each group conversation."""
import sqlalchemy as sa
from alembic import op

revision = "0006_groups"
down_revision = "0005_phase_6_cloud_hybrid"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("member_ids", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("conversations", "member_ids")
