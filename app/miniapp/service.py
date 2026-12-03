"""Datos de solo lectura para los paneles de la Mini App (visitante, prestador, admin).

Cada método devuelve únicamente lo que su rol puede ver:
- Visitante: sus propias solicitudes y visitas, y el catálogo público.
- Prestador: métricas de SUS ofertas. De los visitantes ve el nombre público de quien le
  escribió (como en /solicitudes) y su @usuario solo si lo autorizó; las visitas son conteos.
- Admin: totales de todo el sistema y la auditoría reciente.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.core.enums import (
    OfferStatus,
    OfferType,
    ProviderStatus,
    RequestStatus,
    UserRole,
)
from app.offers.models import Offer, OfferVersion
from app.offers.requests.models import TouristRequest
from app.offers.service import build_visible_offers_query
from app.offers.taxonomy.models import Municipality
from app.offers.views import OfferView
from app.users.models import ProviderProfile, User

BOGOTA = ZoneInfo("America/Bogota")
SERIES_DAYS = 30


def _today() -> date:
    return datetime.now(BOGOTA).date()


def _since_utc(days: int) -> datetime:
    start_local = datetime.combine(_today() - timedelta(days=days - 1), datetime.min.time())
    return start_local.replace(tzinfo=BOGOTA).astimezone(UTC)


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(BOGOTA).isoformat(timespec="minutes") if value else None


def _reservation(req: TouristRequest) -> dict[str, Any]:
    """Tipo de solicitud y datos de reserva (si los hay) para las listas del panel."""
    return {
        "request_type": req.request_type,
        "reservation_date": req.reservation_date.isoformat() if req.reservation_date else None,
        "party_size": req.party_size,
    }


def _as_int(value: object) -> int:
    """Conteos SQL (`count(*)`) llegan tipados como `object`; siempre son enteros."""
    return int(value) if isinstance(value, int) else 0


def _empty_series(days: int = SERIES_DAYS) -> dict[str, int]:
    first = _today() - timedelta(days=days - 1)
    return {(first + timedelta(days=i)).isoformat(): 0 for i in range(days)}


async def _daily_counts(session: AsyncSession, stmt: Select[Any]) -> dict[str, int]:
    """`stmt` debe seleccionar una sola columna de fecha-hora; se agrupa por día de Bogotá."""
    series = _empty_series()
    rows = (await session.execute(stmt)).scalars().all()
    for moment in rows:
        key = moment.astimezone(BOGOTA).date().isoformat()
        if key in series:
            series[key] += 1
    return series


async def offer_names(
    session: AsyncSession, offer_ids: Sequence[int], language: str | None = "es"
) -> dict[int, str]:
    """Nombre vigente de cada oferta: el publicado o, si no hay, el de la última versión."""
    ids = list({int(i) for i in offer_ids})
    if not ids:
        return {}
    english = language == "en"
    names: dict[int, str] = {}
    versions = await session.execute(
        select(OfferVersion.offer_id, OfferVersion.name, OfferVersion.name_en)
        .where(OfferVersion.offer_id.in_(ids))
        .order_by(OfferVersion.offer_id, OfferVersion.version_number)
    )
    for offer_id, name, name_en in versions.all():
        names[int(offer_id)] = str((english and name_en) or name)
    published = await session.execute(
        select(Offer.id, OfferVersion.name, OfferVersion.name_en)
        .join(OfferVersion, Offer.published_version_id == OfferVersion.id)
        .where(Offer.id.in_(ids))
    )
    for offer_id, name, name_en in published.all():
        names[int(offer_id)] = str((english and name_en) or name)
    return names


class DashboardService:
    """Construye el contenido de cada panel."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------ visitante
    async def visitor(self, user: User) -> dict[str, Any]:
        session = self._session
        lang = user.language
        requests = (
            (
                await session.execute(
                    select(TouristRequest)
                    .where(TouristRequest.visitor_id == user.id)
                    .order_by(TouristRequest.created_at.desc())
                    .limit(20)
                )
            )
            .scalars()
            .all()
        )
        status_counts = Counter(r.status for r in requests)
        total_requests = (
            await session.execute(
                select(func.count(TouristRequest.id)).where(TouristRequest.visitor_id == user.id)
            )
        ).scalar_one()

        viewed_rows = (
            await session.execute(
                select(OfferView.offer_id, func.max(OfferView.viewed_at).label("last"))
                .where(OfferView.visitor_id == user.id)
                .group_by(OfferView.offer_id)
                .order_by(func.max(OfferView.viewed_at).desc())
                .limit(8)
            )
        ).all()

        visible = build_visible_offers_query().subquery()
        by_type = (
            await session.execute(
                select(visible.c.offer_type, func.count()).group_by(visible.c.offer_type)
            )
        ).all()

        events_stmt = (
            build_visible_offers_query(offer_type=OfferType.EVENTO)
            .add_columns(OfferVersion.start_date, OfferVersion.end_date, Municipality.name)
            .order_by(None)
            .order_by(OfferVersion.start_date.asc())
            .limit(5)
        )
        events = (await session.execute(events_stmt)).all()

        names = await offer_names(
            session,
            [r.offer_id for r in requests]
            + [int(v[0]) for v in viewed_rows]
            + [int(e[0].id) for e in events],
            lang,
        )
        return {
            "kpis": {
                "requests_total": int(total_requests),
                "requests_answered": status_counts[RequestStatus.RESPONDIDA]
                + status_counts[RequestStatus.CERRADA],
                "requests_pending": status_counts[RequestStatus.NUEVA],
                "offers_viewed": len(viewed_rows),
            },
            "requests": [
                {
                    "offer": names.get(r.offer_id, ""),
                    "status": r.status,
                    "created_at": _iso(r.created_at),
                    "message": r.message,
                    "response": r.response_text,
                    **_reservation(r),
                }
                for r in requests
            ],
            "recently_viewed": [
                {"offer": names.get(int(offer_id), ""), "viewed_at": _iso(last)}
                for offer_id, last in viewed_rows
            ],
            "catalog_by_type": {str(t): _as_int(c) for t, c in by_type},
            "upcoming_events": [
                {
                    "offer": names.get(int(row[0].id), ""),
                    "municipality": row[3],
                    "start_date": row[1].isoformat() if row[1] else None,
                    "end_date": row[2].isoformat() if row[2] else None,
                }
                for row in events
            ],
        }

    # ------------------------------------------------------------------ prestador
    async def provider(self, user: User, profile: ProviderProfile) -> dict[str, Any]:
        session = self._session
        lang = user.language
        offers = (
            (
                await session.execute(
                    select(Offer).where(Offer.provider_id == profile.id).order_by(Offer.id)
                )
            )
            .scalars()
            .all()
        )
        offer_ids = [o.id for o in offers]
        names = await offer_names(session, offer_ids, lang)
        since = _since_utc(SERIES_DAYS)

        views_total: dict[int, int] = {}
        views_30: dict[int, int] = {}
        requests_by_offer: dict[int, int] = {}
        pending_by_offer: dict[int, int] = {}
        unique_30 = 0
        daily_views = _empty_series()
        daily_requests = _empty_series()
        answered: list[TouristRequest] = []
        recent: list[dict[str, Any]] = []
        total_requests = 0

        if offer_ids:
            for offer_id, total, recent_count in (
                await session.execute(
                    select(
                        OfferView.offer_id,
                        func.count(OfferView.id),
                        func.count(OfferView.id).filter(OfferView.viewed_at >= since),
                    )
                    .where(OfferView.offer_id.in_(offer_ids))
                    .group_by(OfferView.offer_id)
                )
            ).all():
                views_total[int(offer_id)] = int(total)
                views_30[int(offer_id)] = int(recent_count)
            unique_30 = int(
                (
                    await session.execute(
                        select(func.count(distinct(OfferView.visitor_id))).where(
                            OfferView.offer_id.in_(offer_ids), OfferView.viewed_at >= since
                        )
                    )
                ).scalar_one()
            )
            daily_views = await _daily_counts(
                session,
                select(OfferView.viewed_at).where(
                    OfferView.offer_id.in_(offer_ids), OfferView.viewed_at >= since
                ),
            )
            daily_requests = await _daily_counts(
                session,
                select(TouristRequest.created_at).where(
                    TouristRequest.offer_id.in_(offer_ids), TouristRequest.created_at >= since
                ),
            )
            all_requests = (
                (
                    await session.execute(
                        select(TouristRequest).where(TouristRequest.offer_id.in_(offer_ids))
                    )
                )
                .scalars()
                .all()
            )
            total_requests = len(all_requests)
            for req in all_requests:
                requests_by_offer[req.offer_id] = requests_by_offer.get(req.offer_id, 0) + 1
                if req.status == RequestStatus.NUEVA:
                    pending_by_offer[req.offer_id] = pending_by_offer.get(req.offer_id, 0) + 1
                if req.answered_at is not None:
                    answered.append(req)

            recent_rows = (
                await session.execute(
                    select(TouristRequest, User.public_name, User.username)
                    .join(User, TouristRequest.visitor_id == User.id)
                    .where(TouristRequest.offer_id.in_(offer_ids))
                    .order_by(TouristRequest.created_at.desc())
                    .limit(10)
                )
            ).all()
            recent = [
                {
                    "offer": names.get(req.offer_id, ""),
                    "visitor": public_name,
                    "username": username if (req.share_username and username) else None,
                    "message": req.message[:160],
                    "status": req.status,
                    "created_at": _iso(req.created_at),
                    **_reservation(req),
                }
                for req, public_name, username in recent_rows
            ]

        response_hours = (
            round(
                sum(
                    (r.answered_at - r.created_at).total_seconds()
                    for r in answered
                    if r.answered_at
                )
                / len(answered)
                / 3600,
                1,
            )
            if answered
            else None
        )
        return {
            "company": profile.company_name,
            "provider_status": profile.status,
            "kpis": {
                "offers_published": sum(1 for o in offers if o.status == OfferStatus.APROBADA),
                "offers_total": len(offers),
                "views_30d": sum(views_30.values()),
                "unique_visitors_30d": unique_30,
                "requests_total": total_requests,
                "requests_pending": sum(pending_by_offer.values()),
                "response_rate": round(100 * len(answered) / total_requests)
                if total_requests
                else None,
                "avg_response_hours": response_hours,
            },
            "daily": {
                "labels": list(daily_views),
                "views": list(daily_views.values()),
                "requests": list(daily_requests.values()),
            },
            "offers": [
                {
                    "id": o.id,
                    "name": names.get(o.id, ""),
                    "type": o.offer_type,
                    "status": o.status,
                    "views_30d": views_30.get(o.id, 0),
                    "views_total": views_total.get(o.id, 0),
                    "requests": requests_by_offer.get(o.id, 0),
                    "requests_pending": pending_by_offer.get(o.id, 0),
                }
                for o in offers
            ],
            "recent_requests": recent,
        }

    # ------------------------------------------------------------------ admin
    async def admin(self, language: str | None) -> dict[str, Any]:
        session = self._session
        since = _since_utc(SERIES_DAYS)

        async def grouped(column: Any) -> dict[str, int]:
            rows = (await session.execute(select(column, func.count()).group_by(column))).all()
            return {str(k): _as_int(v) for k, v in rows}

        offers_by_status = await grouped(Offer.status)
        offers_by_type = await grouped(Offer.offer_type)
        providers_by_status = await grouped(ProviderProfile.status)
        requests_by_status = await grouped(TouristRequest.status)
        users_by_channel = await grouped(User.channel)

        by_municipality = (
            await session.execute(
                select(Municipality.name, func.count(Offer.id))
                .join(Offer, Offer.municipality_id == Municipality.id)
                .where(Offer.status == OfferStatus.APROBADA)
                .group_by(Municipality.name)
                .order_by(func.count(Offer.id).desc())
            )
        ).all()

        views_30 = int(
            (
                await session.execute(
                    select(func.count(OfferView.id)).where(OfferView.viewed_at >= since)
                )
            ).scalar_one()
        )
        unique_30 = int(
            (
                await session.execute(
                    select(func.count(distinct(OfferView.visitor_id))).where(
                        OfferView.viewed_at >= since
                    )
                )
            ).scalar_one()
        )
        daily_views = await _daily_counts(
            session, select(OfferView.viewed_at).where(OfferView.viewed_at >= since)
        )
        daily_requests = await _daily_counts(
            session, select(TouristRequest.created_at).where(TouristRequest.created_at >= since)
        )
        daily_offers = await _daily_counts(
            session, select(Offer.created_at).where(Offer.created_at >= since)
        )

        top_rows = (
            await session.execute(
                select(OfferView.offer_id, func.count(OfferView.id).label("views"))
                .where(OfferView.viewed_at >= since)
                .group_by(OfferView.offer_id)
                .order_by(func.count(OfferView.id).desc())
                .limit(5)
            )
        ).all()
        top_ids = [int(r[0]) for r in top_rows]
        top_requests: dict[int, int] = {}
        if top_ids:
            top_requests = {
                int(k): int(v)
                for k, v in (
                    await session.execute(
                        select(TouristRequest.offer_id, func.count())
                        .where(TouristRequest.offer_id.in_(top_ids))
                        .group_by(TouristRequest.offer_id)
                    )
                ).all()
            }
        names = await offer_names(session, top_ids, language)

        audit = (
            (await session.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(10)))
            .scalars()
            .all()
        )
        return {
            "kpis": {
                "offers_pending": offers_by_status.get(OfferStatus.PENDIENTE, 0),
                "offers_published": offers_by_status.get(OfferStatus.APROBADA, 0),
                "providers_pending": providers_by_status.get(ProviderStatus.PENDIENTE, 0),
                "providers_active": providers_by_status.get(ProviderStatus.APROBADO, 0),
                "requests_total": sum(requests_by_status.values()),
                "views_30d": views_30,
                "unique_visitors_30d": unique_30,
                "visitors_total": users_by_channel.get("visitor", 0),
            },
            "offers_by_status": offers_by_status,
            "offers_by_type": offers_by_type,
            "offers_by_municipality": {str(n): int(c) for n, c in by_municipality},
            "providers_by_status": providers_by_status,
            "requests_by_status": requests_by_status,
            "daily": {
                "labels": list(daily_views),
                "views": list(daily_views.values()),
                "requests": list(daily_requests.values()),
                "offers": list(daily_offers.values()),
            },
            "top_offers": [
                {
                    "name": names.get(offer_id, ""),
                    "views": int(views),
                    "requests": top_requests.get(offer_id, 0),
                }
                for offer_id, views in top_rows
            ],
            "audit": [
                {
                    "at": _iso(a.created_at),
                    "entity": a.entity_type,
                    "entity_id": a.entity_id,
                    "from": a.from_state,
                    "to": a.to_state,
                    "actor": a.actor_type,
                }
                for a in audit
            ],
        }


def role_kind(user: User) -> str:
    """Tipo de panel según el rol del usuario en su canal."""
    if user.role == UserRole.ADMIN:
        return "admin"
    if user.role == UserRole.PRESTADOR:
        return "provider"
    return "visitor"
