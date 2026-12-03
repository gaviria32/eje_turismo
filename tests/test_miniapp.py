"""Mini App (paneles): firma de Telegram, datos por rol, visitas y botón «Panel»."""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import pytest
from aiogram.types import InlineKeyboardMarkup
from app.bot.callbacks import SearchCb
from app.bot.keyboards import main_menu_keyboard
from app.core.config import Settings
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.main import create_app
from app.miniapp.auth import InvalidInitDataError, validate_init_data
from app.miniapp.links import configure_miniapp
from app.offers.requests.service import RequestService
from app.offers.views import OfferView, record_offer_view
from app.users.auth import Actor
from app.users.models import User
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from tests.conftest import FakeTelegramSession, build_bots, build_test_settings
from tests.test_phases_5_to_9 import (  # noqa: F401 - fixtures reutilizadas
    ADMIN_TG,
    PROV1_TG,
    PROV2_TG,
    TEST_DB_URL,
    VISITOR,
    VISITOR_TG,
    World,
    _direct_approved_offer,
    db_engine,
    session_factory,
    world,
)

SETTINGS = build_test_settings().model_copy(update={"DATABASE_URL": TEST_DB_URL})


def sign_init_data(token: str, user_id: int, *, auth_date: int | None = None) -> str:
    """Genera initData firmado igual que Telegram (HMAC-SHA256 con clave derivada del token)."""
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAH-test",
        "user": json.dumps({"id": user_id, "first_name": "Test", "language_code": "es"}),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def token(channel: BotChannel, settings: Settings = SETTINGS) -> str:
    return settings.bot_token_for(channel)


# --------------------------------------------------------------------------- firma
def test_valid_init_data_identifies_the_user() -> None:
    user = validate_init_data(
        sign_init_data(token(BotChannel.VISITOR), 555), token(BotChannel.VISITOR)
    )
    assert user.telegram_id == 555


@pytest.mark.parametrize("case", ["tampered", "other_bot", "expired", "empty"])
def test_invalid_init_data_is_rejected(case: str) -> None:
    visitor_token = token(BotChannel.VISITOR)
    data = sign_init_data(visitor_token, 555)
    if case == "tampered":
        data = data.replace("555", "556")
    elif case == "other_bot":
        data = sign_init_data(token(BotChannel.ADMIN), 555)
    elif case == "expired":
        data = sign_init_data(visitor_token, 555, auth_date=int(time.time()) - 2 * 86400)
    elif case == "empty":
        data = ""
    with pytest.raises(InvalidInitDataError):
        validate_init_data(data, visitor_token, now=datetime.now(UTC) + timedelta(seconds=1))


# --------------------------------------------------------------------------- API
async def _get(channel: BotChannel, init_data: str | None) -> Any:
    app = create_app(settings=SETTINGS, bots=build_bots(FakeTelegramSession()))
    headers = {"X-Telegram-Init-Data": init_data} if init_data is not None else {}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(f"/miniapp/api/{channel.value}/dashboard", headers=headers)


async def _seed_activity(w: World) -> tuple[int, int]:
    """Oferta del prestador 1 con 2 visitas (mismo visitante + otro) y 2 solicitudes."""
    hotel = await _direct_approved_offer(w, "Hotel Aurora")
    other = await _direct_approved_offer(w, "Hotel Ajeno", provider_user_id=w.prov2_user_id)
    async with w.factory() as session:
        visitor = (
            await session.execute(
                select(User).where(User.channel == "visitor", User.telegram_id == VISITOR_TG)
            )
        ).scalar_one()
        admin_as_visitor = (
            await session.execute(
                select(User).where(User.channel == "visitor", User.telegram_id == ADMIN_TG)
            )
        ).scalar_one()
        assert await record_offer_view(session, hotel, visitor.id)
        assert not await record_offer_view(session, hotel, visitor.id)  # repetición reciente
        assert await record_offer_view(session, hotel, admin_as_visitor.id)
        assert await record_offer_view(session, other, visitor.id)
        requests = RequestService(session)
        await requests.create_request(
            offer_id=hotel, visitor_user_id=visitor.id, message="¿Hay cupo?", share_username=True
        )
        await requests.create_request(
            offer_id=hotel,
            visitor_user_id=admin_as_visitor.id,
            message="¿Precio?",
            share_username=False,
        )
        await session.commit()
    return hotel, other


async def test_provider_dashboard_shows_only_own_offers_and_privacy_rules(
    world: World,  # noqa: F811
) -> None:
    hotel, _ = await _seed_activity(world)
    res = await _get(BotChannel.PROVIDER, sign_init_data(token(BotChannel.PROVIDER), PROV1_TG))
    assert res.status_code == 200
    data = res.json()
    assert data["kind"] == "provider"
    assert [o["name"] for o in data["offers"]] == ["Hotel Aurora"]  # no la del otro prestador
    offer = data["offers"][0]
    assert (offer["id"], offer["views_total"], offer["requests"]) == (hotel, 2, 2)
    assert data["kpis"]["unique_visitors_30d"] == 2
    assert data["kpis"]["requests_pending"] == 2
    assert sum(data["daily"]["views"]) == 2 and len(data["daily"]["labels"]) == 30
    by_message = {r["message"]: r for r in data["recent_requests"]}
    assert by_message["¿Hay cupo?"]["username"] == "turista"  # autorizó compartirlo
    assert by_message["¿Precio?"]["username"] is None  # no lo autorizó


