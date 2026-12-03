"""Semillas idempotentes iniciales (municipios, categorías y primer administrador)."""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import AuditService
from app.core.config import get_settings
from app.core.enums import (
    ActorType,
    AuditEntityType,
    BotChannel,
    OfferType,
    TaxonomyStatus,
    UserRole,
)
from app.core.text import normalize_name
from app.db.session import create_db_engine, create_session_factory
from app.offers.taxonomy.models import Category, Municipality
from app.users.models import User

INITIAL_MUNICIPALITIES: tuple[tuple[str, str], ...] = (
    ("Manizales", "Capital de Caldas y centro turístico del Eje Cafetero"),
    ("Villamaría", "Municipio vecino reconocido por termales y naturaleza"),
    ("Chinchiná", "Municipio cafetero del centro-sur de Caldas"),
)

INITIAL_CATEGORIES: tuple[tuple[OfferType, str, str], ...] = (
    (OfferType.ALOJAMIENTO, "Finca cafetera", "Alojamiento rural en haciendas cafeteras"),
    (OfferType.ALOJAMIENTO, "Hotel", "Hoteles y hostales urbanos o campestres"),
    (OfferType.ALOJAMIENTO, "Alojamiento rural", "Cabañas, glampings y hospedajes rurales"),
    (OfferType.RESTAURANTE, "Café", "Cafés de especialidad y experiencias de barismo"),
    (OfferType.RESTAURANTE, "Gastronomía", "Restaurantes de cocina tradicional y de autor"),
    (OfferType.ATRACTIVO, "Mirador", "Miradores panorámicos y paisajísticos"),
    (OfferType.ATRACTIVO, "Reserva natural", "Parques, ecoparques y reservas naturales"),
    (OfferType.ATRACTIVO, "Cultural", "Museos, teatros, centros culturales y artesanías"),
    (
        OfferType.ATRACTIVO,
        "Histórico y patrimonial",
        "Sitios históricos, arquitectura y Paisaje Cultural Cafetero",
    ),
    (OfferType.RUTA, "Ruta del café", "Recorridos guiados por fincas y procesos cafeteros"),
    (OfferType.RUTA, "Senderismo", "Caminatas ecológicas y de montaña"),
    (OfferType.EVENTO, "Festival", "Festivales culturales, artísticos y gastronómicos"),
    (OfferType.EVENTO, "Feria", "Ferias locales y eventos tradicionales"),
)


async def seed_initial_data(
    session: AsyncSession,
    first_admin_telegram_id: int,
) -> None:
    """Ejecuta semillas idempotentes: 3 municipios, categorías por tipo y primer admin."""
    for name, description in INITIAL_MUNICIPALITIES:
        norm = normalize_name(name)
        existing_mun = await session.execute(
            select(Municipality).where(Municipality.name_normalized == norm)
        )
        if existing_mun.scalar_one_or_none() is None:
            session.add(
                Municipality(
                    name=name,
                    name_normalized=norm,
                    description=description,
                    status=TaxonomyStatus.ACTIVO,
                )
            )

    for offer_type, name, description in INITIAL_CATEGORIES:
        norm = normalize_name(name)
        existing_cat = await session.execute(
            select(Category).where(
                Category.offer_type == str(offer_type),
                Category.name_normalized == norm,
            )
        )
        if existing_cat.scalar_one_or_none() is None:
            session.add(
                Category(
                    offer_type=str(offer_type),
                    name=name,
                    name_normalized=norm,
                    description=description,
                    status=TaxonomyStatus.ACTIVO,
                )
            )

    existing_admin = await session.execute(
        select(User).where(
            User.channel == BotChannel.ADMIN,
            User.telegram_id == first_admin_telegram_id,
        )
    )
    admin_user = existing_admin.scalar_one_or_none()
    if admin_user is None:
        session.add(
            User(
                channel=BotChannel.ADMIN,
                telegram_id=first_admin_telegram_id,
                role=UserRole.ADMIN,
                language="es",
                public_name="Administrador",
            )
        )
    elif admin_user.role != UserRole.ADMIN:
        # La fila pudo crearse como visitante si la persona escribió al bot admin antes de
        # quedar configurada como FIRST_ADMIN_TELEGRAM_ID: se asciende (y queda auditado).
        previous_role = str(admin_user.role)
        admin_user.role = UserRole.ADMIN
        await session.flush()
        await AuditService(session).record(
            entity_type=AuditEntityType.USER,
            entity_id=admin_user.id,
            from_state=previous_role,
            to_state=UserRole.ADMIN,
            actor_type=ActorType.SISTEMA,
            reason="FIRST_ADMIN_TELEGRAM_ID",
        )
    # Si ya es admin, no se duplica ni se modifica.

    await session.flush()


async def run_seeds_cli() -> None:
    """Punto de entrada manual para ejecutar semillas desde CLI."""
    settings = get_settings()
    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            await seed_initial_data(session, settings.FIRST_ADMIN_TELEGRAM_ID)
            await session.commit()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_seeds_cli())
