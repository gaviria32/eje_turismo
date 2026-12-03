"""Modelo ORM de solicitudes de visitantes sobre ofertas aprobadas."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import RequestStatus, RequestType
from app.db.base import Base


class TouristRequest(Base):
    """Solicitud de información o reserva creada por un visitante (RF-012, RF-014)."""

    __tablename__ = "requests"
    __table_args__ = (
        CheckConstraint(
            "party_size IS NULL OR (party_size >= 1 AND party_size <= 100)",
            name="ck_requests_party_size",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    offer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("offers.id"), nullable=False, index=True
    )
    visitor_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    share_username: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Interés en reservar: el prestador confirma por el chat (no hay motor de reservas).
    request_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default=RequestType.INFORMACION, server_default="informacion"
    )
    reservation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    party_size: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=RequestStatus.NUEVA)
    response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
