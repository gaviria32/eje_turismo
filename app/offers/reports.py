"""Reportes de actividad para el administrador (RF-004, HU-08, AC: números = base de datos)."""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    EventValidityStatus,
    OfferStatus,
    OfferType,
    ProviderStatus,
    RequestStatus,
    UserRole,
    VersionReviewStatus,
)
from app.core.exceptions import permission_error
from app.offers.models import Offer, OfferVersion
from app.offers.requests.models import TouristRequest
from app.offers.taxonomy.models import Municipality
from app.users.models import ProviderProfile, User


@dataclass(frozen=True, slots=True)
class ActivityReport:
    """Métricas de actividad del portal."""

    total_offers: int
    approved_offers: int
    pending_offers: int
    pending_versions: int
    active_providers: int
    active_events: int
    total_requests: int
    offers_by_municipality: list[tuple[str, int]] = field(default_factory=list)
    requests_by_status: dict[str, int] = field(default_factory=dict)


class ReportService:
    """Consultas agregadas de solo lectura; solo accesibles al rol `admin`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _count(self, stmt: Any) -> int:
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def activity_report(self, actor_role: UserRole) -> ActivityReport:
        """Calcula el reporte de actividad (RF-004)."""
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")

        total_offers = await self._count(select(func.count(Offer.id)))
        approved = await self._count(
            select(func.count(Offer.id)).where(Offer.status == OfferStatus.APROBADA)
        )
        pending = await self._count(
            select(func.count(Offer.id)).where(Offer.status == OfferStatus.PENDIENTE)
        )
        has_pending_version = exists().where(
            OfferVersion.offer_id == Offer.id,
            OfferVersion.review_status == VersionReviewStatus.PENDIENTE,
        )
        pending_versions = await self._count(
            select(func.count(Offer.id)).where(
                and_(Offer.status == OfferStatus.APROBADA, has_pending_version)
            )
        )
        active_providers = await self._count(
            select(func.count(ProviderProfile.id))
            .join(User, ProviderProfile.user_id == User.id)
            .where(
                ProviderProfile.status == ProviderStatus.APROBADO,
                User.role == UserRole.PRESTADOR,
            )
        )
        active_events = await self._count(
            select(func.count(Offer.id)).where(
                Offer.offer_type == OfferType.EVENTO,
                Offer.status == OfferStatus.APROBADA,
                Offer.event_validity == EventValidityStatus.ACTIVA,
            )
        )
        total_requests = await self._count(select(func.count(TouristRequest.id)))

        by_municipality_rows = (
            await self._session.execute(
                select(Municipality.name, func.count(Offer.id))
                .outerjoin(Offer, Offer.municipality_id == Municipality.id)
                .group_by(Municipality.id, Municipality.name)
                .order_by(func.count(Offer.id).desc(), Municipality.name)
            )
        ).all()
        by_status_rows = (
            await self._session.execute(
                select(TouristRequest.status, func.count(TouristRequest.id)).group_by(
                    TouristRequest.status
                )
            )
        ).all()
        requests_by_status = {str(status): int(count) for status, count in by_status_rows}
        for status in RequestStatus:
            requests_by_status.setdefault(str(status), 0)

        return ActivityReport(
            total_offers=total_offers,
            approved_offers=approved,
            pending_offers=pending,
            pending_versions=pending_versions,
            active_providers=active_providers,
            active_events=active_events,
            total_requests=total_requests,
            offers_by_municipality=[
                (str(name), int(count)) for name, count in by_municipality_rows
            ],
            requests_by_status=requests_by_status,
        )
