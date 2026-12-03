"""Pruebas de integración de reglas de negocio contra PostgreSQL 16 real."""

import os
from collections.abc import AsyncIterator
from datetime import date

import pytest
from app.core.enums import (
    BotChannel,
    OfferStatus,
    OfferType,
    ProviderStatus,
    RequestStatus,
    TaxonomyStatus,
    UserRole,
    VersionReviewStatus,
)
from app.core.exceptions import (
    DomainValidationError,
    DuplicateOfferError,
    OwnershipError,
    PermissionDeniedError,
    TaxonomyInUseError,
)
from app.db.session import create_db_engine, create_session_factory
from app.offers.models import MAX_PHOTO_SIZE_BYTES
from app.offers.requests.service import RequestService
from app.offers.service import OfferContentInput, OfferService, PhotoInput
from app.offers.taxonomy.service import TaxonomyService
from app.users.models import ProviderProfile, User
from app.users.service import UserService
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/eje_turismo_test",
)


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_db_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE requests, offer_photos, offer_versions, offers, "
                "categories, municipalities, provider_profiles, users RESTART IDENTITY CASCADE"
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = create_session_factory(db_engine)
    async with factory() as session:
        yield session


async def _setup_admin_and_taxonomy(
    session: AsyncSession,
) -> tuple[User, int, int]:
    admin = User(
        channel=str(BotChannel.ADMIN),
        telegram_id=100001,
        role=UserRole.ADMIN,
        language="es",
        public_name="Admin Test",
    )
    session.add(admin)
    await session.flush()

    tax = TaxonomyService(session)
    mun = await tax.create_municipality("Manizales", "Capital", admin.id, UserRole.ADMIN)
    cat = await tax.create_category(
        OfferType.ALOJAMIENTO, "Finca cafetera", "Alojamiento rural", admin.id, UserRole.ADMIN
    )
    return admin, mun.id, cat.id


async def _create_provider(
    session: AsyncSession,
    telegram_id: int,
    company_name: str,
    admin: User,
    approve: bool = True,
) -> tuple[User, ProviderProfile]:
    users = UserService(session)
    profile = await users.register_provider(
        telegram_id=telegram_id,
        public_name=f"User {telegram_id}",
        username=f"user_{telegram_id}",
        company_name=company_name,
        offer_type=OfferType.ALOJAMIENTO,
        phone="3001112233",
        email=f"{telegram_id}@example.com",
    )
    if approve:
        await users.change_provider_status(
            profile.id, ProviderStatus.APROBADO, admin.id, UserRole.ADMIN
        )
    user = await users.get_by_telegram_id(telegram_id, channel=BotChannel.PROVIDER)
    assert user is not None
    return user, profile


def _sample_content(name: str = "Finca El Paraíso") -> OfferContentInput:
    return OfferContentInput(
        name=name,
        description="Experiencia cafetera auténtica",
        contact="+57 300 000 0000",
        latitude=5.0689,
        longitude=-75.5174,
        schedule="08:00 - 18:00",
    )


async def test_permission_messages_msg_01_to_04(db_session: AsyncSession) -> None:
    admin, mun_id, cat_id = await _setup_admin_and_taxonomy(db_session)
    users = UserService(db_session)
    offers = OfferService(db_session)

    visitor = await users.get_or_create_visitor(200001, "Visitante")
    with pytest.raises(PermissionDeniedError) as exc_04:
        await offers.create_offer(
            provider_user_id=visitor.id,
            actor_role=UserRole.VISITANTE,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=cat_id,
            content=_sample_content(),
        )
    assert exc_04.value.code == "MSG-04"

    p_user, profile = await _create_provider(
        db_session, 200002, "Finca Pendiente", admin, approve=False
    )
    with pytest.raises(PermissionDeniedError) as exc_01:
        await offers.create_offer(
            provider_user_id=p_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=cat_id,
            content=_sample_content(),
        )
    assert exc_01.value.code == "MSG-01"

    await users.change_provider_status(
        profile.id, ProviderStatus.RECHAZADO, admin.id, UserRole.ADMIN, reason="Incompleto"
    )
    with pytest.raises(PermissionDeniedError) as exc_02:
        await offers.create_offer(
            provider_user_id=p_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=cat_id,
            content=_sample_content(),
        )
    assert exc_02.value.code == "MSG-02"

    await users.change_provider_status(
        profile.id, ProviderStatus.APROBADO, admin.id, UserRole.ADMIN
    )
    await users.change_provider_status(
        profile.id, ProviderStatus.SUSPENDIDO, admin.id, UserRole.ADMIN, reason="Revisión"
    )
    with pytest.raises(PermissionDeniedError) as exc_03:
        await offers.create_offer(
            provider_user_id=p_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=cat_id,
            content=_sample_content(),
        )
    assert exc_03.value.code == "MSG-03"


