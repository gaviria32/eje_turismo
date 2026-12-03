"""Consultas de lectura de ofertas para prestador, administrador y visitante.

Trazabilidad: RF-003, RF-011, HU-17, HU-18, HU-24, HU-29, BR-004, BR-008.
Las operaciones de escritura viven en `OfferService`; aquí solo se lee.
"""

from dataclasses import dataclass, field

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.audit.models import AuditLog
from app.core.enums import (
    AuditEntityType,
    OfferStatus,
    OfferType,
    UserRole,
    VersionReviewStatus,
)
from app.core.exceptions import EntityNotFoundError, OwnershipError, permission_error
from app.offers.models import Offer, OfferVersion
from app.offers.service import build_visible_offers_query, resolve_localized_text
from app.offers.taxonomy.models import Category, Municipality
from app.users.models import ProviderProfile, User

ADMIN_OFFER_FILTERS: tuple[str, ...] = ("pending", "approved", "rejected", "suspended", "all")


@dataclass(frozen=True, slots=True)
class OfferListItem:
    """Fila de listado: oferta con su nombre vigente y marca de edición en revisión."""

    offer: Offer
    name: str
    has_pending_version: bool
    provider_company: str = ""


@dataclass(slots=True)
class OfferDetail:
    """Vista completa de una oferta para pantallas de prestador, admin o visitante."""

    offer: Offer
    municipality_name: str
    category_name: str | None
    provider_company: str
    provider_user: User
    latest_version: OfferVersion
    published_version: OfferVersion | None
    pending_version: OfferVersion | None
    versions: list[OfferVersion] = field(default_factory=list)

    @property
    def display_version(self) -> OfferVersion:
        """Versión que se muestra: la vigente (publicada) o, si no hay, la más reciente."""
        return self.published_version or self.latest_version


def _latest(versions: list[OfferVersion]) -> OfferVersion:
    return max(versions, key=lambda v: v.version_number)


def _item_from_offer(offer: Offer, provider_company: str = "") -> OfferListItem:
    versions = list(offer.versions)
    latest = _latest(versions)
    pending = any(v.review_status == VersionReviewStatus.PENDIENTE for v in versions)
    return OfferListItem(
        offer=offer,
        name=latest.name,
        has_pending_version=pending and offer.status == OfferStatus.APROBADA,
        provider_company=provider_company,
    )


def _visitor_item(offer: Offer, language: str) -> OfferListItem:
    """Fila de resultados para visitantes basada solo en la versión publicada."""
    published = next((v for v in offer.versions if v.id == offer.published_version_id), None)
    name = resolve_localized_text(published, language)[0] if published is not None else ""
    return OfferListItem(offer=offer, name=name, has_pending_version=False)


