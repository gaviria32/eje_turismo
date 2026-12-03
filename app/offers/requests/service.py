"""Servicio de dominio para solicitudes de visitantes sobre ofertas aprobadas.

Trazabilidad: RF-012, RF-014, BR-007, BR-008, BR-014, HU-13, HU-19, A5.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.audit.service import AuditService
from app.core.enums import (
    ActorType,
    AuditEntityType,
    ProviderStatus,
    RequestStatus,
    RequestType,
    UserRole,
)
from app.core.exceptions import (
    DomainValidationError,
    EntityNotFoundError,
    OwnershipError,
    permission_error,
    provider_status_permission_error,
)
from app.core.state_machines import REQUEST_TRANSITIONS, validate_transition
from app.offers.models import Offer, OfferVersion
from app.offers.requests.models import TouristRequest
from app.offers.service import build_visible_offers_query
from app.users.models import ProviderProfile, User

MAX_REQUEST_MESSAGE_LENGTH = 500
MAX_PARTY_SIZE = 100
MAX_RESERVATION_DAYS_AHEAD = 730


def validate_reservation(
    request_type: RequestType,
    reservation_date: date | None,
    party_size: int | None,
    today: date | None = None,
) -> None:
    """Fecha (hoy..2 años) y personas (1..100) solo tienen sentido en un interés de reserva."""
    if request_type == RequestType.INFORMACION:
        if reservation_date is not None or party_size is not None:
            raise DomainValidationError("Fecha y personas solo aplican a reservas")
        return
    reference = today or datetime.now(ZoneInfo("America/Bogota")).date()
    if reservation_date is not None and not (
        reference <= reservation_date <= reference + timedelta(days=MAX_RESERVATION_DAYS_AHEAD)
    ):
        raise DomainValidationError("La fecha de la reserva debe ser hoy o futura (máx. 2 años)")
    if party_size is not None and not (1 <= party_size <= MAX_PARTY_SIZE):
        raise DomainValidationError("El número de personas debe estar entre 1 y 100")


@dataclass(frozen=True, slots=True)
class RequestView:
    """Solicitud con los datos necesarios para pantallas y notificaciones (BR-014)."""

    request: TouristRequest
    offer_id: int
    offer_name: str
    visitor_telegram_id: int
    visitor_public_name: str
    visitor_username: str | None  # solo si el visitante autorizó compartirlo
    visitor_language: str | None
    provider_company: str
    provider_telegram_id: int
    provider_language: str | None


class RequestService:
    """Gestión de solicitudes de información/reserva y verificación de propiedad."""

    def __init__(self, session: AsyncSession, audit: AuditService | None = None) -> None:
        self._session = session
        self._audit = audit or AuditService(session)

    async def create_request(
        self,
        *,
        offer_id: int,
        visitor_user_id: int,
        message: str,
        share_username: bool,
        request_type: RequestType = RequestType.INFORMACION,
        reservation_date: date | None = None,
        party_size: int | None = None,
    ) -> TouristRequest:
        """Crea una solicitud en estado `nueva` solo sobre ofertas visibles (BR-007)."""
        validate_reservation(request_type, reservation_date, party_size)
        cleaned_message = message.strip()
        if not cleaned_message:
            raise DomainValidationError("El mensaje de la solicitud no puede estar vacío")
        if len(cleaned_message) > MAX_REQUEST_MESSAGE_LENGTH:
            raise DomainValidationError("El mensaje no puede superar los 500 caracteres")

        visible_stmt = build_visible_offers_query().where(Offer.id == offer_id)
        visible_result = await self._session.execute(visible_stmt)
        if visible_result.scalar_one_or_none() is None:
            raise DomainValidationError("Solo ofertas aprobadas pueden recibir solicitudes")

        req = TouristRequest(
            offer_id=offer_id,
            visitor_id=visitor_user_id,
            message=cleaned_message,
            share_username=share_username,
            request_type=str(request_type),
            reservation_date=reservation_date,
            party_size=party_size,
            status=RequestStatus.NUEVA,
        )
        self._session.add(req)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.REQUEST,
            entity_id=req.id,
            from_state=None,
            to_state=RequestStatus.NUEVA,
            actor_type=ActorType.VISITANTE,
            actor_id=visitor_user_id,
        )
        return req

    async def _get_owned_request(
        self,
        request_id: int,
        provider_user_id: int,
        actor_role: UserRole,
    ) -> TouristRequest:
        if actor_role != UserRole.PRESTADOR:
            raise permission_error("MSG-04")

        provider_result = await self._session.execute(
            select(ProviderProfile).where(ProviderProfile.user_id == provider_user_id)
        )
        provider = provider_result.scalar_one_or_none()
        if provider is None:
            raise permission_error("MSG-04")
        if ProviderStatus(provider.status) != ProviderStatus.APROBADO:
            raise provider_status_permission_error(ProviderStatus(provider.status))

        req = await self._session.get(TouristRequest, request_id)
        if req is None:
            raise EntityNotFoundError(f"Solicitud {request_id} no encontrada")

        offer = await self._session.get(Offer, req.offer_id)
        if offer is None or offer.provider_id != provider.id:
            raise OwnershipError("No tiene permisos sobre solicitudes de otro prestador")
        return req

    async def get_provider_request(
        self,
        request_id: int,
        provider_user_id: int,
        actor_role: UserRole,
    ) -> TouristRequest:
        """Obtiene una solicitud verificando propiedad del prestador (BR-008)."""
        return await self._get_owned_request(request_id, provider_user_id, actor_role)

    async def respond_request(
        self,
        *,
        request_id: int,
        provider_user_id: int,
        actor_role: UserRole,
        response_text: str,
    ) -> TouristRequest:
        """Registra la respuesta del prestador y cambia estado `nueva -> respondida`."""
        cleaned_reply = response_text.strip()
        if not cleaned_reply:
            raise DomainValidationError("La respuesta no puede estar vacía")

        req = await self._get_owned_request(request_id, provider_user_id, actor_role)
        current = RequestStatus(req.status)
        validate_transition(
            REQUEST_TRANSITIONS,
            current,
            RequestStatus.RESPONDIDA,
            ActorType.PRESTADOR,
        )

        req.response_text = cleaned_reply
        req.status = RequestStatus.RESPONDIDA
        req.answered_at = datetime.now(UTC)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.REQUEST,
            entity_id=req.id,
            from_state=str(current),
            to_state=RequestStatus.RESPONDIDA,
            actor_type=ActorType.PRESTADOR,
            actor_id=provider_user_id,
        )
        return req

    async def close_request(
        self,
        *,
        request_id: int,
        provider_user_id: int,
        actor_role: UserRole,
    ) -> TouristRequest:
        """Cierra la solicitud (`respondida -> cerrada`)."""
        req = await self._get_owned_request(request_id, provider_user_id, actor_role)
        current = RequestStatus(req.status)
        validate_transition(
            REQUEST_TRANSITIONS,
            current,
            RequestStatus.CERRADA,
            ActorType.PRESTADOR,
        )

        req.status = RequestStatus.CERRADA
        req.closed_at = datetime.now(UTC)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.REQUEST,
            entity_id=req.id,
            from_state=str(current),
            to_state=RequestStatus.CERRADA,
            actor_type=ActorType.PRESTADOR,
            actor_id=provider_user_id,
        )
        return req

    async def _offer_names(self, offer_ids: Sequence[int]) -> dict[int, str]:
        """Nombre vigente de cada oferta (publicada si existe, si no la última versión)."""
        if not offer_ids:
            return {}
        result = await self._session.execute(
            select(OfferVersion.offer_id, OfferVersion.name)
            .where(OfferVersion.offer_id.in_(list(offer_ids)))
            .order_by(OfferVersion.offer_id, OfferVersion.version_number)
        )
        latest: dict[int, str] = {}
        for offer_id, name in result.all():
            latest[int(offer_id)] = str(name)
        published = await self._session.execute(
            select(Offer.id, OfferVersion.name)
            .join(OfferVersion, Offer.published_version_id == OfferVersion.id)
            .where(Offer.id.in_(list(offer_ids)))
        )
        for offer_id, name in published.all():
            latest[int(offer_id)] = str(name)
        return latest

    async def _views_for(self, request_ids: Sequence[int]) -> list[RequestView]:
        if not request_ids:
            return []
        visitor = aliased(User)
        provider_user = aliased(User)
        result = await self._session.execute(
            select(
                TouristRequest,
                Offer.id,
                visitor.telegram_id,
                visitor.public_name,
                visitor.username,
                visitor.language,
                ProviderProfile.company_name,
                provider_user.telegram_id,
                provider_user.language,
            )
            .join(Offer, TouristRequest.offer_id == Offer.id)
            .join(ProviderProfile, Offer.provider_id == ProviderProfile.id)
            .join(provider_user, ProviderProfile.user_id == provider_user.id)
            .join(visitor, TouristRequest.visitor_id == visitor.id)
            .where(TouristRequest.id.in_(list(request_ids)))
            .order_by(TouristRequest.id.desc())
        )
        rows = result.all()
        names = await self._offer_names([int(r[1]) for r in rows])
        views: list[RequestView] = []
        for row in rows:
            req: TouristRequest = row[0]
            views.append(
                RequestView(
                    request=req,
                    offer_id=int(row[1]),
                    offer_name=names.get(int(row[1]), ""),
                    visitor_telegram_id=int(row[2]),
                    visitor_public_name=str(row[3]),
                    visitor_username=str(row[4]) if (req.share_username and row[4]) else None,
                    visitor_language=row[5],
                    provider_company=str(row[6]),
                    provider_telegram_id=int(row[7]),
                    provider_language=row[8],
                )
            )
        return views

    async def build_view(self, request_id: int) -> RequestView:
        """Vista de una solicitud sin verificar permisos (uso interno tras crear/responder)."""
        views = await self._views_for([request_id])
        if not views:
            raise EntityNotFoundError(f"Solicitud {request_id} no encontrada")
        return views[0]

    async def get_provider_view(
        self,
        *,
        request_id: int,
        provider_user_id: int,
        actor_role: UserRole,
    ) -> RequestView:
        """Solicitud con verificación de propiedad del prestador (BR-008)."""
        await self._get_owned_request(request_id, provider_user_id, actor_role)
        return await self.build_view(request_id)

    async def list_for_provider(
        self,
        *,
        provider_user_id: int,
        actor_role: UserRole,
        status: RequestStatus | None = None,
        page: int = 1,
        page_size: int = 6,
    ) -> tuple[list[RequestView], int]:
        """Solicitudes de las ofertas del prestador autenticado, más recientes primero."""
        if actor_role != UserRole.PRESTADOR:
            raise permission_error("MSG-04")
        provider_result = await self._session.execute(
            select(ProviderProfile).where(ProviderProfile.user_id == provider_user_id)
        )
        provider = provider_result.scalar_one_or_none()
        if provider is None:
            raise permission_error("MSG-04")
        if ProviderStatus(provider.status) != ProviderStatus.APROBADO:
            raise provider_status_permission_error(ProviderStatus(provider.status))

        base = (
            select(TouristRequest.id)
            .join(Offer, TouristRequest.offer_id == Offer.id)
            .where(Offer.provider_id == provider.id)
        )
        if status is not None:
            base = base.where(TouristRequest.status == str(status))
        total = (
            await self._session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        ids = (
            (
                await self._session.execute(
                    base.order_by(TouristRequest.id.desc())
                    .limit(page_size)
                    .offset(max(page - 1, 0) * page_size)
                )
            )
            .scalars()
            .all()
        )
        return await self._views_for(list(ids)), int(total)
