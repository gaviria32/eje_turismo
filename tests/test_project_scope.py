"""Cobertura del enunciado: guía de municipios, interés en reservar, horarios y ubicación."""

from datetime import date, timedelta

import pytest
from aiogram.methods import SendVenue
from app.bot.callbacks import FormCb, RequestCb, SearchCb, TownCb
from app.core.enums import OfferStatus, OfferType, RequestType, UserRole
from app.core.exceptions import DomainValidationError
from app.core.i18n import t
from app.db.seeds import INITIAL_CATEGORIES
from app.offers.requests.models import TouristRequest
from app.offers.requests.service import validate_reservation
from app.offers.service import OfferContentInput, OfferService
from app.offers.taxonomy.models import Municipality
from sqlalchemy import select

from tests.test_phases_5_to_9 import (  # noqa: F401 - fixtures reutilizadas
    PROV1_TG,
    PROVIDER,
    VISITOR,
    VISITOR_TG,
    World,
    _direct_approved_offer,
    db_engine,
    session_factory,
    world,
)

# --------------------------------------------------------------------------- municipios


async def test_town_guide_shows_description_counts_and_filtered_offers(
    world: World,  # noqa: F811
) -> None:
    w, h = world, world.h
    hotel = await _direct_approved_offer(w, "Hotel Aurora")
    await _direct_approved_offer(w, "Café de la Plaza", offer_type=OfferType.RESTAURANTE)
    async with w.factory() as session:
        town = await session.get(Municipality, w.mun_id)
        assert town is not None
        town.description = "Capital de Caldas. Zonas: centro histórico, Chipre, Cable."
        await session.commit()

    await h.press(VISITOR, VISITOR_TG, "menu:municipalities")
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t("town.list_title", "es")
    assert TownCb(action="view", id=w.mun_id).pack() in h.keyboards(VISITOR, VISITOR_TG)

    await h.press(VISITOR, VISITOR_TG, TownCb(action="view", id=w.mun_id).pack())
    detail = h.texts(VISITOR, VISITOR_TG)[-1]
    assert "Manizales" in detail and "Chipre" in detail
    assert "Ofertas disponibles: 2" in detail
    lodging = TownCb(action="offers", id=w.mun_id, kind="alojamiento").pack()
    assert lodging in h.keyboards(VISITOR, VISITOR_TG)

    # «Alojamiento (1)» abre la lista real ya filtrada por municipio y tipo
    await h.press(VISITOR, VISITOR_TG, lodging)
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t(
        "search.results_title", "es", total=1, page=1, total_pages=1
    )
    assert SearchCb(action="detail", value=hotel).pack() in h.keyboards(VISITOR, VISITOR_TG)


async def test_towns_command_and_menu_button(world: World) -> None:  # noqa: F811
    h = world.h
    await h.say(VISITOR, VISITOR_TG, "/start")
    assert "menu:municipalities" in h.keyboards(VISITOR, VISITOR_TG)
    await h.say(VISITOR, VISITOR_TG, "/municipios")
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t("town.list_title", "es")


# --------------------------------------------------------------------------- reservas


async def test_booking_interest_flow_reaches_provider_with_date_and_people(
    world: World,  # noqa: F811
) -> None:
    w, h = world, world.h
    hotel = await _direct_approved_offer(w, "Hotel Aurora")
    wanted = date.today() + timedelta(days=30)

    await h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=hotel).pack())
    assert RequestCb(action="reserve", id=hotel).pack() in h.keyboards(VISITOR, VISITOR_TG)

    await h.press(VISITOR, VISITOR_TG, RequestCb(action="reserve", id=hotel).pack(), "turista")
    await h.say(VISITOR, VISITOR_TG, "2020-01-01", "turista")  # fecha pasada
    assert t("req.err.date_range", "es") in h.texts(VISITOR, VISITOR_TG)[-1]
    await h.say(VISITOR, VISITOR_TG, wanted.strftime("%d/%m/%Y"), "turista")
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t("req.ask_party", "es")
    await h.say(VISITOR, VISITOR_TG, "0", "turista")  # fuera de rango
    assert t("req.err.party", "es") in h.texts(VISITOR, VISITOR_TG)[-1]
    await h.say(VISITOR, VISITOR_TG, "4", "turista")
    await h.say(VISITOR, VISITOR_TG, "Habitación doble, ¿hay parqueadero?", "turista")
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="share", id=1).pack(), "turista")
    confirm = h.texts(VISITOR, VISITOR_TG)[-1]
    assert "Interés en reservar «Hotel Aurora»" in confirm
    assert wanted.strftime("%d/%m/%Y") in confirm and "Personas: 4" in confirm
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="send").pack(), "turista")

    async with w.factory() as session:
        req = (await session.execute(select(TouristRequest))).scalar_one()
    assert (req.request_type, req.reservation_date, req.party_size) == ("reserva", wanted, 4)

    # El prestador lo recibe marcado como reserva, y así lo ve en el detalle
    notice = h.texts(PROVIDER, PROV1_TG)[-1]
    assert "🗓 Interés en reservar" in notice and "Personas: 4" in notice
    await h.press(PROVIDER, PROV1_TG, RequestCb(action="detail", id=req.id).pack())
    assert "🗓 Interés en reservar" in h.texts(PROVIDER, PROV1_TG)[-1]