async def test_ownership_on_offers_and_requests(db_session: AsyncSession) -> None:
    admin, mun_id, cat_id = await _setup_admin_and_taxonomy(db_session)
    p1_user, _ = await _create_provider(db_session, 300001, "Empresa Uno", admin)
    p2_user, _ = await _create_provider(db_session, 300002, "Empresa Dos", admin)
    visitor = await UserService(db_session).get_or_create_visitor(300003, "Turista")

    offers = OfferService(db_session)
    requests = RequestService(db_session)

    created = await offers.create_offer(
        provider_user_id=p1_user.id,
        actor_role=UserRole.PRESTADOR,
        offer_type=OfferType.ALOJAMIENTO,
        municipality_id=mun_id,
        category_id=cat_id,
        content=_sample_content("Finca Uno"),
    )
    await offers.change_offer_status(
        offer_id=created.offer.id,
        target_status=OfferStatus.APROBADA,
        actor_id=admin.id,
        actor_role=UserRole.ADMIN,
    )
    req = await requests.create_request(
        offer_id=created.offer.id,
        visitor_user_id=visitor.id,
        message="¿Tienen disponibilidad este fin de semana?",
        share_username=False,
    )

    with pytest.raises(OwnershipError):
        await offers.get_provider_offer(created.offer.id, p2_user.id, UserRole.PRESTADOR)
    with pytest.raises(OwnershipError):
        await offers.edit_offer(
            offer_id=created.offer.id,
            provider_user_id=p2_user.id,
            actor_role=UserRole.PRESTADOR,
            content=_sample_content("Intento ajeno"),
        )
    with pytest.raises(OwnershipError):
        await requests.respond_request(
            request_id=req.id,
            provider_user_id=p2_user.id,
            actor_role=UserRole.PRESTADOR,
            response_text="Respuesta ilegítima",
        )


async def test_visibility_rules_provider_municipality_category_and_events(
    db_session: AsyncSession,
) -> None:
    admin, mun_id, cat_id = await _setup_admin_and_taxonomy(db_session)
    p_user, profile = await _create_provider(db_session, 400001, "Operador Visibilidad", admin)
    users = UserService(db_session)
    tax = TaxonomyService(db_session)
    offers = OfferService(db_session)

    created = await offers.create_offer(
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
        offer_type=OfferType.ALOJAMIENTO,
        municipality_id=mun_id,
        category_id=cat_id,
        content=_sample_content("Hotel Nevado"),
    )
    await offers.change_offer_status(
        offer_id=created.offer.id,
        target_status=OfferStatus.APROBADA,
        actor_id=admin.id,
        actor_role=UserRole.ADMIN,
    )
    assert len(await offers.list_visible_offers()) == 1

    # Suspender prestador oculta sin cambiar estado de oferta
    await users.change_provider_status(
        profile.id, ProviderStatus.SUSPENDIDO, admin.id, UserRole.ADMIN
    )
    assert len(await offers.list_visible_offers()) == 0
    assert created.offer.status == OfferStatus.APROBADA
    await users.change_provider_status(
        profile.id, ProviderStatus.APROBADO, admin.id, UserRole.ADMIN
    )
    assert len(await offers.list_visible_offers()) == 1

    # Desactivar municipio oculta sus ofertas (AC-012, C5)
    await tax.set_municipality_status(mun_id, TaxonomyStatus.INACTIVO, admin.id, UserRole.ADMIN)
    assert len(await offers.list_visible_offers()) == 0
    await tax.set_municipality_status(mun_id, TaxonomyStatus.ACTIVO, admin.id, UserRole.ADMIN)
    assert len(await offers.list_visible_offers()) == 1

    # Desactivar categoría oculta sus ofertas
    await tax.set_category_status(cat_id, TaxonomyStatus.INACTIVO, admin.id, UserRole.ADMIN)
    assert len(await offers.list_visible_offers()) == 0
    await tax.set_category_status(cat_id, TaxonomyStatus.ACTIVO, admin.id, UserRole.ADMIN)
    assert len(await offers.list_visible_offers()) == 1

    # BR-010: no se puede eliminar municipio/categoría con ofertas asociadas
    with pytest.raises(TaxonomyInUseError):
        await tax.delete_municipality(mun_id, admin.id, UserRole.ADMIN)
    with pytest.raises(TaxonomyInUseError):
        await tax.delete_category(cat_id, admin.id, UserRole.ADMIN)


