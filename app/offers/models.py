"""Modelos ORM de ofertas, versiones y fotos."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import OfferStatus, VersionReviewStatus
from app.db.base import Base

MAX_PHOTO_SIZE_BYTES = 2 * 1024 * 1024  # 2 MiB exactos (2,097,152 bytes)
MAX_PHOTOS_PER_VERSION = 10


class Offer(Base):
    """Entidad principal de oferta turística."""

    __tablename__ = "offers"
    __table_args__ = (
        Index(
            "ix_offers_visibility",
            "status",
            "municipality_id",
            "category_id",
            "offer_type",
            "event_validity",
        ),
        Index(
            "ix_offers_duplicate_lookup",
            "offer_type",
            "municipality_id",
            "name_normalized",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("provider_profiles.id"), nullable=False, index=True
    )
    offer_type: Mapped[str] = mapped_column(String(30), nullable=False)
    municipality_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("municipalities.id"), nullable=False
    )
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=OfferStatus.PENDIENTE, index=True
    )
    status_before_deactivation: Mapped[str | None] = mapped_column(String(20), nullable=True)
    event_validity: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_possible_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    name_normalized: Mapped[str] = mapped_column(String(255), nullable=False)
    published_version_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "offer_versions.id",
            use_alter=True,
            name="fk_offers_published_version_id",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    versions: Mapped[list["OfferVersion"]] = relationship(
        back_populates="offer",
        foreign_keys="OfferVersion.offer_id",
        order_by="OfferVersion.version_number",
    )
    published_version: Mapped["OfferVersion | None"] = relationship(
        foreign_keys=[published_version_id],
        post_update=True,
    )


class OfferVersion(Base):
    """Versión de contenido de una oferta (soporta revisión sin ocultar la aprobada)."""

    __tablename__ = "offer_versions"
    __table_args__ = (
        Index(
            "uq_offer_versions_single_pending",
            "offer_id",
            unique=True,
            postgresql_where=text("review_status = 'pendiente'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    offer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("offers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=VersionReviewStatus.PENDIENTE
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact: Mapped[str] = mapped_column(String(255), nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    map_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    schedule: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration: Mapped[str | None] = mapped_column(String(120), nullable=True)
    meeting_point: Mapped[str | None] = mapped_column(String(255), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    offer: Mapped[Offer] = relationship(
        back_populates="versions",
        foreign_keys=[offer_id],
    )
    photos: Mapped[list["OfferPhoto"]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="OfferPhoto.position",
    )


class OfferPhoto(Base):
    """Foto adjunta a una versión de oferta (solo `telegram_file_id`, máx. 10 y <= 2 MB)."""

    __tablename__ = "offer_photos"
    __table_args__ = (
        CheckConstraint(
            f"file_size_bytes > 0 AND file_size_bytes <= {MAX_PHOTO_SIZE_BYTES}",
            name="ck_offer_photos_size_limit",
        ),
        CheckConstraint(
            f"position >= 1 AND position <= {MAX_PHOTOS_PER_VERSION}",
            name="ck_offer_photos_position_range",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("offer_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    # `file_id` de Telegram por canal ("admin", "visitor"): cada bot tiene sus propios ids.
    # `telegram_file_id` es el original, válido solo en el bot de prestadores.
    file_ids_by_channel: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    version: Mapped[OfferVersion] = relationship(back_populates="photos")
