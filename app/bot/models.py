"""Modelo ORM para persistencia de estados FSM de aiogram en PostgreSQL."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FSMState(Base):
    """Estado y datos temporales de formularios conversacionales (expira tras 24 h)."""

    __tablename__ = "fsm_states"
    __table_args__ = (Index("ix_fsm_states_updated_at", "updated_at"),)

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    state: Mapped[str | None] = mapped_column(String(255), nullable=True)
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
