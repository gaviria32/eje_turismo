"""Pruebas de integración de las Fases 5 a 9 sobre los tres bots (Telegram simulado).

Cada prueba alimenta Dispatchers reales con updates JSON y verifica respuestas, base de datos
y notificaciones entre bots. Trazabilidad: AC-001..AC-016, A1..A8, C1..C7, BR-004..BR-014.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date

import pytest
from app.bot.callbacks import FormCb, OfferAdminCb, OfferCb, RequestCb, SearchCb
from app.core.enums import (
    BotChannel,
    EventValidityStatus,
    OfferStatus,
    OfferType,
    ProviderStatus,
    RequestStatus,
    TaxonomyStatus,
    UserRole,
    VersionReviewStatus,
)
from app.core.i18n import t
from app.db.session import create_db_engine, create_session_factory
from app.offers.models import MAX_PHOTO_SIZE_BYTES, Offer, OfferPhoto, OfferVersion
from app.offers.queries import OfferQueryService
from app.offers.reports import ReportService
from app.offers.requests.models import TouristRequest
from app.offers.service import OfferContentInput, OfferService, build_visible_offers_query
from app.offers.taxonomy.models import Category, Municipality
from app.scheduler.jobs import SchedulerService
from app.users.models import ProviderProfile, User
from app.users.service import UserService
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from tests.harness import Harness

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/eje_turismo_test",
)
ADMIN, PROVIDER, VISITOR = BotChannel.ADMIN, BotChannel.PROVIDER, BotChannel.VISITOR
ADMIN_TG, ADMIN2_TG = 1001, 1002
PROV1_TG, PROV2_TG = 2001, 2002
VISITOR_TG = 3001


@dataclass
class World:
    """Datos base: 2 admins, 2 prestadores aprobados, 1 visitante, municipio y categoría."""

    factory: async_sessionmaker[AsyncSession]
    h: Harness
    mun_id: int
    cat_id: int
    admin_id: int
    prov1_user_id: int
    prov2_user_id: int


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_db_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE fsm_states, requests, offer_photos, offer_versions, offers, "
                "categories, municipalities, provider_profiles, users RESTART IDENTITY CASCADE"
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(db_engine)


@pytest.fixture
async def world(session_factory: async_sessionmaker[AsyncSession]) -> World:
    async with session_factory() as session:
        admins = []
        for tg in (ADMIN_TG, ADMIN2_TG):
            admin = User(
                channel=str(ADMIN),
                telegram_id=tg,
                role=UserRole.ADMIN,
                language="es",
                public_name=f"Admin {tg}",
            )
            session.add(admin)
            admins.append(admin)
        # La misma cuenta de admin también existe como visitante en el bot de visitantes
        session.add(
            User(
                channel=str(VISITOR),
                telegram_id=ADMIN_TG,
                role=UserRole.VISITANTE,
                language="es",
                public_name="Admin como turista",
            )
        )
        session.add(
            User(
                channel=str(VISITOR),
                telegram_id=VISITOR_TG,
                role=UserRole.VISITANTE,
                language="es",
                public_name="Turista",
                username="turista",
            )
        )
        mun = Municipality(
            name="Manizales", name_normalized="manizales", status=TaxonomyStatus.ACTIVO
        )
        session.add(mun)
        await session.flush()
        cat = Category(
            offer_type=str(OfferType.ALOJAMIENTO),
            name="Hotel boutique",
            name_normalized="hotel boutique",
            status=TaxonomyStatus.ACTIVO,
        )
        session.add(cat)
        await session.flush()

        users = UserService(session)
        prov_ids: list[int] = []
        for tg, company in ((PROV1_TG, "Hotel Uno"), (PROV2_TG, "Hotel Dos")):
            profile = await users.register_provider(
                telegram_id=tg,
                public_name=company,
                username=None,
                company_name=company,
                offer_type=OfferType.ALOJAMIENTO,
                phone="3001112233",
                email=f"{tg}@example.com",
            )
            await users.change_provider_status(
                profile.id, ProviderStatus.APROBADO, admins[0].id, UserRole.ADMIN
            )
            prov_ids.append(profile.user_id)
        await session.commit()
        return World(
            factory=session_factory,
            h=Harness(session_factory),
            mun_id=mun.id,
            cat_id=cat.id,
            admin_id=admins[0].id,
            prov1_user_id=prov_ids[0],
            prov2_user_id=prov_ids[1],
        )


# ---------------------------------------------------------------------------------------
# utilidades
# ---------------------------------------------------------------------------------------
async def _fill_until_photos(w: World, tg: int, name: str) -> None:
    """Crea oferta de alojamiento por el bot hasta llegar al paso de fotos."""
    h = w.h
    await h.say(PROVIDER, tg, "/crear_oferta")
    await h.press(PROVIDER, tg, FormCb(action="type", value="alojamiento").pack())
    await h.press(PROVIDER, tg, FormCb(action="mun", value=str(w.mun_id)).pack())
    await h.press(PROVIDER, tg, FormCb(action="cat", value=str(w.cat_id)).pack())
    for value in (name, "Descripción del hotel", "300 111 2233", "5.0703, -75.5138", "L-D 8-18"):
        await h.say(PROVIDER, tg, value)
    await h.press(PROVIDER, tg, FormCb(action="skip").pack())  # nombre en inglés
    await h.press(PROVIDER, tg, FormCb(action="skip").pack())  # descripción en inglés


async def _create_offer_via_bot(w: World, tg: int, name: str, photos: int = 0) -> int:
    """Flujo completo de /crear_oferta; devuelve el id de la oferta creada."""
    await _fill_until_photos(w, tg, name)
    for index in range(photos):
        await w.h.photo(PROVIDER, tg, f"file_{index}", 1000)
    await w.h.press(PROVIDER, tg, FormCb(action="photos_done").pack())
    await w.h.press(PROVIDER, tg, FormCb(action="submit").pack())
    async with w.factory() as session:
        offer_id = (await session.execute(select(func.max(Offer.id)))).scalar_one()
    return int(offer_id)


async def _approve_via_bot(w: World, offer_id: int, admin_tg: int = ADMIN_TG) -> None:
    await w.h.press(ADMIN, admin_tg, OfferAdminCb(action="approve", id=offer_id).pack())


async def _offer_row(w: World, offer_id: int) -> Offer:
    async with w.factory() as session:
        return (await session.execute(select(Offer).where(Offer.id == offer_id))).scalar_one()


async def _direct_approved_offer(
    w: World,
    name: str,
    *,
    provider_user_id: int | None = None,
    offer_type: OfferType = OfferType.ALOJAMIENTO,
    start: date | None = None,
    end: date | None = None,
) -> int:
    """Crea y aprueba una oferta directamente por servicios (atajo para pruebas de lectura)."""
    async with w.factory() as session:
        service = OfferService(session)
        created = await service.create_offer(
            provider_user_id=provider_user_id or w.prov1_user_id,
            actor_role=UserRole.PRESTADOR,
            offer_type=offer_type,
            municipality_id=w.mun_id,
            category_id=None,
            content=OfferContentInput(
                name=name,
                description=f"Descripción de {name}",
                contact="300",
                map_url="https://maps.example.com/x",
                schedule="24h" if offer_type != OfferType.EVENTO else None,
                start_date=start,
                end_date=end,
            ),
        )
        await service.change_offer_status(
            offer_id=created.offer.id,
            target_status=OfferStatus.APROBADA,
            actor_id=w.admin_id,
            actor_role=UserRole.ADMIN,
        )
        await session.commit()
        return int(created.offer.id)


# ---------------------------------------------------------------------------------------
# Fase 5: registro de prestadores (A1, AC-001) y canales
# ---------------------------------------------------------------------------------------
async def test_provider_self_registration_flow_a1_ac001(world: World) -> None:
    w, h = world, world.h
    tg = 4001
    async with w.factory() as session:
        session.add(
            User(
                channel=str(PROVIDER),
                telegram_id=tg,
                role=UserRole.VISITANTE,
                language="es",
                public_name="Aroma",
            )
        )
        await session.commit()

    await h.say(PROVIDER, tg, "/registrar")
    await h.say(PROVIDER, tg, "Café Aroma")
    await h.press(PROVIDER, tg, FormCb(action="rtype", value="restaurante").pack())
    await h.say(PROVIDER, tg, "abc")  # teléfono inválido: no avanza
    assert "Entrada inválida" in h.last(PROVIDER, tg)
    await h.say(PROVIDER, tg, "+57 300 111 2233")
    await h.say(PROVIDER, tg, "no-es-correo")
    assert "Entrada inválida" in h.last(PROVIDER, tg)
    await h.say(PROVIDER, tg, "cafe@aroma.co")
    await h.press(PROVIDER, tg, FormCb(action="rsubmit").pack())

    assert h.last(PROVIDER, tg).startswith("Registro recibido, pendiente de aprobación")
    for admin_tg in (ADMIN_TG, ADMIN2_TG):
        assert any("Café Aroma" in m for m in h.texts(ADMIN, admin_tg))

    async with w.factory() as session:
        user = (
            await session.execute(
                select(User).where(User.telegram_id == tg, User.channel == str(PROVIDER))
            )
        ).scalar_one()
        profile = (
            await session.execute(select(ProviderProfile).where(ProviderProfile.user_id == user.id))
        ).scalar_one()
        assert user.role == UserRole.PRESTADOR
        assert profile.status == ProviderStatus.PENDIENTE
        assert profile.email == "cafe@aroma.co"

    # Mientras esté pendiente: MSG-01 en cualquier acción de prestador (AC-001)
    await h.say(PROVIDER, tg, "/crear_oferta")
    assert h.last(PROVIDER, tg) == t("MSG-01", "es")
    await h.say(PROVIDER, tg, "/solicitudes")
    assert h.last(PROVIDER, tg) == t("MSG-01", "es")


async def test_registrar_in_visitor_bot_redirects_to_provider_bot(world: World) -> None:
    h = world.h
    await h.say(VISITOR, VISITOR_TG, "/registrar")
    assert "eje_prestadores_bot" in h.last(VISITOR, VISITOR_TG)


async def test_already_registered_user_cannot_register_again(world: World) -> None:
    h = world.h
    await h.say(PROVIDER, PROV1_TG, "/registrar")
    assert h.last(PROVIDER, PROV1_TG) == t("register.already_has_role", "es")


async def test_wrong_bot_commands_are_guarded_and_isolated_ac014(world: World) -> None:
    h = world.h
    # Visitante en el bot de visitantes: acciones de admin/prestador -> MSG-04
    for command in ("/reportes", "/audit", "/ofertas", "/crear_oferta", "/solicitudes"):
        h.clear()
        await h.say(VISITOR, VISITOR_TG, command)
        assert h.texts(VISITOR, VISITOR_TG) == [t("MSG-04", "es")], command
    # La misma cuenta que es admin en el bot admin NO tiene permisos en el bot de visitantes
    await h.say(VISITOR, ADMIN_TG, "/reportes")
    assert h.last(VISITOR, ADMIN_TG) == t("MSG-04", "es")
    await h.say(ADMIN, ADMIN_TG, "/reportes")
    assert h.last(ADMIN, ADMIN_TG).startswith("Reporte de actividad")
    # Un prestador aprobado usando el bot de visitantes es redirigido al bot correcto
    await h.say(PROVIDER, PROV1_TG, "/buscar")
    assert h.last(PROVIDER, PROV1_TG) == t("visitor.use_visitor_bot", "es")


# ---------------------------------------------------------------------------------------
# Fase 5: ofertas del prestador (HU-10), fotos (RF-017, C1, C6, AC-011), duplicados
# ---------------------------------------------------------------------------------------
async def test_create_offer_end_to_end_notifies_admins_and_stays_pending(world: World) -> None:
    w, h = world, world.h
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora", photos=2)

    assert h.last(PROVIDER, PROV1_TG) == t("offer.created", "es")
    offer = await _offer_row(w, offer_id)
    assert offer.status == OfferStatus.PENDIENTE
    assert offer.published_version_id is None
    async with w.factory() as session:
        version = (
            await session.execute(select(OfferVersion).where(OfferVersion.offer_id == offer_id))
        ).scalar_one()
        assert version.review_status == VersionReviewStatus.PENDIENTE
        assert version.latitude == 5.0703
        assert version.schedule == "L-D 8-18"
        photo_count = (
            await session.execute(
                select(func.count(OfferPhoto.id)).where(OfferPhoto.version_id == version.id)
            )
        ).scalar_one()
        assert photo_count == 2

    # Ambos admins reciben «Oferta pendiente» con botones Aprobar/Rechazar/Ver
    for admin_tg in (ADMIN_TG, ADMIN2_TG):
        assert any("Oferta pendiente: «Hotel Aurora»" in m for m in h.texts(ADMIN, admin_tg))
    assert OfferAdminCb(action="approve", id=offer_id).pack() in h.keyboards(ADMIN, ADMIN_TG)

    # Pendiente => invisible para visitantes (BR-004)
    async with w.factory() as session:
        items, total = await OfferQueryService(session).search_visible()
        assert total == 0
        assert items == []


async def test_photo_limits_c1_c6_ac011_and_document_rejected(world: World) -> None:
    w, h = world, world.h
    await _fill_until_photos(w, PROV1_TG, "Hotel Fotos")

    # 2 MiB exactos: aceptada (C6); 2 MiB + 1 byte: rechazada (C1)
    await h.photo(PROVIDER, PROV1_TG, "exacta", MAX_PHOTO_SIZE_BYTES)
    assert h.last(PROVIDER, PROV1_TG) == t("offer.photo.received", "es", count=1, max_photos=10)
    await h.photo(PROVIDER, PROV1_TG, "grande", MAX_PHOTO_SIZE_BYTES + 1)
    assert t("offer.err.photo_size", "es") in h.last(PROVIDER, PROV1_TG)
    # Imagen enviada como archivo: rechazada
    await h.document(PROVIDER, PROV1_TG, 1000)
    assert t("offer.photo.as_document", "es") in h.last(PROVIDER, PROV1_TG)

    # Hasta 10 fotos; la 11.ª se rechaza (AC-011)
    for index in range(2, 11):
        await h.photo(PROVIDER, PROV1_TG, f"f{index}", 1000)
    assert h.last(PROVIDER, PROV1_TG) == t("offer.photo.received", "es", count=10, max_photos=10)
    await h.photo(PROVIDER, PROV1_TG, "f11", 1000)
    assert t("offer.err.photo_max", "es", max_photos=10) in h.last(PROVIDER, PROV1_TG)

    await h.press(PROVIDER, PROV1_TG, FormCb(action="photos_done").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="submit").pack())
    async with w.factory() as session:
        count: int = (
            await session.execute(text("SELECT count(*) FROM offer_photos"))
        ).scalar_one()
        assert count == 10


async def test_album_photos_arriving_concurrently_are_all_kept(world: World) -> None:
    """Un álbum llega como varias actualizaciones en paralelo: no se debe perder ninguna foto."""
    w, h = world, world.h
    await _fill_until_photos(w, PROV1_TG, "Hotel Album")

    await asyncio.gather(
        *(h.photo(PROVIDER, PROV1_TG, f"alb{index}", 1000) for index in range(8))
    )
    await h.press(PROVIDER, PROV1_TG, FormCb(action="photos_done").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="submit").pack())
    async with w.factory() as session:
        stored = set(
            (await session.execute(select(OfferPhoto.telegram_file_id))).scalars().all()
        )
    assert stored == {f"alb{index}" for index in range(8)}


async def test_own_duplicate_blocked_early_and_cross_provider_duplicate_alerts_admin(
    world: World,
) -> None:
    w, h = world, world.h
    await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora")

    # Mismo prestador: se bloquea al escribir el nombre y no se crea otra oferta (AC-016)
    await h.say(PROVIDER, PROV1_TG, "/crear_oferta")
    await h.press(PROVIDER, PROV1_TG, FormCb(action="type", value="alojamiento").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="mun", value=str(w.mun_id)).pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="cat", value="0").pack())
    await h.say(PROVIDER, PROV1_TG, "  HOTEL   Aurora ")
    assert t("offer.err.own_duplicate", "es") in h.last(PROVIDER, PROV1_TG)
    await h.say(PROVIDER, PROV1_TG, "/cancelar")
    async with w.factory() as session:
        assert (await session.execute(select(func.count(Offer.id)))).scalar_one() == 1

    # Otro prestador con el mismo nombre/tipo/municipio: se crea y alerta al admin (AC-013)
    h.clear()
    await _create_offer_via_bot(w, PROV2_TG, "hotel aurora")
    async with w.factory() as session:
        flagged = (
            (await session.execute(select(Offer).where(Offer.is_possible_duplicate.is_(True))))
            .scalars()
            .all()
        )
        assert len(flagged) == 1
    expected = t(
        "notif.admin.duplicate",
        "es",
        name="hotel aurora",
        type="Alojamiento",
        municipality="Manizales",
    )
    for admin_tg in (ADMIN_TG, ADMIN2_TG):
        assert expected in h.texts(ADMIN, admin_tg)


async def test_invalid_event_dates_and_location_keep_form_in_same_step_a6(world: World) -> None:
    h = world.h
    tg = PROV1_TG
    await h.say(PROVIDER, tg, "/crear_oferta")
    await h.press(PROVIDER, tg, FormCb(action="type", value="evento").pack())
    await h.press(PROVIDER, tg, FormCb(action="mun", value=str(world.mun_id)).pack())
    # No hay categorías de eventos: el formulario salta directo al nombre
    for value in ("Feria", "Gran feria", "300"):
        await h.say(PROVIDER, tg, value)
    await h.say(PROVIDER, tg, "no sé dónde")
    assert "Entrada inválida" in h.last(PROVIDER, tg)
    await h.location(PROVIDER, tg, 5.07, -75.51)
    assert h.last(PROVIDER, tg) == t("offer.ask.start_date", "es")
    await h.say(PROVIDER, tg, "2030-06-10")
    await h.say(PROVIDER, tg, "2030-06-09")  # fin anterior al inicio
    assert t("offer.err.end_before_start", "es") in h.last(PROVIDER, tg)
    await h.say(PROVIDER, tg, "10/06/2030")
    assert h.last(PROVIDER, tg) == t("offer.ask.name_en", "es")


# ---------------------------------------------------------------------------------------
# Fase 6: revisión del administrador (HU-05..07), versiones (AC-004), rechazo con motivo
# ---------------------------------------------------------------------------------------
async def _approval_audit_count(w: World, offer_id: int) -> int:
    async with w.factory() as session:
        return int(
            (
                await session.execute(
                    text(
                        "SELECT count(*) FROM audit_log WHERE entity_type='offer' "
                        "AND entity_id=:id AND to_state='aprobada'"
                    ),
                    {"id": offer_id},
                )
            ).scalar_one()
        )


async def test_admin_approves_and_offer_becomes_visible_with_provider_notice(
    world: World,
) -> None:
    w, h = world, world.h
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora")
    audit_before = await _approval_audit_count(w, offer_id)
    h.clear()

    await _approve_via_bot(w, offer_id)
    offer = await _offer_row(w, offer_id)
    assert offer.status == OfferStatus.APROBADA
    assert offer.published_version_id is not None
    assert any("aprobada" in m for m in h.texts(PROVIDER, PROV1_TG))

    # Segundo admin con un botón viejo: «ya procesada» y sin doble transición (concurrencia)
    h.clear()
    await _approve_via_bot(w, offer_id, ADMIN2_TG)
    assert h.last(ADMIN, ADMIN2_TG).startswith("Esta oferta ya fue procesada")
    assert await _approval_audit_count(w, offer_id) - audit_before == 1
    async with w.factory() as session:
        _, total = await OfferQueryService(session).search_visible()
        assert total == 1


async def test_admin_rejects_with_reason_provider_sees_it_and_resubmits(world: World) -> None:
    w, h = world, world.h
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora")
    h.clear()

    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="reject", id=offer_id).pack())
    await h.say(ADMIN, ADMIN_TG, "   ")  # motivo vacío: no avanza
    assert t("aof.reason_empty", "es") in h.last(ADMIN, ADMIN_TG)
    await h.say(ADMIN, ADMIN_TG, "Fotos borrosas")
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="confirm", id=offer_id).pack())

    offer = await _offer_row(w, offer_id)
    assert offer.status == OfferStatus.RECHAZADA
    assert any("Motivo: Fotos borrosas" in m for m in h.texts(PROVIDER, PROV1_TG))

    # El prestador ve el motivo en el detalle y puede corregir y reenviar
    h.clear()
    await h.press(PROVIDER, PROV1_TG, OfferCb(action="detail", id=offer_id).pack())
    assert "Fotos borrosas" in h.last(PROVIDER, PROV1_TG)
    assert OfferCb(action="edit", id=offer_id).pack() in h.keyboards(PROVIDER, PROV1_TG)

    await h.press(PROVIDER, PROV1_TG, OfferCb(action="edit", id=offer_id).pack())
    await h.say(PROVIDER, PROV1_TG, "Hotel Aurora Plus")
    for _ in range(6):  # descripción, contacto, ubicación, horario, nombre EN, descripción EN
        await h.press(PROVIDER, PROV1_TG, FormCb(action="keep").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="photos_done").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="submit").pack())

    assert h.last(PROVIDER, PROV1_TG) == t("offer.edited_resubmitted", "es")
    offer = await _offer_row(w, offer_id)
    assert offer.status == OfferStatus.PENDIENTE
    async with w.factory() as session:
        versions = (
            (
                await session.execute(
                    select(OfferVersion)
                    .where(OfferVersion.offer_id == offer_id)
                    .order_by(OfferVersion.version_number)
                )
            )
            .scalars()
            .all()
        )
        assert [v.review_status for v in versions] == [
            VersionReviewStatus.RECHAZADA,
            VersionReviewStatus.PENDIENTE,
        ]
        assert versions[1].name == "Hotel Aurora Plus"


async def test_edit_of_approved_offer_keeps_published_version_until_approved_ac004(
    world: World,
) -> None:
    w, h = world, world.h
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora")
    await _approve_via_bot(w, offer_id)
    published_before = (await _offer_row(w, offer_id)).published_version_id

    await h.press(PROVIDER, PROV1_TG, OfferCb(action="edit", id=offer_id).pack())
    await h.say(PROVIDER, PROV1_TG, "Hotel Aurora Renovado")
    for _ in range(6):
        await h.press(PROVIDER, PROV1_TG, FormCb(action="keep").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="photos_done").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="submit").pack())
    assert h.last(PROVIDER, PROV1_TG) == t("offer.edited_pending", "es")

    offer = await _offer_row(w, offer_id)
    assert offer.status == OfferStatus.APROBADA
    assert offer.published_version_id == published_before
    async with w.factory() as session:
        items, total = await OfferQueryService(session).search_visible()
        assert total == 1
        assert items[0].name != "Hotel Aurora Renovado"  # el visitante sigue viendo lo aprobado
        # El prestador ve «En revisión» en su listado
        mine, _ = await OfferQueryService(session).list_provider_offers(
            provider_user_id=w.prov1_user_id, actor_role=UserRole.PRESTADOR
        )
        assert mine[0].has_pending_version is True

    # El admin ve la edición pendiente y la aprueba: ahora se publica la nueva versión
    h.clear()
    await _approve_via_bot(w, offer_id)
    offer = await _offer_row(w, offer_id)
    assert offer.published_version_id != published_before
    assert any(
        "edición" in m.lower() and "aprobada" in m.lower() for m in h.texts(PROVIDER, PROV1_TG)
    )
    async with w.factory() as session:
        items, _ = await OfferQueryService(session).search_visible()
        assert items[0].name == "Hotel Aurora Renovado"
        old = await session.get(OfferVersion, published_before)
        assert old is not None
        assert old.review_status == VersionReviewStatus.REEMPLAZADA


async def test_rejecting_a_pending_edit_keeps_old_version_visible(world: World) -> None:
    w, h = world, world.h
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora")
    await _approve_via_bot(w, offer_id)
    published = (await _offer_row(w, offer_id)).published_version_id
    await h.press(PROVIDER, PROV1_TG, OfferCb(action="edit", id=offer_id).pack())
    await h.say(PROVIDER, PROV1_TG, "Nombre Nuevo")
    for _ in range(6):
        await h.press(PROVIDER, PROV1_TG, FormCb(action="keep").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="photos_done").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="submit").pack())

    h.clear()
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="reject", id=offer_id).pack())
    await h.say(ADMIN, ADMIN_TG, "Descripción incompleta")
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="confirm", id=offer_id).pack())

    offer = await _offer_row(w, offer_id)
    assert offer.status == OfferStatus.APROBADA
    assert offer.published_version_id == published
    assert any("Descripción incompleta" in m for m in h.texts(PROVIDER, PROV1_TG))


async def test_suspend_hides_and_reactivate_restores_offer(world: World) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(w, "Hotel Visible")
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="suspend", id=offer_id).pack())
    await h.say(ADMIN, ADMIN_TG, "Queja de huésped")
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="confirm", id=offer_id).pack())
    assert (await _offer_row(w, offer_id)).status == OfferStatus.SUSPENDIDA
    async with w.factory() as session:
        assert (await OfferQueryService(session).search_visible())[1] == 0

    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="reactivate", id=offer_id).pack())
    assert (await _offer_row(w, offer_id)).status == OfferStatus.APROBADA
    async with w.factory() as session:
        assert (await OfferQueryService(session).search_visible())[1] == 1


async def test_provider_deactivate_and_activate_restores_previous_status_hu12(
    world: World,
) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(w, "Hotel Toggle")
    await h.press(PROVIDER, PROV1_TG, OfferCb(action="deactivate", id=offer_id).pack())
    assert (await _offer_row(w, offer_id)).status == OfferStatus.DESACTIVADA
    async with w.factory() as session:
        assert (await OfferQueryService(session).search_visible())[1] == 0
    await h.press(PROVIDER, PROV1_TG, OfferCb(action="activate", id=offer_id).pack())
    assert (await _offer_row(w, offer_id)).status == OfferStatus.APROBADA


async def test_provider_cannot_touch_other_providers_offer_br008(world: World) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(
        w, "Hotel Uno Privado", provider_user_id=w.prov1_user_id
    )
    for data in (
        OfferCb(action="detail", id=offer_id).pack(),
        OfferCb(action="edit", id=offer_id).pack(),
        OfferCb(action="deactivate", id=offer_id).pack(),
    ):
        h.clear()
        await h.press(PROVIDER, PROV2_TG, data)
        assert h.texts(PROVIDER, PROV2_TG) == [t("MSG-04", "es")], data
    assert (await _offer_row(w, offer_id)).status == OfferStatus.APROBADA


async def test_non_admin_cannot_review_offers_via_forged_callbacks(world: World) -> None:
    w, h = world, world.h
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora")
    for channel, tg in ((PROVIDER, PROV1_TG), (VISITOR, VISITOR_TG)):
        h.clear()
        await h.press(channel, tg, OfferAdminCb(action="approve", id=offer_id).pack())
        assert h.texts(channel, tg) == [t("MSG-04", "es")]
    assert (await _offer_row(w, offer_id)).status == OfferStatus.PENDIENTE


# ---------------------------------------------------------------------------------------
# Fase 7: búsqueda, detalle, idiomas y eventos (HU-17, HU-18, HU-29, C2, AC-005, AC-006)
# ---------------------------------------------------------------------------------------
async def test_guided_search_pagination_detail_and_language_fallback(world: World) -> None:
    w, h = world, world.h
    for index in range(7):
        await _direct_approved_offer(w, f"Hotel Café {index}")
    # Una oferta con traducción al inglés
    async with w.factory() as session:
        offer = (await session.execute(select(Offer).where(Offer.id == 1))).scalar_one()
        version = (
            await session.execute(select(OfferVersion).where(OfferVersion.offer_id == offer.id))
        ).scalar_one()
        version.name_en = "Coffee Hotel Zero"
        version.description_en = "English description"
        await session.commit()

    await h.say(VISITOR, VISITOR_TG, "/buscar")
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="mun", value=w.mun_id).pack())
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="type", value=2).pack())  # alojamiento
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="cat", value=0).pack())
    await h.say(VISITOR, VISITOR_TG, "cafe")  # palabra clave sin tilde encuentra «Café»
    assert t("search.results_title", "es", total=7, page=1, total_pages=2) in h.last(
        VISITOR, VISITOR_TG
    )
    keyboard = h.keyboards(VISITOR, VISITOR_TG)
    assert sum(cb.startswith("sch:detail") for cb in keyboard) == 5  # 5 por página

    await h.press(VISITOR, VISITOR_TG, SearchCb(action="page", page=2).pack())
    assert t("search.results_title", "es", total=7, page=2, total_pages=2) in h.last(
        VISITOR, VISITOR_TG
    )

    # Detalle en español y, tras /idioma, en inglés con respaldo a español (AC-005)
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=1, page=1).pack())
    assert "Hotel Café 0" in h.last(VISITOR, VISITOR_TG)
    await h.press(VISITOR, VISITOR_TG, "lang:en")
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=1, page=1).pack())
    assert "Coffee Hotel Zero" in h.last(VISITOR, VISITOR_TG)
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=2, page=1).pack())
    assert "Hotel Café 1" in h.last(VISITOR, VISITOR_TG)  # sin traducción: español


async def test_search_without_results_and_hidden_offers_never_appear(world: World) -> None:
    w, h = world, world.h
    pending_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Pendiente")
    await h.say(VISITOR, VISITOR_TG, "/buscar")
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="mun", value=0).pack())
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="type", value=0).pack())
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="skip").pack())
    assert h.last(VISITOR, VISITOR_TG) == t("search.empty", "es")
    # Detalle forjado de una oferta pendiente: no disponible
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=pending_id).pack())
    assert h.last(VISITOR, VISITOR_TG) == t("search.detail_unavailable", "es")


async def test_deactivated_municipality_or_category_hides_offers_and_restores(
    world: World,
) -> None:
    w = world
    await _direct_approved_offer(w, "Hotel Municipio")
    async with w.factory() as session:
        mun = await session.get(Municipality, w.mun_id)
        assert mun is not None
        mun.status = TaxonomyStatus.INACTIVO
        await session.commit()
    async with w.factory() as session:
        assert (await OfferQueryService(session).search_visible())[1] == 0
        mun = await session.get(Municipality, w.mun_id)
        assert mun is not None
        mun.status = TaxonomyStatus.ACTIVO
        await session.commit()
    async with w.factory() as session:
        assert (await OfferQueryService(session).search_visible())[1] == 1


async def test_events_ordered_by_start_and_expire_after_end_date_c2_ac006(world: World) -> None:
    w, h = world, world.h
    late = await _direct_approved_offer(
        w, "Feria Tardía", offer_type=OfferType.EVENTO, start=date(2030, 8, 1), end=date(2030, 8, 3)
    )
    early = await _direct_approved_offer(
        w,
        "Feria Temprana",
        offer_type=OfferType.EVENTO,
        start=date(2030, 3, 1),
        end=date(2030, 3, 2),
    )
    async with w.factory() as session:
        items, total = await OfferQueryService(session).search_visible(events_only=True)
        assert total == 2
        assert [i.offer.id for i in items] == [early, late]

    await h.say(VISITOR, VISITOR_TG, "/eventos")
    assert t("search.events_title", "es", total=2, page=1, total_pages=1) in h.last(
        VISITOR, VISITOR_TG
    )

    scheduler = SchedulerService(w.factory)
    # El último día del evento todavía es visible (end_date == hoy)
    assert await scheduler.expire_past_events(today=date(2030, 3, 2)) == 0
    # Al día siguiente a la fecha de fin: se oculta (vigencia inactiva) sin cambiar su estado
    assert await scheduler.expire_past_events(today=date(2030, 3, 3)) == 1
    offer = await _offer_row(w, early)
    assert offer.event_validity == EventValidityStatus.INACTIVA
    assert offer.status == OfferStatus.APROBADA
    async with w.factory() as session:
        items, total = await OfferQueryService(session).search_visible(events_only=True)
        assert [i.offer.id for i in items] == [late]
        assert await OfferQueryService(session).get_visible_detail(early) is None
    # Idempotente: no vuelve a actualizar
    assert await scheduler.expire_past_events(today=date(2030, 3, 4)) == 0
    # Un evento vencido tampoco admite solicitudes (BR-007)
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="new", id=early).pack())
    assert h.last(VISITOR, VISITOR_TG) == t("req.not_available", "es")


async def test_expired_event_hidden_by_query_even_if_job_did_not_run(world: World) -> None:
    w = world
    event_id = await _direct_approved_offer(
        w,
        "Feria Puntual",
        offer_type=OfferType.EVENTO,
        start=date(2030, 3, 1),
        end=date(2030, 3, 2),
    )
    async with w.factory() as session:

        async def visible_on(day: date) -> list[int]:
            rows = await session.execute(build_visible_offers_query(today=day))
            return [o.id for o in rows.scalars().all()]

        assert await visible_on(date(2030, 3, 2)) == [event_id]
        # Sin ejecutar el job de medianoche, al día siguiente ya no se muestra
        assert await visible_on(date(2030, 3, 3)) == []
    offer = await _offer_row(w, event_id)
    assert offer.event_validity == EventValidityStatus.ACTIVA


async def test_expired_event_becomes_visible_again_after_approved_edit_with_new_dates(
    world: World,
) -> None:
    w = world
    event_id = await _direct_approved_offer(
        w, "Feria Anual", offer_type=OfferType.EVENTO, start=date(2030, 3, 1), end=date(2030, 3, 2)
    )
    # Pasa la fecha (en el futuro simulado) y el job lo marca como inactivo
    assert await SchedulerService(w.factory).expire_past_events(today=date(2030, 3, 3)) == 1
    assert (await _offer_row(w, event_id)).event_validity == EventValidityStatus.INACTIVA

    async with w.factory() as session:
        service = OfferService(session)
        await service.edit_offer(
            offer_id=event_id,
            provider_user_id=w.prov1_user_id,
            actor_role=UserRole.PRESTADOR,
            content=OfferContentInput(
                name="Feria Anual",
                description="Nueva edición",
                contact="300",
                map_url="https://maps.example.com/x",
                start_date=date(2031, 3, 1),
                end_date=date(2031, 3, 2),
            ),
        )
        # Mientras la edición está pendiente, sigue oculto
        assert (await _offer_row(w, event_id)).event_validity == EventValidityStatus.INACTIVA
        await service.review_offer(
            offer_id=event_id, approve=True, actor_id=w.admin_id, actor_role=UserRole.ADMIN
        )
        await session.commit()

    assert (await _offer_row(w, event_id)).event_validity == EventValidityStatus.ACTIVA
    async with w.factory() as session:
        items, _ = await OfferQueryService(session).search_visible(events_only=True)
        assert [i.offer.id for i in items] == [event_id]


# ---------------------------------------------------------------------------------------
# Fase 8: solicitudes (HU-13, HU-19, HU-20, BR-007, BR-008, BR-014, AC-007, AC-008, AC-010)
# ---------------------------------------------------------------------------------------
async def _send_request(w: World, offer_id: int, message: str, *, share: bool | None) -> None:
    h = w.h
    await h.press(
        VISITOR, VISITOR_TG, RequestCb(action="new", id=offer_id).pack(), username="turista"
    )
    await h.say(VISITOR, VISITOR_TG, message, username="turista")
    if share is not None:
        await h.press(
            VISITOR,
            VISITOR_TG,
            RequestCb(action="share", id=1 if share else 0).pack(),
            username="turista",
        )
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="send").pack(), username="turista")


async def test_request_flow_privacy_reply_and_close(world: World) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(w, "Hotel Reserva")

    # Sin compartir @usuario: el prestador NO ve el username (BR-014)
    await _send_request(w, offer_id, "¿Hay habitación para el 10?", share=False)
    assert h.last(VISITOR, VISITOR_TG) == t("req.sent", "es")
    notice = h.last(PROVIDER, PROV1_TG)
    assert "¿Hay habitación para el 10?" in notice
    assert "@turista" not in notice
    assert "U3001" in notice  # nombre público del visitante

    # Compartiendo @usuario: sí aparece
    await _send_request(w, offer_id, "Segunda consulta", share=True)
    assert "@turista" in h.last(PROVIDER, PROV1_TG)

    async with w.factory() as session:
        requests = (
            (await session.execute(select(TouristRequest).order_by(TouristRequest.id)))
            .scalars()
            .all()
        )
        assert [r.status for r in requests] == [RequestStatus.NUEVA, RequestStatus.NUEVA]
        assert [r.share_username for r in requests] == [False, True]
        first_id = requests[0].id

    # El prestador lista, abre y responde; el visitante recibe la respuesta por SU bot
    await h.say(PROVIDER, PROV1_TG, "/solicitudes")
    assert any(cb.startswith("req:detail") for cb in h.keyboards(PROVIDER, PROV1_TG))
    await h.press(PROVIDER, PROV1_TG, RequestCb(action="detail", id=first_id).pack())
    assert "¿Hay habitación para el 10?" in h.last(PROVIDER, PROV1_TG)
    await h.press(PROVIDER, PROV1_TG, RequestCb(action="reply", id=first_id).pack())
    await h.say(PROVIDER, PROV1_TG, "Sí, con gusto")
    await h.press(PROVIDER, PROV1_TG, RequestCb(action="send").pack())
    assert h.last(PROVIDER, PROV1_TG) == t("req.reply_sent", "es")
    assert "Sí, con gusto" in h.last(VISITOR, VISITOR_TG)
    assert "Hotel Uno" in h.last(VISITOR, VISITOR_TG)

    await h.press(PROVIDER, PROV1_TG, RequestCb(action="close", id=first_id).pack())
    async with w.factory() as session:
        req = await session.get(TouristRequest, first_id)
        assert req is not None
        assert req.status == RequestStatus.CERRADA
        assert req.response_text == "Sí, con gusto"
        assert req.answered_at is not None
        assert req.closed_at is not None


async def test_request_without_telegram_username_skips_share_question(world: World) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(w, "Hotel Sin Username")
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="new", id=offer_id).pack())
    await h.say(VISITOR, VISITOR_TG, "Consulta rápida")  # sin username en el update
    assert t("req.ask_share", "es") not in h.texts(VISITOR, VISITOR_TG)
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="send").pack())
    async with w.factory() as session:
        req = (await session.execute(select(TouristRequest))).scalar_one()
        assert req.share_username is False


async def test_request_message_limit_500_chars_ac010(world: World) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(w, "Hotel Límite")
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="new", id=offer_id).pack())
    await h.say(VISITOR, VISITOR_TG, "x" * 501)
    assert "Entrada inválida" in h.last(VISITOR, VISITOR_TG)
    async with w.factory() as session:
        assert (await session.execute(select(func.count(TouristRequest.id)))).scalar_one() == 0
    await h.say(VISITOR, VISITOR_TG, "x" * 500)  # exactamente 500: avanza a confirmar
    assert "Compartir @usuario" in h.last(VISITOR, VISITOR_TG) or t(
        "req.ask_share", "es"
    ) in h.last(VISITOR, VISITOR_TG)


async def test_request_to_hidden_offer_is_rejected_br007(world: World) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(w, "Hotel Oculto")
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="suspend", id=offer_id).pack())
    await h.say(ADMIN, ADMIN_TG, "Revisión")
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="confirm", id=offer_id).pack())
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="new", id=offer_id).pack())
    assert h.last(VISITOR, VISITOR_TG) == t("req.not_available", "es")
    async with w.factory() as session:
        assert (await session.execute(select(func.count(TouristRequest.id)))).scalar_one() == 0


async def test_provider_cannot_see_or_answer_other_providers_requests_br008(
    world: World,
) -> None:
    w, h = world, world.h
    offer_id = await _direct_approved_offer(w, "Hotel Uno Solo", provider_user_id=w.prov1_user_id)
    await _send_request(w, offer_id, "Hola", share=False)
    async with w.factory() as session:
        req_id = (await session.execute(select(TouristRequest.id))).scalar_one()
    for data in (
        RequestCb(action="detail", id=req_id).pack(),
        RequestCb(action="reply", id=req_id).pack(),
        RequestCb(action="close", id=req_id).pack(),
    ):
        h.clear()
        await h.press(PROVIDER, PROV2_TG, data)
        assert h.texts(PROVIDER, PROV2_TG) == [t("MSG-04", "es")], data
    # Su listado no incluye solicitudes ajenas
    h.clear()
    await h.say(PROVIDER, PROV2_TG, "/solicitudes")
    assert h.last(PROVIDER, PROV2_TG).startswith(t("req.list_empty", "es"))


async def test_suspended_provider_blocked_from_requests_msg03(world: World) -> None:
    w, h = world, world.h
    async with w.factory() as session:
        await UserService(session).change_provider_status(
            (
                await session.execute(
                    select(ProviderProfile.id).where(ProviderProfile.user_id == w.prov1_user_id)
                )
            ).scalar_one(),
            ProviderStatus.SUSPENDIDO,
            w.admin_id,
            UserRole.ADMIN,
        )
        await session.commit()
    await h.say(PROVIDER, PROV1_TG, "/solicitudes")
    assert h.last(PROVIDER, PROV1_TG) == t("MSG-03", "es")


# ---------------------------------------------------------------------------------------
# Fase 9: reportes y auditoría (HU-08, HU-30, AC-009, AC-012)
# ---------------------------------------------------------------------------------------
async def test_report_numbers_match_database_and_audit_lists_events(world: World) -> None:
    w, h = world, world.h
    approved = await _direct_approved_offer(w, "Hotel Reporte 1")
    await _direct_approved_offer(w, "Hotel Reporte 2")
    await _create_offer_via_bot(w, PROV2_TG, "Hotel Pendiente")
    await _direct_approved_offer(
        w,
        "Feria Reporte",
        offer_type=OfferType.EVENTO,
        start=date(2035, 1, 1),
        end=date(2035, 1, 2),
    )
    await _send_request(w, approved, "Consulta", share=False)

    async with w.factory() as session:
        report = await ReportService(session).activity_report(UserRole.ADMIN)
        db_total = (await session.execute(select(func.count(Offer.id)))).scalar_one()
        db_approved = (
            await session.execute(
                select(func.count(Offer.id)).where(Offer.status == OfferStatus.APROBADA)
            )
        ).scalar_one()
    assert report.total_offers == db_total == 4
    assert report.approved_offers == db_approved == 3
    assert report.pending_offers == 1
    assert report.active_providers == 2
    assert report.active_events == 1
    assert report.total_requests == 1
    assert dict(report.offers_by_municipality)["Manizales"] == 4

    h.clear()
    await h.say(ADMIN, ADMIN_TG, "/reportes")
    text_report = h.last(ADMIN, ADMIN_TG)
    assert "Ofertas totales: 4" in text_report
    assert "Ofertas aprobadas: 3" in text_report
    assert "Solicitudes totales: 1" in text_report
    assert "Manizales: 4" in text_report

    h.clear()
    await h.say(ADMIN, ADMIN_TG, "/audit")
    audit_text = h.last(ADMIN, ADMIN_TG)
    assert audit_text.startswith("Últimos 20 eventos de auditoría")
    assert audit_text.count("→") == 20  # exactamente los últimos 20
    h.clear()
    await h.press(ADMIN, ADMIN_TG, "menu:audit")
    assert h.last(ADMIN, ADMIN_TG).startswith("Últimos")


async def test_reports_and_audit_forbidden_for_provider_and_visitor_bots(world: World) -> None:
    h = world.h
    for channel, tg in ((PROVIDER, PROV1_TG), (VISITOR, VISITOR_TG)):
        for command in ("/reportes", "/audit", "/ofertas"):
            h.clear()
            await h.say(channel, tg, command)
            assert h.texts(channel, tg) == [t("MSG-04", "es")], (channel, command)
    # Servicio directo: solo admin
    async with world.factory() as session:
        with pytest.raises(Exception, match="no autorizado"):
            await ReportService(session).activity_report(UserRole.PRESTADOR)


async def test_audit_log_is_append_only_for_new_flows(world: World) -> None:
    w = world
    await _direct_approved_offer(w, "Hotel Auditoría")
    async with w.factory() as session:
        with pytest.raises(DBAPIError):
            await session.execute(text("UPDATE audit_log SET reason = 'x'"))
        await session.rollback()
    async with w.factory() as session:
        with pytest.raises(DBAPIError):
            await session.execute(text("DELETE FROM audit_log"))
        await session.rollback()


# ---------------------------------------------------------------------------------------
# Fase 9/10: notificaciones resilientes y mensajes de listado
# ---------------------------------------------------------------------------------------
async def test_admin_offer_list_filters_and_empty_state(world: World) -> None:
    w, h = world, world.h
    await h.say(ADMIN, ADMIN_TG, "/ofertas")
    assert t("aof.empty", "es") in h.last(ADMIN, ADMIN_TG)
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Lista")
    h.clear()
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="list", status="pending").pack())
    assert OfferAdminCb(action="detail", id=offer_id, status="pending", page=1).pack() in (
        h.keyboards(ADMIN, ADMIN_TG)
    )
    h.clear()
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="list", status="approved").pack())
    assert t("aof.empty", "es") in h.last(ADMIN, ADMIN_TG)
    h.clear()
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="detail", id=offer_id).pack())
    detail = h.last(ADMIN, ADMIN_TG)
    assert "Hotel Lista" in detail
    assert "Hotel Uno" in detail  # empresa del prestador