async def test_versioning_and_deactivation_restore(db_session: AsyncSession) -> None:
    admin, mun_id, cat_id = await _setup_admin_and_taxonomy(db_session)
    p_user, _ = await _create_provider(db_session, 500001, "Operador Versiones", admin)
    offers = OfferService(db_session)

    created = await offers.create_offer(
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
        offer_type=OfferType.ALOJAMIENTO,
        municipality_id=mun_id,
        category_id=cat_id,
        content=_sample_content("Finca Original"),
    )
    await offers.change_offer_status(
        offer_id=created.offer.id,
        target_status=OfferStatus.APROBADA,
        actor_id=admin.id,
        actor_role=UserRole.ADMIN,
    )
    v1_id = created.offer.published_version_id
    assert v1_id is not None

    # Editar aprobada crea v2 pendiente y mantiene v1 publicada
    edit1 = await offers.edit_offer(
        offer_id=created.offer.id,
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
        content=_sample_content("Finca Editada 1"),
    )
    assert created.offer.status == OfferStatus.APROBADA
    assert created.offer.published_version_id == v1_id
    assert edit1.version.review_status == VersionReviewStatus.PENDIENTE

    # Segunda edición reemplaza v2 pendiente (máx. 1 pendiente)
    edit2 = await offers.edit_offer(
        offer_id=created.offer.id,
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
        content=_sample_content("Finca Editada 2"),
    )
    await db_session.refresh(edit1.version)
    assert edit1.version.review_status == VersionReviewStatus.REEMPLAZADA
    assert edit2.version.review_status == VersionReviewStatus.PENDIENTE

    # Rechazar no cambia v1 publicada
    await offers.review_pending_version(
        offer_id=created.offer.id,
        target_status=VersionReviewStatus.RECHAZADA,
        actor_id=admin.id,
        actor_role=UserRole.ADMIN,
        reason="Foto borrosa",
    )
    assert created.offer.published_version_id == v1_id

    # Nueva edición y aprobación reemplaza v1
    edit3 = await offers.edit_offer(
        offer_id=created.offer.id,
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
        content=_sample_content("Finca Editada 3"),
    )
    await offers.review_pending_version(
        offer_id=created.offer.id,
        target_status=VersionReviewStatus.APROBADA,
        actor_id=admin.id,
        actor_role=UserRole.ADMIN,
    )
    await db_session.refresh(created.version)
    assert created.offer.published_version_id == edit3.version.id
    assert created.version.review_status == VersionReviewStatus.REEMPLAZADA

    # Desactivar y reactivar devuelve exactamente al estado previo (aprobada)
    await offers.change_offer_status(
        offer_id=created.offer.id,
        target_status=OfferStatus.DESACTIVADA,
        actor_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
    )
    assert created.offer.status == OfferStatus.DESACTIVADA
    assert created.offer.status_before_deactivation == OfferStatus.APROBADA
    await offers.change_offer_status(
        offer_id=created.offer.id,
        target_status=OfferStatus.APROBADA,
        actor_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
    )
    assert created.offer.status == OfferStatus.APROBADA
    assert created.offer.status_before_deactivation is None


