"""Fixtures compartidos para pruebas sin llamadas reales a la API de Telegram."""

from collections.abc import AsyncGenerator, Iterator
from datetime import UTC, datetime
from typing import Any, cast

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import GetFile, SendMediaGroup, SendMessage, SendPhoto, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import Chat, File, InputFile, Message, PhotoSize
from app.bot.dispatcher import create_bot
from app.core.config import Settings
from app.core.enums import BotChannel
from pydantic import SecretStr


class FakeTelegramSession(BaseSession):
    """Sesión falsa de aiogram que captura métodos enviados sin realizar red."""

    def __init__(self) -> None:
        super().__init__()
        self.sent_methods: list[TelegramMethod[Any]] = []
        self._uploads = 0

    def _photo_message(self, bot: Bot, chat_id: int, media: str | InputFile) -> Message:
        """Mensaje con foto; un archivo subido recibe un `file_id` nuevo propio del bot."""
        if isinstance(media, str):
            file_id = media
        else:
            self._uploads += 1
            file_id = f"up{bot.id}_{self._uploads}"
        return Message(
            message_id=1,
            date=datetime.now(UTC),
            chat=Chat(id=chat_id, type="private"),
            photo=[PhotoSize(file_id=file_id, file_unique_id=f"u_{file_id}", width=1, height=1)],
        )

    async def close(self) -> None:
        return None

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> TelegramType:
        self.sent_methods.append(method)
        if isinstance(method, SendMessage):
            chat_id = int(method.chat_id) if method.chat_id is not None else 0
            fake_message = Message(
                message_id=1,
                date=datetime.now(UTC),
                chat=Chat(id=chat_id, type="private"),
                text=method.text,
            )
            return cast(TelegramType, fake_message)
        if isinstance(method, GetFile):
            fake_file = File(
                file_id=method.file_id,
                file_unique_id=f"u_{method.file_id}",
                file_size=9,
                file_path=f"photos/{method.file_id}.jpg",
            )
            return cast(TelegramType, fake_file)
        if isinstance(method, SendPhoto):
            photo = method.photo
            assert isinstance(photo, str | InputFile)
            return cast(TelegramType, self._photo_message(bot, int(str(method.chat_id)), photo))
        if isinstance(method, SendMediaGroup):
            sent = []
            for item in method.media:
                assert isinstance(item.media, str | InputFile)
                sent.append(self._photo_message(bot, int(str(method.chat_id)), item.media))
            return cast(TelegramType, sent)
        return cast(TelegramType, True)

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,  # noqa: ASYNC109
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        yield b"fake-image"


def build_test_settings() -> Settings:
    """Construye una instancia válida de Settings multi-bot para pruebas."""
    return Settings(
        BOT_TOKEN_ADMIN=SecretStr("111111111:TEST_TOKEN_ADMIN_SECRET"),
        BOT_TOKEN_PROVIDER=SecretStr("222222222:TEST_TOKEN_PROVIDER_SECRET"),
        BOT_TOKEN_VISITOR=SecretStr("333333333:TEST_TOKEN_VISITOR_SECRET"),
        WEBHOOK_BASE_URL="https://example.ngrok-free.app",
        WEBHOOK_SECRET_ADMIN=SecretStr("secret_admin_value"),
        WEBHOOK_SECRET_PROVIDER=SecretStr("secret_provider_value"),
        WEBHOOK_SECRET_VISITOR=SecretStr("secret_visitor_value"),
        DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/eje_turismo_test",
        FIRST_ADMIN_TELEGRAM_ID=987654321,
        TIMEZONE="America/Bogota",
        LOG_LEVEL="INFO",
        SCHEDULER_ENABLED=False,
    )


def build_bots(session: BaseSession | None = None) -> dict[BotChannel, Bot]:
    """Crea los 3 bots de prueba (uno por canal) compartiendo una sesión falsa."""
    settings = build_test_settings()
    return {
        channel: create_bot(settings.bot_token_for(channel), session=session)
        for channel in BotChannel
    }


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_miniapp_url() -> Iterator[None]:
    """La URL de la Mini App es global (se fija al crear la app): se limpia entre pruebas."""
    from app.miniapp.links import configure_miniapp

    configure_miniapp(None)
    yield
    configure_miniapp(None)
