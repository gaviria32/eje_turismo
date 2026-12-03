"""Servicio de dominio para taxonomía: municipios y categorías por tipo de oferta.

Trazabilidad: RF-001, RNF-004, BR-010, HU-01, AC-001, AC-012.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import AuditService
from app.core.enums import (
    ActorType,
    AuditEntityType,
    OfferStatus,
    OfferType,
    TaxonomyStatus,
    UserRole,
)
from app.core.exceptions import (
    DomainValidationError,
    EntityNotFoundError,
    TaxonomyInUseError,
    permission_error,
)
from app.core.state_machines import TAXONOMY_TRANSITIONS, validate_transition
from app.core.text import normalize_name
from app.offers.models import Offer
from app.offers.taxonomy.models import Category, Municipality

MAX_TAXONOMY_NAME_LENGTH = 120


class TaxonomyService:
    """Gestión de municipios y categorías con verificación de rol `admin` y BR-010."""

    def __init__(self, session: AsyncSession, audit: AuditService | None = None) -> None:
        self._session = session
        self._audit = audit or AuditService(session)

    @staticmethod
    def _require_admin(actor_role: UserRole) -> None:
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")

    @staticmethod
    def _validate_name(name: str) -> str:
        cleaned = name.strip()
        if not cleaned or len(cleaned) > MAX_TAXONOMY_NAME_LENGTH:
            raise DomainValidationError(
                f"El nombre debe tener entre 1 y {MAX_TAXONOMY_NAME_LENGTH} caracteres"
            )
        return cleaned

    async def list_municipalities(
        self,
        *,
        page: int = 1,
        page_size: int = 8,
    ) -> tuple[list[Municipality], int]:
        """Lista municipios paginados ordenados alfabéticamente."""
        total = (await self._session.execute(select(func.count(Municipality.id)))).scalar_one()
        offset = max(page - 1, 0) * page_size
        result = await self._session.execute(
            select(Municipality).order_by(Municipality.name).limit(page_size).offset(offset)
        )
        return list(result.scalars().all()), int(total)

    async def list_active_municipalities(self) -> list[Municipality]:
        """Municipios activos ordenados por nombre (filtros de búsqueda, HU-01 criterio 4)."""
        result = await self._session.execute(
            select(Municipality)
            .where(Municipality.status == TaxonomyStatus.ACTIVO)
            .order_by(Municipality.name)
        )
        return list(result.scalars().all())

    async def list_active_categories(self, offer_type: OfferType) -> list[Category]:
        """Categorías activas de un tipo de oferta, ordenadas por nombre."""
        result = await self._session.execute(
            select(Category)
            .where(
                Category.offer_type == str(offer_type),
                Category.status == TaxonomyStatus.ACTIVO,
            )
            .order_by(Category.name)
        )
        return list(result.scalars().all())

    async def get_municipality(self, municipality_id: int) -> Municipality:
        """Obtiene un municipio o lanza `EntityNotFoundError`."""
        municipality = await self._session.get(Municipality, municipality_id)
        if municipality is None:
            raise EntityNotFoundError(f"Municipio {municipality_id} no encontrado")
        return municipality

    async def count_offers_by_municipality(self, municipality_id: int) -> int:
        """Cuenta todas las ofertas asociadas a un municipio (BR-010)."""
        result = await self._session.execute(
            select(func.count(Offer.id)).where(Offer.municipality_id == municipality_id)
        )
        return int(result.scalar_one())

    async def count_approved_offers_by_municipality(self, municipality_id: int) -> int:
        """Cuenta solo ofertas aprobadas que dejarán de mostrarse al desactivar."""
        result = await self._session.execute(
            select(func.count(Offer.id)).where(
                Offer.municipality_id == municipality_id,
                Offer.status == OfferStatus.APROBADA,
            )
        )
        return int(result.scalar_one())

    async def create_municipality(
        self,
        name: str,
        description: str | None,
        actor_id: int,
        actor_role: UserRole,
    ) -> Municipality:
        """Crea un municipio en estado `activo` (AC-001)."""
        self._require_admin(actor_role)
        cleaned = self._validate_name(name)
        normalized = normalize_name(cleaned)
        existing = await self._session.execute(
            select(Municipality).where(Municipality.name_normalized == normalized)
        )
        if existing.scalar_one_or_none() is not None:
            raise DomainValidationError(f"El municipio '{cleaned}' ya existe")

        municipality = Municipality(
            name=cleaned,
            name_normalized=normalized,
            description=description.strip() if description else None,
            status=TaxonomyStatus.ACTIVO,
        )
        self._session.add(municipality)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.MUNICIPALITY,
            entity_id=municipality.id,
            from_state=None,
            to_state=TaxonomyStatus.ACTIVO,
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
        )
        return municipality

    async def update_municipality(
        self,
        municipality_id: int,
        name: str,
        description: str | None,
        actor_id: int,
        actor_role: UserRole,
    ) -> Municipality:
        """Actualiza nombre y descripción de un municipio."""
        self._require_admin(actor_role)
        municipality = await self.get_municipality(municipality_id)
        cleaned = self._validate_name(name)
        normalized = normalize_name(cleaned)
        existing = await self._session.execute(
            select(Municipality).where(
                Municipality.name_normalized == normalized,
                Municipality.id != municipality_id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise DomainValidationError(f"El municipio '{cleaned}' ya existe")

        municipality.name = cleaned
        municipality.name_normalized = normalized
        municipality.description = description.strip() if description else None
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.MUNICIPALITY,
            entity_id=municipality.id,
            from_state=municipality.status,
            to_state=municipality.status,
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason="TAXONOMY_EDIT",
        )
        return municipality

    async def set_municipality_status(
        self,
        municipality_id: int,
        target_status: TaxonomyStatus,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
    ) -> Municipality:
        """Activa o desactiva un municipio (AC-012, C5)."""
        self._require_admin(actor_role)
        municipality = await self.get_municipality(municipality_id)

        current = TaxonomyStatus(municipality.status)
        validate_transition(TAXONOMY_TRANSITIONS, current, target_status, ActorType.ADMIN)
        municipality.status = str(target_status)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.MUNICIPALITY,
            entity_id=municipality.id,
            from_state=str(current),
            to_state=str(target_status),
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason=reason,
        )
        return municipality

    async def delete_municipality(
        self,
        municipality_id: int,
        actor_id: int,
        actor_role: UserRole,
    ) -> None:
        """Elimina municipio solo si no tiene ofertas asociadas (BR-010)."""
        self._require_admin(actor_role)
        municipality = await self.get_municipality(municipality_id)

        if await self.count_offers_by_municipality(municipality_id) > 0:
            raise TaxonomyInUseError(
                "El municipio tiene ofertas asociadas; debe desactivarse en lugar de eliminarse"
            )
        await self._audit.record(
            entity_type=AuditEntityType.MUNICIPALITY,
            entity_id=municipality.id,
            from_state=municipality.status,
            to_state="eliminado",
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
        )
        await self._session.delete(municipality)
        await self._session.flush()

    async def list_categories(
        self,
        *,
        offer_type: OfferType | None = None,
        page: int = 1,
        page_size: int = 8,
    ) -> tuple[list[Category], int]:
        """Lista categorías paginadas con filtro opcional por tipo de oferta."""
        count_stmt = select(func.count(Category.id))
        stmt = select(Category)
        if offer_type is not None:
            count_stmt = count_stmt.where(Category.offer_type == str(offer_type))
            stmt = stmt.where(Category.offer_type == str(offer_type))

        total = (await self._session.execute(count_stmt)).scalar_one()
        offset = max(page - 1, 0) * page_size
        result = await self._session.execute(
            stmt.order_by(Category.offer_type, Category.name).limit(page_size).offset(offset)
        )
        return list(result.scalars().all()), int(total)

    async def get_category(self, category_id: int) -> Category:
        """Obtiene una categoría o lanza `EntityNotFoundError`."""
        category = await self._session.get(Category, category_id)
        if category is None:
            raise EntityNotFoundError(f"Categoría {category_id} no encontrada")
        return category

    async def count_offers_by_category(self, category_id: int) -> int:
        """Cuenta todas las ofertas asociadas a una categoría (BR-010)."""
        result = await self._session.execute(
            select(func.count(Offer.id)).where(Offer.category_id == category_id)
        )
        return int(result.scalar_one())

    async def count_approved_offers_by_category(self, category_id: int) -> int:
        """Cuenta solo ofertas aprobadas que dejarán de mostrarse al desactivar."""
        result = await self._session.execute(
            select(func.count(Offer.id)).where(
                Offer.category_id == category_id,
                Offer.status == OfferStatus.APROBADA,
            )
        )
        return int(result.scalar_one())

    async def create_category(
        self,
        offer_type: OfferType,
        name: str,
        description: str | None,
        actor_id: int,
        actor_role: UserRole,
    ) -> Category:
        """Crea una categoría asociada a un tipo fijo de oferta."""
        self._require_admin(actor_role)
        cleaned = self._validate_name(name)
        normalized = normalize_name(cleaned)
        existing = await self._session.execute(
            select(Category).where(
                Category.offer_type == str(offer_type),
                Category.name_normalized == normalized,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise DomainValidationError(
                f"La categoría '{cleaned}' ya existe para el tipo '{offer_type}'"
            )

        category = Category(
            offer_type=str(offer_type),
            name=cleaned,
            name_normalized=normalized,
            description=description.strip() if description else None,
            status=TaxonomyStatus.ACTIVO,
        )
        self._session.add(category)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.CATEGORY,
            entity_id=category.id,
            from_state=None,
            to_state=TaxonomyStatus.ACTIVO,
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
        )
        return category

    async def update_category(
        self,
        category_id: int,
        name: str,
        description: str | None,
        actor_id: int,
        actor_role: UserRole,
        offer_type: OfferType | None = None,
    ) -> Category:
        """Actualiza una categoría; prohíbe cambiar tipo si tiene ofertas asociadas."""
        self._require_admin(actor_role)
        category = await self.get_category(category_id)
        target_type = str(offer_type) if offer_type is not None else category.offer_type

        if (
            target_type != category.offer_type
            and await self.count_offers_by_category(category_id) > 0
        ):
            raise TaxonomyInUseError(
                "No se puede cambiar el tipo de una categoría con ofertas asociadas"
            )

        cleaned = self._validate_name(name)
        normalized = normalize_name(cleaned)
        existing = await self._session.execute(
            select(Category).where(
                Category.offer_type == target_type,
                Category.name_normalized == normalized,
                Category.id != category_id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise DomainValidationError(
                f"La categoría '{cleaned}' ya existe para el tipo '{target_type}'"
            )

        category.offer_type = target_type
        category.name = cleaned
        category.name_normalized = normalized
        category.description = description.strip() if description else None
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.CATEGORY,
            entity_id=category.id,
            from_state=category.status,
            to_state=category.status,
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason="TAXONOMY_EDIT",
        )
        return category

    async def set_category_status(
        self,
        category_id: int,
        target_status: TaxonomyStatus,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
    ) -> Category:
        """Activa o desactiva una categoría."""
        self._require_admin(actor_role)
        category = await self.get_category(category_id)

        current = TaxonomyStatus(category.status)
        validate_transition(TAXONOMY_TRANSITIONS, current, target_status, ActorType.ADMIN)
        category.status = str(target_status)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.CATEGORY,
            entity_id=category.id,
            from_state=str(current),
            to_state=str(target_status),
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason=reason,
        )
        return category

    async def delete_category(
        self,
        category_id: int,
        actor_id: int,
        actor_role: UserRole,
    ) -> None:
        """Elimina categoría solo si no tiene ofertas asociadas (BR-010)."""
        self._require_admin(actor_role)
        category = await self.get_category(category_id)

        if await self.count_offers_by_category(category_id) > 0:
            raise TaxonomyInUseError(
                "La categoría tiene ofertas asociadas; debe desactivarse en lugar de eliminarse"
            )
        await self._audit.record(
            entity_type=AuditEntityType.CATEGORY,
            entity_id=category.id,
            from_state=category.status,
            to_state="eliminado",
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
        )
        await self._session.delete(category)
        await self._session.flush()
