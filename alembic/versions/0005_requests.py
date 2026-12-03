"""Crea tabla requests con índices en offer_id y visitor_id.

Revision ID: 0005_requests
Revises: 0004_offers_versions_photos
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_requests"
down_revision: str | Sequence[str] | None = "0004_offers_versions_photos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "requests",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("offer_id", sa.BigInteger(), nullable=False),
        sa.Column("visitor_id", sa.BigInteger(), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column(
            "share_username",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="nueva"),
        sa.Column("response_text", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["offer_id"], ["offers.id"]),
        sa.ForeignKeyConstraint(["visitor_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_requests_offer_id", "requests", ["offer_id"])
    op.create_index("ix_requests_visitor_id", "requests", ["visitor_id"])


def downgrade() -> None:
    op.drop_index("ix_requests_visitor_id", table_name="requests")
    op.drop_index("ix_requests_offer_id", table_name="requests")
    op.drop_table("requests")