async def test_admin_dashboard_has_global_totals(world: World) -> None:  # noqa: F811
    await _seed_activity(world)
    res = await _get(BotChannel.ADMIN, sign_init_data(token(BotChannel.ADMIN), ADMIN_TG))
    assert res.status_code == 200
    data = res.json()
    assert data["kind"] == "admin"
    assert data["kpis"]["views_30d"] == 3
    assert data["kpis"]["requests_total"] == 2
    assert data["top_offers"][0] == {"name": "Hotel Aurora", "views": 2, "requests": 2}
    assert data["providers_by_status"][ProviderStatus.APROBADO] == 2
    assert data["audit"]


async def test_visitor_dashboard_lists_own_requests_and_views(world: World) -> None:  # noqa: F811
    await _seed_activity(world)
    res = await _get(BotChannel.VISITOR, sign_init_data(token(BotChannel.VISITOR), VISITOR_TG))
    data = res.json()
    assert data["kind"] == "visitor"
    assert [r["message"] for r in data["requests"]] == ["¿Hay cupo?"]  # solo las suyas
    assert {v["offer"] for v in data["recently_viewed"]} == {"Hotel Aurora", "Hotel Ajeno"}
    assert data["catalog_by_type"] == {"alojamiento": 2}


async def test_access_rules_per_bot_and_role(world: World) -> None:  # noqa: F811
    # Sin firma o con firma de otro bot: 401
    assert (await _get(BotChannel.ADMIN, None)).status_code == 401
    other_bot = sign_init_data(token(BotChannel.VISITOR), ADMIN_TG)
    assert (await _get(BotChannel.ADMIN, other_bot)).status_code == 401
    # Firma válida del bot admin, pero la persona no es admin: 403
    stranger = sign_init_data(token(BotChannel.ADMIN), VISITOR_TG)
    assert (await _get(BotChannel.ADMIN, stranger)).status_code == 403
    # Visitante en el bot de prestadores sin registrarse: panel de "regístrate"
    async with world.factory() as session:
        session.add(
            User(
                channel="provider",
                telegram_id=7777,
                role=UserRole.VISITANTE,
                language="es",
                public_name="Nuevo",
            )
        )
        await session.commit()
    res = await _get(BotChannel.PROVIDER, sign_init_data(token(BotChannel.PROVIDER), 7777))
    assert res.json()["kind"] == "provider_unregistered"
    # Prestador suspendido: no ve métricas
    async with world.factory() as session:
        profile = (
            await session.execute(select(User).where(User.id == world.prov2_user_id))
        ).scalar_one()
        await session.refresh(profile, ["provider_profile"])
        assert profile.provider_profile is not None
        profile.provider_profile.status = ProviderStatus.SUSPENDIDO
        await session.commit()
    res = await _get(BotChannel.PROVIDER, sign_init_data(token(BotChannel.PROVIDER), PROV2_TG))
    assert res.json() == {
        "language": "es",
        "name": res.json()["name"],
        "kind": "provider_not_approved",
        "provider_status": "suspendido",
        "company": "Hotel Dos",
    }


async def test_page_and_assets_are_served() -> None:
    app = create_app(settings=SETTINGS, bots=build_bots(FakeTelegramSession()))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        page = await client.get("/miniapp/visitor")
        assert page.status_code == 200 and "telegram-web-app.js" in page.text
        assert (await client.get("/miniapp/static/app.js")).status_code == 200
        assert (await client.get("/miniapp/static/styles.css")).status_code == 200
        assert (await client.get("/miniapp/static/secret.py")).status_code == 404
        assert (await client.get("/miniapp/otro")).status_code == 404


# --------------------------------------------------------------------------- bot
async def test_opening_offer_detail_records_one_view(world: World) -> None:  # noqa: F811
    hotel = await _direct_approved_offer(world, "Hotel Aurora")
    for _ in range(2):
        await world.h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=hotel).pack())
    async with world.factory() as session:
        views = (
            await session.execute(
                select(func.count(OfferView.id)).where(OfferView.offer_id == hotel)
            )
        ).scalar_one()
    assert views == 1


def _web_app_urls(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.web_app.url for row in markup.inline_keyboard for b in row if b.web_app]


def test_panel_button_per_role() -> None:
    def actor(channel: BotChannel, role: UserRole, status: ProviderStatus | None = None) -> Actor:
        return Actor(1, 1, role, status, "es", channel)

    assert _web_app_urls(main_menu_keyboard(actor(BotChannel.VISITOR, UserRole.VISITANTE))) == []
    configure_miniapp("https://demo.example.com/")
    assert _web_app_urls(main_menu_keyboard(actor(BotChannel.VISITOR, UserRole.VISITANTE))) == [
        "https://demo.example.com/miniapp/visitor"
    ]
    assert _web_app_urls(main_menu_keyboard(actor(BotChannel.ADMIN, UserRole.ADMIN))) == [
        "https://demo.example.com/miniapp/admin"
    ]
    approved = actor(BotChannel.PROVIDER, UserRole.PRESTADOR, ProviderStatus.APROBADO)
    pending = actor(BotChannel.PROVIDER, UserRole.PRESTADOR, ProviderStatus.PENDIENTE)
    assert _web_app_urls(main_menu_keyboard(approved)) == [
        "https://demo.example.com/miniapp/provider"
    ]
    assert _web_app_urls(main_menu_keyboard(pending)) == []
