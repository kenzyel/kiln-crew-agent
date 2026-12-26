"""Preserve group settings and the membership used to start workflows."""

import sqlalchemy as sa
from alembic import op

revision = "0007_group_policy"
down_revision = "0006_groups"


def upgrade() -> None:
    for field in ("pinned", "archived"):
        op.add_column(
            "conversations",
            sa.Column(field, sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    op.add_column("workflows", sa.Column("member_snapshot", sa.JSON(), nullable=True))
    op.execute("""UPDATE workflows SET member_snapshot =
        (SELECT member_ids FROM conversations WHERE conversations.id = workflows.conversation_id)""")


def downgrade() -> None:
    op.drop_column("workflows", "member_snapshot")
    op.drop_column("conversations", "archived")
    op.drop_column("conversations", "pinned")
