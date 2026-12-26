"""Phase 6 cloud & hybrid routing: cloud_providers, project local_only, and usage routing fields.

Revision ID: 0005_phase_6_cloud_hybrid
Revises: 0004_phase_5_coding_workspace
Create Date: 2026-12-19 21:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase_6_cloud_hybrid"
down_revision: str | None = "0004_phase_5_coding_workspace"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cloud_providers",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False, unique=True),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("provider_type", sa.String(), nullable=False),
        sa.Column("api_base", sa.String(), nullable=True),
        sa.Column("default_model", sa.String(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("secret_ref", sa.String(), nullable=False),
        sa.Column("key_hint", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
    )
    op.create_index("ix_cloud_providers_name_unique", "cloud_providers", ["name"], unique=True)
    op.create_index("ix_cloud_providers_enabled", "cloud_providers", ["enabled"])

    with op.batch_alter_table("projects") as batch_op:
        batch_op.add_column(
            sa.Column("local_only", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    with op.batch_alter_table("model_usage") as batch_op:
        batch_op.add_column(sa.Column("routing_mode", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("routing_reason", sa.String(), nullable=True))
        batch_op.add_column(
            sa.Column("fallback_used", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column("cost_is_estimated", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("model_usage") as batch_op:
        batch_op.drop_column("cost_is_estimated")
        batch_op.drop_column("fallback_used")
        batch_op.drop_column("routing_reason")
        batch_op.drop_column("routing_mode")

    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_column("local_only")

    op.drop_index("ix_cloud_providers_enabled", table_name="cloud_providers")
    op.drop_index("ix_cloud_providers_name_unique", table_name="cloud_providers")
    op.drop_table("cloud_providers")
