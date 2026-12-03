"""Initial empty migration (Fase 1 - Cimientos).

Revision ID: 0001_initial_empty
Revises:
Create Date: 2026-12-01
"""

from collections.abc import Sequence

revision: str = "0001_initial_empty"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Migración inicial vacía; las tablas del dominio se agregan en Fase 2."""


def downgrade() -> None:
    """Revierte la migración inicial vacía."""
