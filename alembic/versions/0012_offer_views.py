"""Crea offer_views: visitas al detalle de ofertas para los paneles (Mini App).

Revision ID: 0012_offer_views
Revises: 0011_ai_conversations
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_offer_views"
down_revision: str | Sequence[str] | None = "0011_ai_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "offer_views",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("offer_id", sa.BigInteger(), nullable=False),
        sa.Column("visitor_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "viewed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["offer_id"], ["offers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["visitor_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_offer_views_offer_viewed_at", "offer_views", ["offer_id", "viewed_at"])
    op.create_index("ix_offer_views_viewed_at", "offer_views", ["viewed_at"])
    op.create_index("ix_offer_views_visitor_id", "offer_views", ["visitor_id"])


def downgrade() -> None:
    op.drop_index("ix_offer_views_visitor_id", table_name="offer_views")
    op.drop_index("ix_offer_views_viewed_at", table_name="offer_views")
    op.drop_index("ix_offer_views_offer_viewed_at", table_name="offer_views")
    op.drop_table("offer_views")
