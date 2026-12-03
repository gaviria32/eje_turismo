"""Arnés de pruebas de integración: 3 bots/dispatchers sobre una sesión falsa de Telegram."""

from dataclasses import dataclass, field
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.methods import SendMediaGroup, SendMessage, SendPhoto, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import InlineKeyboardMarkup, Update
from app.bot.dispatcher import create_dispatcher
from app.bot.middlewares import BotContextRegistry
from app.core.enums import BotChannel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import FakeTelegramSession, build_bots


class RecordingSession(FakeTelegramSession):
    """Sesión falsa que además recuerda qué bot (id) envió cada método."""

    def __init__(self) -> None:
        super().__init__()
        self.by_bot: list[tuple[int, TelegramMethod[Any]]] = []

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> TelegramType:
        self.by_bot.append((bot.id, method))
        return await super().make_request(bot, method, timeout=timeout)


@dataclass
class Harness:
    """Tres bots (admin, provider, visitor) con su Dispatcher y utilidades para alimentarlos."""

    session_factory: async_sessionmaker[AsyncSession]
    fake: RecordingSession = field(default_factory=RecordingSession)
    ai_agent: Any = None
    bots: dict[BotChannel, Bot] = field(init=False)
    dispatchers: dict[BotChannel, Dispatcher] = field(init=False)
    _update_id: int = 1000

    def __post_init__(self) -> None:
        self.bots = build_bots(self.fake)
        registry = BotContextRegistry(self.bots, provider_bot_username="eje_prestadores_bot")
        self.dispatchers = {
            channel: create_dispatcher(
                session_factory=self.session_factory,
                channel=channel,
                registry=registry,
                ai_agent=self.ai_agent,
            )
            for channel in BotChannel
        }

    def _next_id(self) -> int:
        self._update_id += 1
        return self._update_id

    async def _feed(self, channel: BotChannel, raw: dict[str, Any]) -> None:
        bot = self.bots[channel]
        update = Update.model_validate(raw, context={"bot": bot})
        await self.dispatchers[channel].feed_update(bot=bot, update=update)

    @staticmethod
    def _from(user_id: int, username: str | None) -> dict[str, Any]:
        sender: dict[str, Any] = {"id": user_id, "is_bot": False, "first_name": f"U{user_id}"}
        if username:
            sender["username"] = username
        return sender

    def _message(self, user_id: int, username: str | None, **content: Any) -> dict[str, Any]:
        uid = self._next_id()
        message: dict[str, Any] = {
            "message_id": uid,
            "date": 1700000000,
            "chat": {"id": user_id, "type": "private"},
            "from": self._from(user_id, username),
            **content,
        }
        text_value = content.get("text")
        if isinstance(text_value, str) and text_value.startswith("/"):
            message["entities"] = [
                {"offset": 0, "length": len(text_value.split()[0]), "type": "bot_command"}
            ]
        return {"update_id": uid, "message": message}

    async def say(
        self, channel: BotChannel, user_id: int, text: str, username: str | None = None
    ) -> None:
        """Envía un mensaje de texto (o comando) al bot del canal."""
        await self._feed(channel, self._message(user_id, username, text=text))

    async def press(
        self, channel: BotChannel, user_id: int, data: str, username: str | None = None
    ) -> None:
        """Pulsa un botón inline (callback_data) en el bot del canal."""
        uid = self._next_id()
        await self._feed(
            channel,
            {
                "update_id": uid,
                "callback_query": {
                    "id": f"cb{uid}",
                    "from": self._from(user_id, username),
                    "chat_instance": "ci",
                    "data": data,
                    "message": {
                        "message_id": uid,
                        "date": 1700000000,
                        "chat": {"id": user_id, "type": "private"},
                        "from": {"id": 1, "is_bot": True, "first_name": "Bot"},
                        "text": "menu",
                    },
                },
            },
        )

    async def photo(
        self, channel: BotChannel, user_id: int, file_id: str, size: int | None
    ) -> None:
        """Envía una foto con el tamaño indicado (file_size)."""
        sizes: dict[str, Any] = {
            "file_id": file_id,
            "file_unique_id": f"u_{file_id}",
            "width": 800,
            "height": 600,
        }
        if size is not None:
            sizes["file_size"] = size
        await self._feed(channel, self._message(user_id, None, photo=[sizes]))

    async def document(self, channel: BotChannel, user_id: int, size: int) -> None:
        """Envía una imagen como archivo (documento)."""
        doc = {"file_id": "doc1", "file_unique_id": "ud1", "file_size": size}
        await self._feed(channel, self._message(user_id, None, document=doc))

    async def location(
        self, channel: BotChannel, user_id: int, latitude: float, longitude: float
    ) -> None:
        """Comparte una ubicación de Telegram."""
        loc = {"latitude": latitude, "longitude": longitude}
        await self._feed(channel, self._message(user_id, None, location=loc))

    # ------------------------------------------------------------------ observación
    def texts(self, channel: BotChannel, chat_id: int) -> list[str]:
        """Textos enviados por el bot del canal a `chat_id`."""
        bot_id = self.bots[channel].id
        return [
            m.text
            for b, m in self.fake.by_bot
            if b == bot_id
            and isinstance(m, SendMessage)
            and m.chat_id is not None
            and int(m.chat_id) == chat_id
        ]

    def last(self, channel: BotChannel, chat_id: int) -> str:
        """Último texto enviado por el bot del canal a `chat_id`."""
        sent = self.texts(channel, chat_id)
        assert sent, f"El bot {channel} no envió mensajes a {chat_id}"
        return sent[-1]

    def photos_sent(self, channel: BotChannel, chat_id: int) -> int:
        """Cantidad de fotos (sueltas o en álbum) enviadas por el bot a `chat_id`."""
        bot_id = self.bots[channel].id
        total = 0
        for b, m in self.fake.by_bot:
            if b != bot_id:
                continue
            if isinstance(m, SendPhoto) and m.chat_id == chat_id:
                total += 1
            elif isinstance(m, SendMediaGroup) and m.chat_id == chat_id:
                total += len(m.media)
        return total

    def keyboards(self, channel: BotChannel, chat_id: int) -> list[str]:
        """Todos los callback_data de los teclados enviados al chat (del más antiguo al nuevo)."""
        bot_id = self.bots[channel].id
        data: list[str] = []
        for b, m in self.fake.by_bot:
            if (
                b == bot_id
                and isinstance(m, SendMessage)
                and m.chat_id == chat_id
                and isinstance(m.reply_markup, InlineKeyboardMarkup)
            ):
                for row in m.reply_markup.inline_keyboard:
                    data.extend(btn.callback_data for btn in row if btn.callback_data)
        return data

    def clear(self) -> None:
        """Olvida lo enviado hasta ahora."""
        self.fake.sent_methods.clear()
        self.fake.by_bot.clear()
