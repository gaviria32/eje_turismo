"""Hace nullable phone, email y offer_type en provider_profiles e indexa status.

Revision ID: 0008_provider_nullable_fields
Revises: 0007_language_and_fsm_states
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_provider_nullable_fields"
down_revision: str | Sequence[str] | None = "0007_language_and_fsm_states"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "provider_profiles",
        "offer_type",
        existing_type=sa.String(length=30),
        nullable=True,
    )
    op.alter_column(
        "provider_profiles",
        "phone",
        existing_type=sa.String(length=50),
        nullable=True,
    )
    op.alter_column(
        "provider_profiles",
        "email",
        existing_type=sa.String(length=255),
        nullable=True,
    )
    op.create_index("ix_provider_profiles_status", "provider_profiles", ["status"])


def downgrade() -> None:
    op.drop_index("ix_provider_profiles_status", table_name="provider_profiles")
    op.execute("UPDATE provider_profiles SET offer_type = 'alojamiento' WHERE offer_type IS NULL;")
    op.execute("UPDATE provider_profiles SET phone = '' WHERE phone IS NULL;")
    op.execute("UPDATE provider_profiles SET email = '' WHERE email IS NULL;")
    op.alter_column(
        "provider_profiles",
        "email",
        existing_type=sa.String(length=255),
        nullable=False,
    )
    op.alter_column(
        "provider_profiles",
        "phone",
        existing_type=sa.String(length=50),
        nullable=False,
    )
    op.alter_column(
        "provider_profiles",
        "offer_type",
        existing_type=sa.String(length=30),
        nullable=False,
    )
