"""Middleware de identidad por `(channel, telegram_id)` y políticas por canal."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.types import CallbackQuery, Message, TelegramObject, Update
from aiogram.types import User as TgUser
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.keyboards import language_keyboard
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.i18n import t
from app.core.logging import get_logger
from app.users.auth import Actor
from app.users.service import UserService

logger = get_logger(__name__)

_LANGUAGE_CALLBACK_PREFIX = "lang:"


@dataclass
class BotContextRegistry:
    """Registro compartido de bots por canal y username cacheado del bot prestador."""

    bots: Mapping[BotChannel, Bot]
    provider_bot_username: str | None = None


def _extract_public_name(tg_user: TgUser) -> str:
    parts = [p.strip() for p in (tg_user.first_name, tg_user.last_name) if p and p.strip()]
    return " ".join(parts) if parts else str(tg_user.id)


def _unwrap_event(event: TelegramObject) -> TelegramObject:
    if isinstance(event, Update):
        if event.message is not None:
            return event.message
        if event.callback_query is not None:
            return event.callback_query
    return event


def _is_private_human_event(event: TelegramObject) -> tuple[bool, TgUser | None, str]:
    inner = _unwrap_event(event)
    if isinstance(inner, Message):
        if inner.chat.type != "private":
            return False, None, "non_private_message"
        if inner.from_user is None or inner.from_user.is_bot:
            return False, None, "bot_or_missing_user"
        return True, inner.from_user, "message"

    if isinstance(inner, CallbackQuery):
        if inner.message is None or inner.message.chat.type != "private":
            return False, None, "non_private_callback"
        if inner.from_user.is_bot:
            return False, None, "bot_callback"
        return True, inner.from_user, "callback_query"

    return False, None, "unsupported_event"


class IdentityMiddleware(BaseMiddleware):
    """Autentica por `(channel, effective_user.id)`, aplica política de canal e inyecta `Actor`."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        channel: BotChannel = BotChannel.VISITOR,
        registry: BotContextRegistry | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._channel = channel
        self._registry = registry

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        inner = _unwrap_event(event)
        is_allowed, tg_user, event_kind = _is_private_human_event(inner)
        if not is_allowed or tg_user is None:
            return None

        public_name = _extract_public_name(tg_user)
        async with self._session_factory() as session:
            try:
                user_service = UserService(session)
                user = await user_service.upsert_telegram_user(
                    telegram_id=tg_user.id,
                    public_name=public_name,
                    username=tg_user.username,
                    channel=self._channel,
                )
                actor = Actor(
                    user_id=user.id,
                    telegram_id=user.telegram_id,
                    role=UserRole(user.role),
                    provider_status=(
                        ProviderStatus(user.provider_profile.status)
                        if user.provider_profile is not None
                        else None
                    ),
                    language=user.language,
                    channel=self._channel,
                )
                data["actor"] = actor
                data["db_session"] = session
                if self._registry is not None:
                    data["bots"] = self._registry.bots
                    data["provider_bot_username"] = self._registry.provider_bot_username
                elif "bot" in data and isinstance(data["bot"], Bot):
                    bot_obj: Bot = data["bot"]
                    data["bots"] = {c: bot_obj for c in BotChannel}
                    data["provider_bot_username"] = None

                logger.info(
                    "Update autenticado",
                    extra={
                        "event": "identity_resolved",
                        "telegram_id": actor.telegram_id,
                        "update_kind": event_kind,
                    },
                )

                # Decisión 3: en el canal admin, cualquier fila cuyo rol no sea admin recibe MSG-04
                if self._channel == BotChannel.ADMIN and actor.role != UserRole.ADMIN:
                    msg_text = (
                        t("MSG-04", actor.language)
                        if actor.language is not None
                        else t("MSG-04.bilingual", "es")
                    )
                    await _send_plain_reply(inner, msg_text)
                    await session.commit()
                    return None

                is_lang_callback = (
                    isinstance(inner, CallbackQuery)
                    and inner.data is not None
                    and inner.data.startswith(_LANGUAGE_CALLBACK_PREFIX)
                )
                if actor.language is None and not is_lang_callback:
                    await _send_language_prompt(inner)
                    await session.commit()
                    return None

                result = await handler(event, data)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise


async def _send_plain_reply(event: TelegramObject, text: str) -> None:
    if isinstance(event, Message):
        await event.answer(text=text)
    elif isinstance(event, CallbackQuery):
        if event.message is not None:
            await event.message.answer(text=text)
        await event.answer()


async def _send_language_prompt(event: TelegramObject) -> None:
    if isinstance(event, Message):
        await event.answer(
            text=t("lang.prompt", "es"),
            reply_markup=language_keyboard(),
        )
    elif isinstance(event, CallbackQuery):
        if event.message is not None:
            await event.message.answer(
                text=t("lang.prompt", "es"),
                reply_markup=language_keyboard(),
            )
        await event.answer()
