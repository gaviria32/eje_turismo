"""Hace users.language nullable y crea tabla fsm_states.

Revision ID: 0007_users_language_and_fsm_states
Revises: 0006_audit_log_and_immutability
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_language_and_fsm_states"
down_revision: str | Sequence[str] | None = "0006_audit_log_and_immutability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "language",
        existing_type=sa.String(length=5),
        nullable=True,
        server_default=None,
    )

    op.create_table(
        "fsm_states",
        sa.Column("key", sa.String(length=255), nullable=False),
        sa.Column("state", sa.String(length=255), nullable=True),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index("ix_fsm_states_updated_at", "fsm_states", ["updated_at"])


def downgrade() -> None:
    op.drop_index("ix_fsm_states_updated_at", table_name="fsm_states")
    op.drop_table("fsm_states")
    op.execute("UPDATE users SET language = 'es' WHERE language IS NULL;")
    op.alter_column(
        "users",
        "language",
        existing_type=sa.String(length=5),
        nullable=False,
        server_default="es",
    )