class OfferQueryService:
    """Lecturas con verificación de propiedad (BR-008) y filtros de visibilidad (BR-004)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------ prestador
    async def _provider_of(self, user_id: int, actor_role: UserRole) -> ProviderProfile:
        if actor_role != UserRole.PRESTADOR:
            raise permission_error("MSG-04")
        result = await self._session.execute(
            select(ProviderProfile).where(ProviderProfile.user_id == user_id)
        )
        profile = result.scalar_one_or_none()
        if profile is None:
            raise permission_error("MSG-04")
        return profile

    async def list_provider_offers(
        self,
        *,
        provider_user_id: int,
        actor_role: UserRole,
        page: int = 1,
        page_size: int = 6,
    ) -> tuple[list[OfferListItem], int]:
        """Lista únicamente las ofertas del prestador autenticado (HU-24, BR-008)."""
        provider = await self._provider_of(provider_user_id, actor_role)
        total = (
            await self._session.execute(
                select(func.count(Offer.id)).where(Offer.provider_id == provider.id)
            )
        ).scalar_one()
        result = await self._session.execute(
            select(Offer)
            .where(Offer.provider_id == provider.id)
            .options(selectinload(Offer.versions))
            .order_by(Offer.id.desc())
            .limit(page_size)
            .offset(max(page - 1, 0) * page_size)
        )
        items = [_item_from_offer(o, provider.company_name) for o in result.scalars().all()]
        return items, int(total)

    async def get_provider_offer_detail(
        self,
        *,
        offer_id: int,
        provider_user_id: int,
        actor_role: UserRole,
    ) -> OfferDetail:
        """Detalle de una oferta propia; lanza `OwnershipError` si es de otro prestador."""
        provider = await self._provider_of(provider_user_id, actor_role)
        offer = await self._session.get(Offer, offer_id)
        if offer is None:
            raise EntityNotFoundError(f"Oferta {offer_id} no encontrada")
        if offer.provider_id != provider.id:
            raise OwnershipError("No tiene permisos sobre ofertas de otro prestador")
        return await self.build_detail(offer_id)

    async def get_last_rejection_reason(self, offer_id: int) -> str | None:
        """Último motivo de rechazo de la oferta o de alguna de sus versiones (HU-25)."""
        version_ids = (
            (
                await self._session.execute(
                    select(OfferVersion.id).where(OfferVersion.offer_id == offer_id)
                )
            )
            .scalars()
            .all()
        )
        conditions = [
            and_(
                AuditLog.entity_type == str(AuditEntityType.OFFER),
                AuditLog.entity_id == offer_id,
            )
        ]
        if version_ids:
            conditions.append(
                and_(
                    AuditLog.entity_type == str(AuditEntityType.OFFER_VERSION),
                    AuditLog.entity_id.in_(list(version_ids)),
                )
            )
        result = await self._session.execute(
            select(AuditLog.reason)
            .where(or_(*conditions), AuditLog.to_state == "rechazada")
            .order_by(AuditLog.id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ------------------------------------------------------------------ detalle común
    async def build_detail(self, offer_id: int) -> OfferDetail:
        """Ensambla el detalle (sin permisos): los handlers verifican antes de llamar."""
        result = await self._session.execute(
            select(Offer)
            .where(Offer.id == offer_id)
            .options(selectinload(Offer.versions).selectinload(OfferVersion.photos))
        )
        offer = result.scalar_one_or_none()
        if offer is None:
            raise EntityNotFoundError(f"Oferta {offer_id} no encontrada")
        versions = list(offer.versions)
        latest = _latest(versions)
        published = next((v for v in versions if v.id == offer.published_version_id), None)
        pending = next(
            (v for v in versions if v.review_status == VersionReviewStatus.PENDIENTE), None
        )
        municipality = await self._session.get(Municipality, offer.municipality_id)
        category = (
            await self._session.get(Category, offer.category_id)
            if offer.category_id is not None
            else None
        )
        provider = await self._session.get(ProviderProfile, offer.provider_id)
        if provider is None or municipality is None:
            raise EntityNotFoundError(f"Datos incompletos de la oferta {offer_id}")
        provider_user = await self._session.get(User, provider.user_id)
        if provider_user is None:
            raise EntityNotFoundError(f"Usuario del prestador de la oferta {offer_id} no existe")
        return OfferDetail(
            offer=offer,
            municipality_name=municipality.name,
            category_name=category.name if category is not None else None,
            provider_company=provider.company_name,
            provider_user=provider_user,
            latest_version=latest,
            published_version=published,
            pending_version=pending,
            versions=versions,
        )

    # ------------------------------------------------------------------ administrador
    async def list_admin_offers(
        self,
        *,
        actor_role: UserRole,
        status_filter: str = "pending",
        page: int = 1,
        page_size: int = 6,
    ) -> tuple[list[OfferListItem], int]:
        """Lista ofertas para revisión del administrador (RF-003, HU-05, HU-06)."""
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")
        pending_version = exists().where(
            OfferVersion.offer_id == Offer.id,
            OfferVersion.review_status == VersionReviewStatus.PENDIENTE,
        )
        stmt = select(Offer, ProviderProfile.company_name).join(
            ProviderProfile, Offer.provider_id == ProviderProfile.id
        )
        if status_filter == "pending":
            stmt = stmt.where(
                or_(
                    Offer.status == OfferStatus.PENDIENTE,
                    and_(Offer.status == OfferStatus.APROBADA, pending_version),
                )
            )
        elif status_filter == "approved":
            stmt = stmt.where(Offer.status == OfferStatus.APROBADA)
        elif status_filter == "rejected":
            stmt = stmt.where(Offer.status == OfferStatus.RECHAZADA)
        elif status_filter == "suspended":
            stmt = stmt.where(Offer.status == OfferStatus.SUSPENDIDA)

        total = (
            await self._session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        result = await self._session.execute(
            stmt.options(selectinload(Offer.versions))
            .order_by(Offer.id.desc())
            .limit(page_size)
            .offset(max(page - 1, 0) * page_size)
        )
        items = [_item_from_offer(offer, company) for offer, company in result.all()]
        return items, int(total)

    # ------------------------------------------------------------------ visitante
    async def search_visible(
        self,
        *,
        municipality_id: int | None = None,
        category_id: int | None = None,
        offer_type: OfferType | None = None,
        keyword: str | None = None,
        events_only: bool = False,
        page: int = 1,
        page_size: int = 5,
        language: str = "es",
    ) -> tuple[list[OfferListItem], int]:
        """Búsqueda paginada solo sobre ofertas visibles (BR-004, HU-17, HU-29).

        El nombre mostrado es el de la versión **publicada** (nunca el de una edición pendiente,
        BR-005) y se localiza con respaldo a español (HU-16).
        """
        base = build_visible_offers_query(
            municipality_id=municipality_id,
            category_id=category_id,
            offer_type=OfferType.EVENTO if events_only else offer_type,
            keyword=keyword,
        )
        total = (
            await self._session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        stmt = base
        if events_only:
            # Eventos por fecha de inicio ascendente (HU-29). El join con la versión publicada
            # puede existir ya si hubo palabra clave; se usa un alias independiente.
            event_version = aliased(OfferVersion)
            stmt = (
                base.join(event_version, Offer.published_version_id == event_version.id)
                .order_by(None)
                .order_by(event_version.start_date.asc(), Offer.id.asc())
            )
        result = await self._session.execute(
            stmt.options(selectinload(Offer.versions))
            .limit(page_size)
            .offset(max(page - 1, 0) * page_size)
        )
        items = [_visitor_item(o, language) for o in result.scalars().unique().all()]
        return items, int(total)

    async def get_visible_detail(self, offer_id: int) -> OfferDetail | None:
        """Detalle de una oferta solo si hoy es visible para visitantes; si no, `None`."""
        visible = await self._session.execute(
            build_visible_offers_query().where(Offer.id == offer_id)
        )
        if visible.scalar_one_or_none() is None:
            return None
        return await self.build_detail(offer_id)