async def test_duplicates_photos_and_events(db_session: AsyncSession) -> None:
    admin, mun_id, cat_id = await _setup_admin_and_taxonomy(db_session)
    p1_user, _ = await _create_provider(db_session, 600001, "Operador A", admin)
    p2_user, _ = await _create_provider(db_session, 600002, "Operador B", admin)
    offers = OfferService(db_session)

    # 10 fotos de exactamente 2 MB (C1)
    max_photos = [
        PhotoInput(telegram_file_id=f"file_{i}", file_size_bytes=MAX_PHOTO_SIZE_BYTES)
        for i in range(10)
    ]
    base_content = OfferContentInput(
        name="Café   La   Sierra",
        description="Café de origen",
        contact="3001234567",
        map_url="https://maps.google.com/?q=5.07,-75.51",
        schedule="09:00 - 20:00",
        photos=max_photos,
    )
    first = await offers.create_offer(
        provider_user_id=p1_user.id,
        actor_role=UserRole.PRESTADOR,
        offer_type=OfferType.ALOJAMIENTO,
        municipality_id=mun_id,
        category_id=cat_id,
        content=base_content,
    )
    assert first.is_possible_duplicate is False

    # Duplicado propio rechazado (AC-016)
    with pytest.raises(DuplicateOfferError):
        await offers.create_offer(
            provider_user_id=p1_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=cat_id,
            content=_sample_content("cafe la sierra"),
        )

    # Duplicado de otro prestador se guarda marcado (AC-013, C7)
    other = await offers.create_offer(
        provider_user_id=p2_user.id,
        actor_role=UserRole.PRESTADOR,
        offer_type=OfferType.ALOJAMIENTO,
        municipality_id=mun_id,
        category_id=cat_id,
        content=_sample_content("CAFE LA SIERRA"),
    )
    assert other.is_possible_duplicate is True

    # 11 fotos rechazadas y 2.01 MB rechazadas (C6)
    with pytest.raises(DomainValidationError):
        await offers.create_offer(
            provider_user_id=p1_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=cat_id,
            content=OfferContentInput(
                name="Demasiadas Fotos",
                description="Desc",
                contact="300",
                map_url="https://maps.google.com",
                schedule="08:00",
                photos=[
                    PhotoInput(telegram_file_id=f"f{i}", file_size_bytes=1024)
                    for i in range(11)
                ],
            ),
        )
    with pytest.raises(DomainValidationError):
        await offers.create_offer(
            provider_user_id=p1_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=cat_id,
            content=OfferContentInput(
                name="Foto Pesada",
                description="Desc",
                contact="300",
                map_url="https://maps.google.com",
                schedule="08:00",
                photos=[
                    PhotoInput(
                        telegram_file_id="heavy",
                        file_size_bytes=int(2.01 * 1024 * 1024),
                    )
                ],
            ),
        )

    # Eventos: fecha_fin < fecha_inicio rechazada (A6) y C2 (último día visible)
    with pytest.raises(DomainValidationError):
        await offers.create_offer(
            provider_user_id=p1_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.EVENTO,
            municipality_id=mun_id,
            category_id=None,
            content=OfferContentInput(
                name="Evento Inválido",
                description="Desc",
                contact="300",
                map_url="https://maps.google.com",
                start_date=date(2030, 5, 10),
                end_date=date(2030, 5, 9),
            ),
        )

    event_created = await offers.create_offer(
        provider_user_id=p1_user.id,
        actor_role=UserRole.PRESTADOR,
        offer_type=OfferType.EVENTO,
        municipality_id=mun_id,
        category_id=None,
        content=OfferContentInput(
            name="Feria de Manizales",
            description="Evento cultural",
            contact="300",
            map_url="https://maps.google.com",
            start_date=date(2030, 5, 1),
            end_date=date(2030, 5, 1),
        ),
    )
    await offers.change_offer_status(
        offer_id=event_created.offer.id,
        target_status=OfferStatus.APROBADA,
        actor_id=admin.id,
        actor_role=UserRole.ADMIN,
    )

    # C2: el mismo día (2030-05-01) sigue visible
    assert await offers.expire_past_events(today_bogota=date(2030, 5, 1)) == 0
    assert len(await offers.list_visible_offers(offer_type=OfferType.EVENTO)) == 1

    # Al día siguiente (2030-05-02) pasa a vigencia inactiva sin cambiar estado de oferta
    assert await offers.expire_past_events(today_bogota=date(2030, 5, 2)) == 1
    assert event_created.offer.status == OfferStatus.APROBADA
    assert len(await offers.list_visible_offers(offer_type=OfferType.EVENTO)) == 0


async def test_requests_validation_and_lifecycle(db_session: AsyncSession) -> None:
    admin, mun_id, cat_id = await _setup_admin_and_taxonomy(db_session)
    p_user, _ = await _create_provider(db_session, 700001, "Operador Req", admin)
    visitor = await UserService(db_session).get_or_create_visitor(700002, "Turista")
    offers = OfferService(db_session)
    requests = RequestService(db_session)

    pending = await offers.create_offer(
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
        offer_type=OfferType.ALOJAMIENTO,
        municipality_id=mun_id,
        category_id=cat_id,
        content=_sample_content("Finca Req"),
    )

    # A5: oferta no aprobada no recibe solicitudes
    with pytest.raises(DomainValidationError):
        await requests.create_request(
            offer_id=pending.offer.id,
            visitor_user_id=visitor.id,
            message="Hola",
            share_username=False,
        )

    await offers.change_offer_status(
        offer_id=pending.offer.id,
        target_status=OfferStatus.APROBADA,
        actor_id=admin.id,
        actor_role=UserRole.ADMIN,
    )

    # Mensaje > 500 caracteres rechazado
    with pytest.raises(DomainValidationError):
        await requests.create_request(
            offer_id=pending.offer.id,
            visitor_user_id=visitor.id,
            message="x" * 501,
            share_username=True,
        )

    req = await requests.create_request(
        offer_id=pending.offer.id,
        visitor_user_id=visitor.id,
        message="Quisiera reservar para 2 personas",
        share_username=True,
    )
    assert req.status == RequestStatus.NUEVA

    await requests.respond_request(
        request_id=req.id,
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
        response_text="Con gusto, tenemos cupo.",
    )
    assert req.status == RequestStatus.RESPONDIDA

    await requests.close_request(
        request_id=req.id,
        provider_user_id=p_user.id,
        actor_role=UserRole.PRESTADOR,
    )
    assert req.status == RequestStatus.CERRADA
