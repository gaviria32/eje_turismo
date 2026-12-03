"""Agrega users.channel, backfill y unicidad (channel, telegram_id).

Revision ID: 0009_multibot_user_channel
Revises: 0008_provider_nullable_fields
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_multibot_user_channel"
down_revision: str | Sequence[str] | None = "0008_provider_nullable_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("channel", sa.String(length=20), nullable=True))
    op.execute(
        """
        UPDATE users SET channel = CASE
            WHEN role = 'admin' THEN 'admin'
            WHEN role = 'prestador' THEN 'provider'
            ELSE 'visitor'
        END;
        """
    )
    op.alter_column("users", "channel", existing_type=sa.String(length=20), nullable=False)
    op.create_check_constraint(
        "ck_users_channel_valid",
        "users",
        "channel IN ('admin', 'provider', 'visitor')",
    )

    op.drop_index("ix_users_telegram_id", table_name="users")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_telegram_id_key;")
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"], unique=False)
    op.create_unique_constraint("uq_users_channel_telegram_id", "users", ["channel", "telegram_id"])

    # Limpia cualquier clave FSM heredada sin formato completo con bot_id
    op.execute("DELETE FROM fsm_states WHERE key NOT LIKE '%:%:%:%';")


def downgrade() -> None:
    conn = op.get_bind()
    duplicates = conn.execute(
        sa.text(
            "SELECT telegram_id FROM users GROUP BY telegram_id HAVING COUNT(*) > 1 LIMIT 1;"
        )
    ).fetchone()
    if duplicates is not None:
        raise RuntimeError(
            "No se puede revertir migración 0009: existen telegram_id repetidos entre canales"
        )

    op.drop_constraint("uq_users_channel_telegram_id", "users", type_="unique")
    op.drop_index("ix_users_telegram_id", table_name="users")
    op.create_unique_constraint("users_telegram_id_key", "users", ["telegram_id"])
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"], unique=True)

    op.drop_constraint("ck_users_channel_valid", "users", type_="check")
    op.drop_column("users", "channel")
