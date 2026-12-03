"""Servicio de dominio OfferManagement: ofertas, versiones, fotos, visibilidad y eventos.

Trazabilidad: RF-003, RF-006..009, RF-011, RF-016..017, BR-001, BR-003..006, BR-008..009, BR-012.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.audit.service import AuditService
from app.core.enums import (
    ActorType,
    AuditEntityType,
    EventValidityStatus,
    OfferStatus,
    OfferType,
    ProviderStatus,
    TaxonomyStatus,
    UserRole,
    VersionReviewStatus,
)
from app.core.exceptions import (
    AlreadyProcessedError,
    DomainValidationError,
    DuplicateOfferError,
    EntityNotFoundError,
    InvalidTransitionError,
    OwnershipError,
    permission_error,
    provider_status_permission_error,
)
from app.core.state_machines import (
    VERSION_TRANSITIONS,
    validate_offer_transition,
    validate_transition,
)
from app.core.text import normalize_name
from app.offers.models import (
    MAX_PHOTO_SIZE_BYTES,
    MAX_PHOTOS_PER_VERSION,
    Offer,
    OfferPhoto,
    OfferVersion,
)
from app.offers.taxonomy.models import Category, Municipality
from app.users.models import ProviderProfile, User

BOGOTA_TZ = ZoneInfo("America/Bogota")


@dataclass(frozen=True, slots=True)
class PhotoInput:
    """Metadatos de una foto enviada como foto en Telegram."""

    telegram_file_id: str
    file_size_bytes: int


@dataclass(frozen=True, slots=True)
class OfferContentInput:
    """Campos de contenido de una versión de oferta."""

    name: str
    description: str
    contact: str
    latitude: float | None = None
    longitude: float | None = None
    map_url: str | None = None
    name_en: str | None = None
    description_en: str | None = None
    schedule: str | None = None
    duration: str | None = None
    meeting_point: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    photos: Sequence[PhotoInput] = ()


@dataclass(frozen=True, slots=True)
class OfferOperationResult:
    """Resultado de creación o edición de oferta con señal de posible duplicado."""

    offer: Offer
    version: OfferVersion
    is_possible_duplicate: bool


@dataclass(frozen=True, slots=True)
class ReviewResult:
    """Resultado de una revisión de admin: oferta completa (`offer`) o versión (`version`)."""

    offer: Offer
    kind: str  # "offer" | "version"
    new_state: str


def validate_photos(photos: Sequence[PhotoInput]) -> None:
    """Valida máximo 10 fotos y tamaño <= 2 MiB exactos por foto (RF-017, C1, C6)."""
    if len(photos) > MAX_PHOTOS_PER_VERSION:
        raise DomainValidationError(
            f"Máximo {MAX_PHOTOS_PER_VERSION} fotos permitidas por oferta"
        )
    for photo in photos:
        if photo.file_size_bytes <= 0 or photo.file_size_bytes > MAX_PHOTO_SIZE_BYTES:
            raise DomainValidationError("El tamaño máximo permitido es 2 MB")


def validate_offer_content(offer_type: OfferType, content: OfferContentInput) -> None:
    """Valida campos obligatorios comunes y específicos por tipo de oferta."""
    if not content.name.strip():
        raise DomainValidationError("El nombre de la oferta es obligatorio")
    if not content.description.strip():
        raise DomainValidationError("La descripción de la oferta es obligatoria")
    if not content.contact.strip():
        raise DomainValidationError("El contacto de la oferta es obligatorio")

    has_coords = content.latitude is not None and content.longitude is not None
    has_map_url = bool(content.map_url and content.map_url.strip())
    if not (has_coords or has_map_url):
        raise DomainValidationError("La ubicación (coordenadas o enlace de mapa) es obligatoria")

    if offer_type == OfferType.EVENTO:
        if content.start_date is None or content.end_date is None:
            raise DomainValidationError("Los eventos requieren fecha_inicio y fecha_fin")
        if content.end_date < content.start_date:
            raise DomainValidationError(
                "La fecha de fin del evento no puede ser anterior a la fecha de inicio"
            )
    elif offer_type == OfferType.RUTA:
        if not (content.duration and content.duration.strip()):
            raise DomainValidationError("Las rutas requieren duración")
        if not (content.meeting_point and content.meeting_point.strip()):
            raise DomainValidationError("Las rutas requieren punto de encuentro")
    elif offer_type in (OfferType.ALOJAMIENTO, OfferType.RESTAURANTE) and not (
        content.schedule and content.schedule.strip()
    ):
        raise DomainValidationError("Alojamientos y restaurantes requieren horario")

    validate_photos(content.photos)


def resolve_localized_text(version: OfferVersion, language: str) -> tuple[str, str]:
    """Devuelve `(name, description)` en inglés si existe, o español como respaldo."""
    if language == "en":
        return (
            version.name_en or version.name,
            version.description_en or version.description,
        )
    return (version.name, version.description)


def build_visible_offers_query(
    *,
    municipality_id: int | None = None,
    category_id: int | None = None,
    offer_type: OfferType | None = None,
    keyword: str | None = None,
    today: date | None = None,
) -> Select[Offer]:
    """Consulta canónica de ofertas visibles para visitantes (BR-004, BR-009, AC-012).

    Un evento solo es visible si su vigencia es `activa` **y** su fecha de fin (versión
    publicada) no ha pasado en hora de Bogotá. Así se oculta aunque el job de las 00:00 no
    se haya ejecutado (p. ej. si la app estuvo caída a medianoche).
    """
    reference_date = today or datetime.now(BOGOTA_TZ).date()
    stmt = (
        select(Offer)
        .join(ProviderProfile, Offer.provider_id == ProviderProfile.id)
        .join(OfferVersion, Offer.published_version_id == OfferVersion.id)
        .join(User, ProviderProfile.user_id == User.id)
        .join(Municipality, Offer.municipality_id == Municipality.id)
        .outerjoin(Category, Offer.category_id == Category.id)
        .where(
            Offer.status == OfferStatus.APROBADA,
            Offer.published_version_id.is_not(None),
            ProviderProfile.status == ProviderStatus.APROBADO,
            User.role == UserRole.PRESTADOR,
            Municipality.status == TaxonomyStatus.ACTIVO,
            or_(Offer.category_id.is_(None), Category.status == TaxonomyStatus.ACTIVO),
            or_(
                Offer.offer_type != OfferType.EVENTO,
                and_(
                    Offer.event_validity == EventValidityStatus.ACTIVA,
                    or_(
                        OfferVersion.end_date.is_(None),
                        OfferVersion.end_date >= reference_date,
                    ),
                ),
            ),
        )
        .options(selectinload(Offer.published_version))
    )
    if municipality_id is not None:
        stmt = stmt.where(Offer.municipality_id == municipality_id)
    if category_id is not None:
        stmt = stmt.where(Offer.category_id == category_id)
    if offer_type is not None:
        stmt = stmt.where(Offer.offer_type == str(offer_type))
    if keyword and keyword.strip():
        kw = normalize_name(keyword)
        stmt = stmt.where(
            or_(
                Offer.name_normalized.contains(kw, autoescape=True),
                func.lower(OfferVersion.description).contains(kw, autoescape=True),
                func.lower(func.coalesce(OfferVersion.name_en, "")).contains(kw, autoescape=True),
            )
        )
    return stmt.order_by(Offer.id)


class OfferManagementProtocol(Protocol):
    """Contrato público para ofertas, versiones, visibilidad y vigencia de eventos."""

    async def list_visible_offers(
        self,
        municipality_id: int | None = None,
        category_id: int | None = None,
        offer_type: OfferType | None = None,
        keyword: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Offer]: ...


class OfferService:
    """Lógica de dominio para ofertas, versiones, permisos, duplicados y eventos."""

    def __init__(self, session: AsyncSession, audit: AuditService | None = None) -> None:
        self._session = session
        self._audit = audit or AuditService(session)

    async def _require_approved_provider(
        self,
        user_id: int,
        actor_role: UserRole,
    ) -> ProviderProfile:
        if actor_role != UserRole.PRESTADOR:
            raise permission_error("MSG-04")
        result = await self._session.execute(
            select(ProviderProfile).where(ProviderProfile.user_id == user_id)
        )
        profile = result.scalar_one_or_none()
        if profile is None:
            raise permission_error("MSG-04")
        status = ProviderStatus(profile.status)
        if status != ProviderStatus.APROBADO:
            raise provider_status_permission_error(status)
        return profile

    async def _lock_offer(self, offer_id: int) -> Offer:
        """Obtiene la oferta con bloqueo de fila (evita doble procesamiento entre admins)."""
        result = await self._session.execute(
            select(Offer).where(Offer.id == offer_id).with_for_update()
        )
        offer = result.scalar_one_or_none()
        if offer is None:
            raise EntityNotFoundError(f"Oferta {offer_id} no encontrada")
        return offer

    async def _refresh_event_validity(
        self,
        offer: Offer,
        version: OfferVersion,
        actor_id: int,
    ) -> None:
        """Recalcula la vigencia de un evento según la versión que se publica.

        Permite que un evento vencido vuelva a mostrarse si el prestador lo edita con fechas
        nuevas y el admin aprueba esa versión (y oculta uno aprobado ya vencido).
        """
        if offer.offer_type != OfferType.EVENTO:
            return
        today = datetime.now(BOGOTA_TZ).date()
        target = (
            EventValidityStatus.ACTIVA
            if version.end_date is None or version.end_date >= today
            else EventValidityStatus.INACTIVA
        )
        previous = offer.event_validity
        if previous == target:
            return
        offer.event_validity = target
        await self._session.flush()
        await self._audit.record(
            entity_type=AuditEntityType.OFFER,
            entity_id=offer.id,
            from_state=previous,
            to_state=target,
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason="Vigencia recalculada al publicar una versión",
        )

    async def _pending_version(self, offer_id: int) -> OfferVersion | None:
        result = await self._session.execute(
            select(OfferVersion).where(
                OfferVersion.offer_id == offer_id,
                OfferVersion.review_status == VersionReviewStatus.PENDIENTE,
            )
        )
        return result.scalar_one_or_none()

    async def check_own_duplicate(
        self,
        *,
        provider_user_id: int,
        actor_role: UserRole,
        offer_type: OfferType,
        municipality_id: int,
        name: str,
        exclude_offer_id: int | None = None,
    ) -> bool:
        """Falla si el prestador ya tiene la oferta; devuelve True si es de otro prestador."""
        provider = await self._require_approved_provider(provider_user_id, actor_role)
        return await self._check_duplicates(
            provider_id=provider.id,
            offer_type=offer_type,
            municipality_id=municipality_id,
            name_normalized=normalize_name(name),
            exclude_offer_id=exclude_offer_id,
        )

    async def _check_duplicates(
        self,
        *,
        provider_id: int,
        offer_type: OfferType,
        municipality_id: int,
        name_normalized: str,
        exclude_offer_id: int | None = None,
    ) -> bool:
        """Retorna True si existe duplicado de otro prestador; falla si es del mismo."""
        stmt = select(Offer).where(
            Offer.offer_type == str(offer_type),
            Offer.municipality_id == municipality_id,
            Offer.name_normalized == name_normalized,
        )
        if exclude_offer_id is not None:
            stmt = stmt.where(Offer.id != exclude_offer_id)
        result = await self._session.execute(stmt)
        matches = list(result.scalars().all())
        for match in matches:
            if match.provider_id == provider_id:
                raise DuplicateOfferError(
                    "Ya tiene una oferta con ese nombre, tipo y municipio"
                )
        return len(matches) > 0

    @staticmethod
    def _build_version(
        offer_id: int,
        version_number: int,
        content: OfferContentInput,
    ) -> OfferVersion:
        version = OfferVersion(
            offer_id=offer_id,
            version_number=version_number,
            review_status=VersionReviewStatus.PENDIENTE,
            name=content.name.strip(),
            description=content.description.strip(),
            name_en=content.name_en.strip() if content.name_en else None,
            description_en=content.description_en.strip() if content.description_en else None,
            contact=content.contact.strip(),
            latitude=content.latitude,
            longitude=content.longitude,
            map_url=content.map_url.strip() if content.map_url else None,
            schedule=content.schedule.strip() if content.schedule else None,
            duration=content.duration.strip() if content.duration else None,
            meeting_point=content.meeting_point.strip() if content.meeting_point else None,
            start_date=content.start_date,
            end_date=content.end_date,
        )
        for idx, photo in enumerate(content.photos, start=1):
            version.photos.append(
                OfferPhoto(
                    telegram_file_id=photo.telegram_file_id,
                    file_size_bytes=photo.file_size_bytes,
                    position=idx,
                )
            )
        return version

    async def create_offer(
        self,
        *,
        provider_user_id: int,
        actor_role: UserRole,
        offer_type: OfferType,
        municipality_id: int,
        category_id: int | None,
        content: OfferContentInput,
    ) -> OfferOperationResult:
        """Crea una oferta en estado `pendiente` validando permisos, fotos y duplicados."""
        provider = await self._require_approved_provider(provider_user_id, actor_role)
        validate_offer_content(offer_type, content)

        municipality = await self._session.get(Municipality, municipality_id)
        if municipality is None:
            raise EntityNotFoundError(f"Municipio {municipality_id} no encontrado")

        if category_id is not None:
            category = await self._session.get(Category, category_id)
            if category is None:
                raise EntityNotFoundError(f"Categoría {category_id} no encontrada")
            if category.offer_type != str(offer_type):
                raise DomainValidationError(
                    "La categoría seleccionada no pertenece al tipo de oferta"
                )

        name_norm = normalize_name(content.name)
        is_possible_duplicate = await self._check_duplicates(
            provider_id=provider.id,
            offer_type=offer_type,
            municipality_id=municipality_id,
            name_normalized=name_norm,
        )

        offer = Offer(
            provider_id=provider.id,
            offer_type=str(offer_type),
            municipality_id=municipality_id,
            category_id=category_id,
            status=OfferStatus.PENDIENTE,
            event_validity=(
                EventValidityStatus.ACTIVA if offer_type == OfferType.EVENTO else None
            ),
            is_possible_duplicate=is_possible_duplicate,
            name_normalized=name_norm,
        )
        self._session.add(offer)
        await self._session.flush()

        version = self._build_version(offer.id, 1, content)
        self._session.add(version)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.OFFER,
            entity_id=offer.id,
            from_state=None,
            to_state=OfferStatus.PENDIENTE,
            actor_type=ActorType.PRESTADOR,
            actor_id=provider_user_id,
        )
        return OfferOperationResult(
            offer=offer,
            version=version,
            is_possible_duplicate=is_possible_duplicate,
        )

    async def _get_owned_offer(
        self,
        offer_id: int,
        provider_user_id: int,
        actor_role: UserRole,
    ) -> tuple[Offer, ProviderProfile]:
        provider = await self._require_approved_provider(provider_user_id, actor_role)
        offer = await self._session.get(Offer, offer_id)
        if offer is None:
            raise EntityNotFoundError(f"Oferta {offer_id} no encontrada")
        if offer.provider_id != provider.id:
            raise OwnershipError("No tiene permisos sobre ofertas de otro prestador")
        return offer, provider

    async def get_provider_offer(
        self,
        offer_id: int,
        provider_user_id: int,
        actor_role: UserRole,
    ) -> Offer:
        """Obtiene una oferta validando propiedad del prestador (BR-008)."""
        offer, _ = await self._get_owned_offer(offer_id, provider_user_id, actor_role)
        return offer

    async def edit_offer(
        self,
        *,
        offer_id: int,
        provider_user_id: int,
        actor_role: UserRole,
        content: OfferContentInput,
    ) -> OfferOperationResult:
        """Edita una oferta creando versión pendiente (RF-007, BR-005, BR-006)."""
        offer, provider = await self._get_owned_offer(offer_id, provider_user_id, actor_role)
        offer_type = OfferType(offer.offer_type)
        current_status = OfferStatus(offer.status)
        if current_status in (OfferStatus.SUSPENDIDA, OfferStatus.DESACTIVADA):
            raise InvalidTransitionError(
                f"No se puede editar una oferta en estado '{current_status}'"
            )

        validate_offer_content(offer_type, content)
        name_norm = normalize_name(content.name)
        is_possible_duplicate = await self._check_duplicates(
            provider_id=provider.id,
            offer_type=offer_type,
            municipality_id=offer.municipality_id,
            name_normalized=name_norm,
            exclude_offer_id=offer.id,
        )

        # Reemplazar versión pendiente existente si la hay (máx. 1 pendiente por oferta)
        pending_result = await self._session.execute(
            select(OfferVersion).where(
                OfferVersion.offer_id == offer.id,
                OfferVersion.review_status == VersionReviewStatus.PENDIENTE,
            )
        )
        existing_pending = pending_result.scalar_one_or_none()
        if existing_pending is not None:
            validate_transition(
                VERSION_TRANSITIONS,
                VersionReviewStatus.PENDIENTE,
                VersionReviewStatus.REEMPLAZADA,
                ActorType.PRESTADOR,
            )
            existing_pending.review_status = VersionReviewStatus.REEMPLAZADA
            await self._session.flush()
            await self._audit.record(
                entity_type=AuditEntityType.OFFER_VERSION,
                entity_id=existing_pending.id,
                from_state=VersionReviewStatus.PENDIENTE,
                to_state=VersionReviewStatus.REEMPLAZADA,
                actor_type=ActorType.PRESTADOR,
                actor_id=provider_user_id,
            )

        max_ver_result = await self._session.execute(
            select(func.coalesce(func.max(OfferVersion.version_number), 0)).where(
                OfferVersion.offer_id == offer.id
            )
        )
        next_version_number = int(max_ver_result.scalar_one()) + 1
        new_version = self._build_version(offer.id, next_version_number, content)
        self._session.add(new_version)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.OFFER_VERSION,
            entity_id=new_version.id,
            from_state=None,
            to_state=VersionReviewStatus.PENDIENTE,
            actor_type=ActorType.PRESTADOR,
            actor_id=provider_user_id,
        )

        if current_status == OfferStatus.RECHAZADA:
            validate_offer_transition(
                OfferStatus.RECHAZADA,
                OfferStatus.PENDIENTE,
                ActorType.PRESTADOR,
            )
            offer.status = OfferStatus.PENDIENTE
            offer.name_normalized = name_norm
            offer.is_possible_duplicate = is_possible_duplicate
            await self._session.flush()
            await self._audit.record(
                entity_type=AuditEntityType.OFFER,
                entity_id=offer.id,
                from_state=OfferStatus.RECHAZADA,
                to_state=OfferStatus.PENDIENTE,
                actor_type=ActorType.PRESTADOR,
                actor_id=provider_user_id,
            )
        elif current_status == OfferStatus.PENDIENTE:
            offer.name_normalized = name_norm
            offer.is_possible_duplicate = is_possible_duplicate
            await self._session.flush()
        # Si current_status == APROBADA, ni offer.status ni published_version_id cambian.

        return OfferOperationResult(
            offer=offer,
            version=new_version,
            is_possible_duplicate=is_possible_duplicate,
        )

    async def change_offer_status(
        self,
        *,
        offer_id: int,
        target_status: OfferStatus,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
        expected_status: OfferStatus | None = None,
    ) -> Offer:
        """Ejecuta transición de estado de oferta validando rol, propiedad y máquina."""
        if actor_role == UserRole.ADMIN:
            actor_type = ActorType.ADMIN
            offer = await self._lock_offer(offer_id)
        elif actor_role == UserRole.PRESTADOR:
            actor_type = ActorType.PRESTADOR
            offer, _ = await self._get_owned_offer(offer_id, actor_id, actor_role)
        else:
            raise permission_error("MSG-04")

        current_status = OfferStatus(offer.status)
        if expected_status is not None and current_status != expected_status:
            raise AlreadyProcessedError(current_state=str(current_status))
        prev_before_deact = (
            OfferStatus(offer.status_before_deactivation)
            if offer.status_before_deactivation is not None
            else None
        )
        validate_offer_transition(
            current_status,
            target_status,
            actor_type,
            status_before_deactivation=prev_before_deact,
        )

        if target_status == OfferStatus.DESACTIVADA:
            offer.status_before_deactivation = str(current_status)
        elif current_status == OfferStatus.DESACTIVADA:
            offer.status_before_deactivation = None

        offer.status = str(target_status)

        # Al rechazar una oferta pendiente, su versión pendiente queda rechazada (RF-007).
        if current_status == OfferStatus.PENDIENTE and target_status == OfferStatus.RECHAZADA:
            rejected_version = await self._pending_version(offer.id)
            if rejected_version is not None:
                rejected_version.review_status = VersionReviewStatus.RECHAZADA
                rejected_version.reviewed_at = datetime.now(UTC)
                await self._session.flush()
                await self._audit.record(
                    entity_type=AuditEntityType.OFFER_VERSION,
                    entity_id=rejected_version.id,
                    from_state=VersionReviewStatus.PENDIENTE,
                    to_state=VersionReviewStatus.RECHAZADA,
                    actor_type=ActorType.ADMIN,
                    actor_id=actor_id,
                    reason=reason,
                )

        # Al aprobar oferta pendiente inicialmente, se aprueba y publica su versión pendiente.
        if (
            current_status == OfferStatus.PENDIENTE
            and target_status == OfferStatus.APROBADA
            and offer.published_version_id is None
        ):
            pending_result = await self._session.execute(
                select(OfferVersion).where(
                    OfferVersion.offer_id == offer.id,
                    OfferVersion.review_status == VersionReviewStatus.PENDIENTE,
                )
            )
            pending_version = pending_result.scalar_one_or_none()
            if pending_version is not None:
                validate_transition(
                    VERSION_TRANSITIONS,
                    VersionReviewStatus.PENDIENTE,
                    VersionReviewStatus.APROBADA,
                    ActorType.ADMIN,
                )
                pending_version.review_status = VersionReviewStatus.APROBADA
                pending_version.reviewed_at = datetime.now(UTC)
                offer.published_version_id = pending_version.id
                await self._session.flush()
                await self._audit.record(
                    entity_type=AuditEntityType.OFFER_VERSION,
                    entity_id=pending_version.id,
                    from_state=VersionReviewStatus.PENDIENTE,
                    to_state=VersionReviewStatus.APROBADA,
                    actor_type=ActorType.ADMIN,
                    actor_id=actor_id,
                    reason=reason,
                )
                await self._refresh_event_validity(offer, pending_version, actor_id)

        await self._session.flush()
        await self._audit.record(
            entity_type=AuditEntityType.OFFER,
            entity_id=offer.id,
            from_state=str(current_status),
            to_state=str(target_status),
            actor_type=actor_type,
            actor_id=actor_id,
            reason=reason,
        )
        return offer

    async def review_pending_version(
        self,
        *,
        offer_id: int,
        target_status: VersionReviewStatus,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
    ) -> OfferVersion:
        """Aprueba o rechaza la versión pendiente de una oferta ya aprobada (RF-007)."""
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")

        offer = await self._lock_offer(offer_id)

        pending_result = await self._session.execute(
            select(OfferVersion).where(
                OfferVersion.offer_id == offer.id,
                OfferVersion.review_status == VersionReviewStatus.PENDIENTE,
            )
        )
        pending_version = pending_result.scalar_one_or_none()
        if pending_version is None:
            raise EntityNotFoundError(f"La oferta {offer_id} no tiene versión pendiente")

        validate_transition(
            VERSION_TRANSITIONS,
            VersionReviewStatus.PENDIENTE,
            target_status,
            ActorType.ADMIN,
        )

        if target_status == VersionReviewStatus.APROBADA:
            if offer.published_version_id is not None:
                old_version = await self._session.get(
                    OfferVersion, offer.published_version_id
                )
                if old_version is not None:
                    validate_transition(
                        VERSION_TRANSITIONS,
                        VersionReviewStatus.APROBADA,
                        VersionReviewStatus.REEMPLAZADA,
                        ActorType.ADMIN,
                    )
                    old_version.review_status = VersionReviewStatus.REEMPLAZADA
                    await self._audit.record(
                        entity_type=AuditEntityType.OFFER_VERSION,
                        entity_id=old_version.id,
                        from_state=VersionReviewStatus.APROBADA,
                        to_state=VersionReviewStatus.REEMPLAZADA,
                        actor_type=ActorType.ADMIN,
                        actor_id=actor_id,
                    )
            offer.published_version_id = pending_version.id
            offer.name_normalized = normalize_name(pending_version.name)
            await self._refresh_event_validity(offer, pending_version, actor_id)

        pending_version.review_status = str(target_status)
        pending_version.reviewed_at = datetime.now(UTC)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.OFFER_VERSION,
            entity_id=pending_version.id,
            from_state=VersionReviewStatus.PENDIENTE,
            to_state=str(target_status),
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason=reason,
        )
        return pending_version

    async def review_offer(
        self,
        *,
        offer_id: int,
        approve: bool,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
        expected_status: OfferStatus | None = None,
    ) -> ReviewResult:
        """Aprueba o rechaza lo pendiente: la oferta nueva o su versión pendiente (RF-003/007)."""
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")
        offer = await self._lock_offer(offer_id)
        current = OfferStatus(offer.status)
        if expected_status is not None and current != expected_status:
            raise AlreadyProcessedError(current_state=str(current))

        if current == OfferStatus.PENDIENTE:
            target = OfferStatus.APROBADA if approve else OfferStatus.RECHAZADA
            updated = await self.change_offer_status(
                offer_id=offer_id,
                target_status=target,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=reason,
            )
            return ReviewResult(offer=updated, kind="offer", new_state=str(target))

        if current == OfferStatus.APROBADA and await self._pending_version(offer.id) is not None:
            version_target = (
                VersionReviewStatus.APROBADA if approve else VersionReviewStatus.RECHAZADA
            )
            await self.review_pending_version(
                offer_id=offer_id,
                target_status=version_target,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=reason,
            )
            return ReviewResult(offer=offer, kind="version", new_state=str(version_target))

        raise AlreadyProcessedError(current_state=str(current))

    async def list_visible_offers(
        self,
        municipality_id: int | None = None,
        category_id: int | None = None,
        offer_type: OfferType | None = None,
        keyword: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Offer]:
        """Lista únicamente ofertas visibles según BR-004, BR-009, HU-04 y AC-012."""
        stmt = (
            build_visible_offers_query(
                municipality_id=municipality_id,
                category_id=category_id,
                offer_type=offer_type,
                keyword=keyword,
            )
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def expire_past_events(self, today_bogota: date | None = None) -> int:
        """Marca vigencia inactiva para eventos con `end_date < today_bogota` (RF-009, C2)."""
        reference_date = today_bogota or datetime.now(BOGOTA_TZ).date()
        stmt = (
            select(Offer)
            .join(OfferVersion, Offer.published_version_id == OfferVersion.id)
            .where(
                Offer.offer_type == OfferType.EVENTO,
                Offer.event_validity == EventValidityStatus.ACTIVA,
                OfferVersion.end_date.is_not(None),
                OfferVersion.end_date < reference_date,
            )
        )
        result = await self._session.execute(stmt)
        expired_offers = list(result.scalars().all())

        for offer in expired_offers:
            offer.event_validity = EventValidityStatus.INACTIVA
            await self._session.flush()
            await self._audit.record(
                entity_type=AuditEntityType.OFFER,
                entity_id=offer.id,
                from_state=EventValidityStatus.ACTIVA,
                to_state=EventValidityStatus.INACTIVA,
                actor_type=ActorType.SISTEMA,
                actor_id=None,
                reason="Evento vencido",
            )
        return len(expired_offers)
