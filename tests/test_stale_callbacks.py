"""Botones pulsados que llegan tarde a Telegram no deben provocar bucles de reintentos.

Telegram rechaza `answerCallbackQuery` pasados unos segundos ("query is too old"). Antes, ese
error escapaba del manejador de errores, el webhook devolvía 500 y Telegram reenviaba la misma
actualización indefinidamente (repitiendo mensajes y bloqueando los botones siguientes).
"""

import os
from typing import Any

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerCallbackQuery, SendMessage, TelegramMethod
from aiogram.methods.base import TelegramType
from app.core.config import Settings
from app.core.enums import BotChannel, UserRole
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.users.models import User
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.conftest import FakeTelegramSession, build_bots, build_test_settings

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/eje_turismo_test",
)
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
TG_ID = 4242001
STALE = "Bad Request: query is too old and response timeout expired or query ID is invalid"


class StaleCallbackSession(FakeTelegramSession):
    """Simula a Telegram rechazando la respuesta a botones (y opcionalmente todo envío)."""

    def __init__(self, fail_send_message: bool = False) -> None:
        super().__init__()
        self.fail_send_message = fail_send_message

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> TelegramType:
        if isinstance(method, AnswerCallbackQuery):
            self.sent_methods.append(method)
            raise TelegramBadRequest(method=method, message=STALE)
        if self.fail_send_message and isinstance(method, SendMessage):
            self.sent_methods.append(method)
            raise TelegramBadRequest(method=method, message="Bad Request: chat not found")
        return await super().make_request(bot, method, timeout=timeout)


def _callback_update(update_id: int, data: str) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb{update_id}",
            "from": {"id": TG_ID, "is_bot": False, "first_name": "Yo"},
            "chat_instance": "ci",
            "data": data,
            "message": {
                "message_id": update_id,
                "date": 1700000000,
                "chat": {"id": TG_ID, "type": "private"},
                "from": {"id": 1, "is_bot": True, "first_name": "Bot"},
                "text": "menu",
            },
        },
    }


@pytest.fixture
async def engine() -> Any:
    eng = create_db_engine(TEST_DB_URL)
    async with eng.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE fsm_states, requests, offer_photos, offer_versions, offers, "
                "provider_profiles, users RESTART IDENTITY CASCADE"
            )
        )
    factory = create_session_factory(eng)
    async with factory() as session:
        for channel in BotChannel:
            session.add(
                User(
                    channel=str(channel),
                    telegram_id=TG_ID,
                    role=UserRole.ADMIN if channel == BotChannel.ADMIN else UserRole.VISITANTE,
                    language="es",
                    public_name="Yo",
                )
            )
        await session.commit()
    yield eng
    await eng.dispose()


def _settings() -> Settings:
    return build_test_settings().model_copy(update={"DATABASE_URL": TEST_DB_URL})


async def _post_all_channels(
    fake: FakeTelegramSession, data: str
) -> dict[BotChannel, int]:
    settings = _settings()
    app = create_app(settings=settings, bots=build_bots(fake))
    codes: dict[BotChannel, int] = {}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for index, channel in enumerate(BotChannel, start=1):
            response = await client.post(
                f"/webhook/telegram/{channel.value}",
                json=_callback_update(5000 + index, data),
                headers={SECRET_HEADER: settings.webhook_secret_for(channel)},
            )
            codes[channel] = response.status_code
    return codes


async def test_stale_callback_answer_does_not_fail_webhook_in_any_bot(
    engine: AsyncEngine,
) -> None:
    fake = StaleCallbackSession()
    codes = await _post_all_channels(fake, "lang:en")

    # 200 en los 3 bots: Telegram no reintenta la actualización
    assert codes == {channel: 200 for channel in BotChannel}
    # El cambio de idioma se guardó (no se revirtió por el error de Telegram)
    async with create_session_factory(engine)() as session:
        languages = (
            await session.execute(select(User.language).where(User.telegram_id == TG_ID))
        ).scalars().all()
    assert languages == ["en", "en", "en"]
    # Cada bot respondió una sola vez (confirmación + menú), sin mensajes de error
    texts = [m.text for m in fake.sent_methods if isinstance(m, SendMessage)]
    assert len(texts) == 6
    assert not any("error" in (tx or "").lower() for tx in texts)


async def test_webhook_returns_200_even_if_telegram_rejects_every_reply(
    engine: AsyncEngine,
) -> None:
    """Si ni siquiera el aviso de error se puede enviar, se registra y se responde 200."""
    fake = StaleCallbackSession(fail_send_message=True)
    codes = await _post_all_channels(fake, "menu:help")
    assert codes == {channel: 200 for channel in BotChannel}
