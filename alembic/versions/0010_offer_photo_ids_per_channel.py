"""Agrega offer_photos.file_ids_by_channel: file_id de cada foto por bot.

Los `file_id` de Telegram solo son válidos en el bot que los recibió. Las fotos llegan por el bot
de prestadores; para mostrarlas en los bots admin y visitante se suben una vez y se guarda aquí
el `file_id` resultante de cada bot.

Revision ID: 0010_offer_photo_ids_per_channel
Revises: 0009_multibot_user_channel
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_offer_photo_ids_per_channel"
down_revision: str | Sequence[str] | None = "0009_multibot_user_channel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "offer_photos",
        sa.Column(
            "file_ids_by_channel",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("offer_photos", "file_ids_by_channel")
