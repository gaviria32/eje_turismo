"""Crea tablas offers, offer_versions y offer_photos con índices y restricciones.

Revision ID: 0004_offers_versions_photos
Revises: 0003_taxonomy
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_offers_versions_photos"
down_revision: str | Sequence[str] | None = "0003_taxonomy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "offers",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("provider_id", sa.BigInteger(), nullable=False),
        sa.Column("offer_type", sa.String(length=30), nullable=False),
        sa.Column("municipality_id", sa.BigInteger(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pendiente"),
        sa.Column("status_before_deactivation", sa.String(length=20), nullable=True),
        sa.Column("event_validity", sa.String(length=20), nullable=True),
        sa.Column(
            "is_possible_duplicate",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("name_normalized", sa.String(length=255), nullable=False),
        sa.Column("published_version_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"]),
        sa.ForeignKeyConstraint(["municipality_id"], ["municipalities.id"]),
        sa.ForeignKeyConstraint(["provider_id"], ["provider_profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_offers_provider_id", "offers", ["provider_id"])
    op.create_index("ix_offers_status", "offers", ["status"])
    op.create_index(
        "ix_offers_visibility",
        "offers",
        ["status", "municipality_id", "category_id", "offer_type", "event_validity"],
    )
    op.create_index(
        "ix_offers_duplicate_lookup",
        "offers",
        ["offer_type", "municipality_id", "name_normalized"],
    )

    op.create_table(
        "offer_versions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("offer_id", sa.BigInteger(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "review_status",
            sa.String(length=20),
            nullable=False,
            server_default="pendiente",
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("name_en", sa.String(length=255), nullable=True),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("contact", sa.String(length=255), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("map_url", sa.String(length=500), nullable=True),
        sa.Column("schedule", sa.String(length=255), nullable=True),
        sa.Column("duration", sa.String(length=120), nullable=True),
        sa.Column("meeting_point", sa.String(length=255), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["offer_id"], ["offers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_offer_versions_offer_id", "offer_versions", ["offer_id"])
    op.create_index(
        "uq_offer_versions_single_pending",
        "offer_versions",
        ["offer_id"],
        unique=True,
        postgresql_where=sa.text("review_status = 'pendiente'"),
    )

    op.create_foreign_key(
        "fk_offers_published_version_id",
        "offers",
        "offer_versions",
        ["published_version_id"],
        ["id"],
    )

    op.create_table(
        "offer_photos",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_file_id", sa.String(length=255), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "file_size_bytes > 0 AND file_size_bytes <= 2097152",
            name="ck_offer_photos_size_limit",
        ),
        sa.CheckConstraint(
            "position >= 1 AND position <= 10",
            name="ck_offer_photos_position_range",
        ),
        sa.ForeignKeyConstraint(["version_id"], ["offer_versions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_offer_photos_version_id", "offer_photos", ["version_id"])


def downgrade() -> None:
    op.drop_index("ix_offer_photos_version_id", table_name="offer_photos")
    op.drop_table("offer_photos")
    op.drop_constraint("fk_offers_published_version_id", "offers", type_="foreignkey")
    op.drop_index("uq_offer_versions_single_pending", table_name="offer_versions")
    op.drop_index("ix_offer_versions_offer_id", table_name="offer_versions")
    op.drop_table("offer_versions")
    op.drop_index("ix_offers_duplicate_lookup", table_name="offers")
    op.drop_index("ix_offers_visibility", table_name="offers")
    op.drop_index("ix_offers_status", table_name="offers")
    op.drop_index("ix_offers_provider_id", table_name="offers")
    op.drop_table("offers")
