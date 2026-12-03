"""Registro de visitas al detalle de ofertas (métricas para el panel de prestadores y admin)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Varias aperturas seguidas del mismo detalle cuentan como una sola visita.
REPEAT_WINDOW = timedelta(minutes=10)


class OfferView(Base):
    """Un visitante abrió el detalle de una oferta en el bot de visitantes."""

    __tablename__ = "offer_views"
    __table_args__ = (
        Index("ix_offer_views_offer_viewed_at", "offer_id", "viewed_at"),
        Index("ix_offer_views_viewed_at", "viewed_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    offer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("offers.id", ondelete="CASCADE"), nullable=False
    )
    visitor_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    viewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


async def record_offer_view(session: AsyncSession, offer_id: int, visitor_id: int) -> bool:
    """Guarda una visita; devuelve False si es una repetición reciente del mismo visitante."""
    since = datetime.now(UTC) - REPEAT_WINDOW
    recent = await session.execute(
        select(OfferView.id)
        .where(
            OfferView.offer_id == offer_id,
            OfferView.visitor_id == visitor_id,
            OfferView.viewed_at >= since,
        )
        .limit(1)
    )
    if recent.scalar_one_or_none() is not None:
        return False
    session.add(OfferView(offer_id=offer_id, visitor_id=visitor_id))
    await session.flush()
    return True