async def test_booking_interest_without_date_or_people(world: World) -> None:  # noqa: F811
    w, h = world, world.h
    hotel = await _direct_approved_offer(w, "Hotel Aurora")
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="reserve", id=hotel).pack())
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="skip").pack())
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="skip").pack())
    await h.say(VISITOR, VISITOR_TG, "¿Tienen disponibilidad en diciembre?")
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="send").pack())
    async with w.factory() as session:
        req = (await session.execute(select(TouristRequest))).scalar_one()
    assert (req.request_type, req.reservation_date, req.party_size) == ("reserva", None, None)


async def test_information_request_stays_unchanged(world: World) -> None:  # noqa: F811
    w, h = world, world.h
    hotel = await _direct_approved_offer(w, "Hotel Aurora")
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="new", id=hotel).pack())
    await h.say(VISITOR, VISITOR_TG, "¿Cuál es el horario?")
    await h.press(VISITOR, VISITOR_TG, RequestCb(action="send").pack())
    async with w.factory() as session:
        req = (await session.execute(select(TouristRequest))).scalar_one()
    assert req.request_type == "informacion" and req.party_size is None


@pytest.mark.parametrize(
    ("kind", "when", "people"),
    [
        (RequestType.INFORMACION, None, 2),
        (RequestType.RESERVA, date(2020, 1, 1), None),
        (RequestType.RESERVA, None, 101),
    ],
)
def test_reservation_validation(kind: RequestType, when: date | None, people: int | None) -> None:
    with pytest.raises(DomainValidationError):
        validate_reservation(kind, when, people, today=date(2026, 12, 2))


# --------------------------------------------------------------------------- ubicación


async def test_detail_sends_native_location_pin_when_coordinates_exist(
    world: World,  # noqa: F811
) -> None:
    w, h = world, world.h
    async with w.factory() as session:
        service = OfferService(session)
        created = await service.create_offer(
            provider_user_id=w.prov1_user_id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ATRACTIVO,
            municipality_id=w.mun_id,
            category_id=None,
            content=OfferContentInput(
                name="Catedral Basílica",
                description="Templo emblemático de Manizales",
                contact="300",
                latitude=5.0687,
                longitude=-75.5174,
                schedule="L-D 7:00-19:00",
            ),
        )
        await service.change_offer_status(
            offer_id=created.offer.id,
            target_status=OfferStatus.APROBADA,
            actor_id=w.admin_id,
            actor_role=UserRole.ADMIN,
        )
        await session.commit()
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=created.offer.id).pack())
    venues = [m for _, m in h.fake.by_bot if isinstance(m, SendVenue)]
    assert len(venues) == 1
    assert (venues[0].latitude, venues[0].longitude) == (5.0687, -75.5174)
    assert venues[0].title == "Catedral Basílica"
    assert any("L-D 7:00-19:00" in tx for tx in h.texts(VISITOR, VISITOR_TG))


# --------------------------------------------------------------------------- horarios y categorías


async def test_attraction_form_asks_optional_schedule(world: World) -> None:  # noqa: F811
    """En atractivos el horario se pide pero se puede omitir."""
    w, h = world, world.h
    await h.say(PROVIDER, PROV1_TG, "/crear_oferta")
    await h.press(PROVIDER, PROV1_TG, FormCb(action="type", value="atractivo").pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="mun", value=str(w.mun_id)).pack())
    await h.press(PROVIDER, PROV1_TG, FormCb(action="cat", value="0").pack())
    for answer in ("Mirador de Chipre", "Vista al Nevado", "300 123 4567", "5.07, -75.52"):
        await h.say(PROVIDER, PROV1_TG, answer)
    assert h.texts(PROVIDER, PROV1_TG)[-1].startswith(t("offer.ask.schedule", "es").split(" (")[0])
    assert FormCb(action="skip").pack() in h.keyboards(PROVIDER, PROV1_TG)[-4:]


def test_seed_categories_cover_the_statement() -> None:
    names = {(str(kind), name) for kind, name, _ in INITIAL_CATEGORIES}
    assert ("atractivo", "Cultural") in names
    assert ("atractivo", "Histórico y patrimonial") in names
    assert ("alojamiento", "Alojamiento rural") in names
    assert ("alojamiento", "Finca cafetera") in names
