"""Agrega a requests el tipo (información / reserva), la fecha y el número de personas.

Revision ID: 0013_request_type_reservation
Revises: 0012_offer_views
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_request_type_reservation"
down_revision: str | Sequence[str] | None = "0012_offer_views"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "requests",
        sa.Column(
            "request_type", sa.String(length=20), server_default="informacion", nullable=False
        ),
    )
    op.add_column("requests", sa.Column("reservation_date", sa.Date(), nullable=True))
    op.add_column("requests", sa.Column("party_size", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        "ck_requests_party_size",
        "requests",
        "party_size IS NULL OR (party_size >= 1 AND party_size <= 100)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_requests_party_size", "requests", type_="check")
    op.drop_column("requests", "party_size")
    op.drop_column("requests", "reservation_date")
    op.drop_column("requests", "request_type")
