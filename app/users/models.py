"""Modelos ORM del módulo de usuarios y prestadores."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.db.base import Base


class User(Base):
    """Usuario identificado por `(channel, telegram_id)` (RNF-001, Fase 4.5)."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("channel", "telegram_id", name="uq_users_channel_telegram_id"),
        CheckConstraint(
            "channel IN ('admin', 'provider', 'visitor')",
            name="ck_users_channel_valid",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(
        String(20), nullable=False, default=BotChannel.VISITOR
    )
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=UserRole.VISITANTE)
    language: Mapped[str | None] = mapped_column(String(5), nullable=True, default=None)
    public_name: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    provider_profile: Mapped["ProviderProfile | None"] = relationship(
        back_populates="user", uselist=False
    )


class ProviderProfile(Base):
    """Perfil de prestador turístico asociado a un usuario."""

    __tablename__ = "provider_profiles"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    offer_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ProviderStatus.PENDIENTE, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="provider_profile")
