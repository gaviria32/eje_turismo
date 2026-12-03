"""Pruebas del webhook multi-bot: secreto por canal, 404 de canal y flujo /start por bot."""

import os

import pytest
from aiogram.methods import SendMessage
from app.core.config import Settings
from app.core.enums import BotChannel
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.users.models import User
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from tests.conftest import FakeTelegramSession, build_bots, build_test_settings

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/eje_turismo_test",
)
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


def _build_start_update(update_id: int = 1001, chat_id: int = 5550001) -> dict[str, object]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": 10,
            "date": 1700000000,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id, "is_bot": False, "first_name": "Turista"},
            "text": "/start",
            "entities": [{"offset": 0, "length": 6, "type": "bot_command"}],
        },
    }


def _webhook_settings() -> Settings:
    return build_test_settings().model_copy(update={"DATABASE_URL": TEST_DB_URL})


async def test_webhook_rejects_missing_secret() -> None:
    """Sin header secreto responde 403 y no envía nada."""
    settings = _webhook_settings()
    fake = FakeTelegramSession()
    app = create_app(settings=settings, bots=build_bots(fake))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/webhook/telegram/visitor", json=_build_start_update())

    assert response.status_code == 403
    assert fake.sent_methods == []


@pytest.mark.parametrize("channel", list(BotChannel))
async def test_webhook_rejects_secret_of_another_channel(channel: BotChannel) -> None:
    """El secreto de un canal no sirve en otro canal (aislamiento entre bots)."""
    settings = _webhook_settings()
    fake = FakeTelegramSession()
    app = create_app(settings=settings, bots=build_bots(fake))
    other = next(c for c in BotChannel if c != channel)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/webhook/telegram/{channel.value}",
            json=_build_start_update(),
            headers={SECRET_HEADER: settings.webhook_secret_for(other)},
        )

    assert response.status_code == 403
    assert fake.sent_methods == []


async def test_webhook_unknown_channel_returns_404() -> None:
    """Un canal inexistente responde 404."""
    settings = _webhook_settings()
    app = create_app(settings=settings, bots=build_bots(FakeTelegramSession()))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/webhook/telegram/otro", json=_build_start_update())

    assert response.status_code == 404


async def test_legacy_single_webhook_route_no_longer_exists() -> None:
    """La ruta antigua sin canal ya no existe."""
    settings = _webhook_settings()
    app = create_app(settings=settings, bots=build_bots(FakeTelegramSession()))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/webhook/telegram", json=_build_start_update())

    assert response.status_code in (404, 405)


async def test_webhook_each_channel_creates_its_own_user_row_and_welcome() -> None:
    """La misma cuenta usando los 3 bots genera 3 filas independientes (RNF-001, ADR-005)."""
    settings = _webhook_settings()
    engine = create_db_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE fsm_states, requests, offer_photos, offer_versions, offers, "
                "provider_profiles, users RESTART IDENTITY CASCADE"
            )
        )
    factory = create_session_factory(engine)
    async with factory() as session:
        for channel in (BotChannel.PROVIDER, BotChannel.VISITOR):
            session.add(
                User(
                    channel=str(channel),
                    telegram_id=777888,
                    role="visitante",
                    language="es",
                    public_name="Turista",
                )
            )
        await session.commit()

    fake = FakeTelegramSession()
    app = create_app(settings=settings, bots=build_bots(fake))
    payload = _build_start_update(update_id=42, chat_id=777888)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for channel in (BotChannel.VISITOR, BotChannel.PROVIDER):
            response = await client.post(
                f"/webhook/telegram/{channel.value}",
                json=payload,
                headers={SECRET_HEADER: settings.webhook_secret_for(channel)},
            )
            assert response.status_code == 200
            assert response.json() == {"ok": True}
        # El bot admin responde MSG-04 a quien no es admin en ese canal (Decisión 3)
        denied = await client.post(
            "/webhook/telegram/admin",
            json=payload,
            headers={SECRET_HEADER: settings.webhook_secret_for(BotChannel.ADMIN)},
        )
        assert denied.status_code == 200

    texts = [m.text for m in fake.sent_methods if isinstance(m, SendMessage)]
    assert sum("Manizales y el Eje Cafetero" in tx for tx in texts) == 2
    assert "Acceso no autorizado / Unauthorized access" in texts

    async with factory() as session:
        rows = (
            (await session.execute(select(User).where(User.telegram_id == 777888)))
            .scalars()
            .all()
        )
        assert {r.channel for r in rows} == {"admin", "provider", "visitor"}
    await engine.dispose()
