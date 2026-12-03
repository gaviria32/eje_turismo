"""Router de visitante por canal: búsqueda, solicitudes y registro (Fases 5, 7 y 8)."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.bot.routers.helpers_ui import callback_message
from app.bot.routers.provider_register import create_register_router
from app.bot.routers.visitor_requests import create_visitor_requests_router
from app.bot.routers.visitor_search import create_visitor_search_router
from app.core.enums import BotChannel
from app.core.i18n import t
from app.users.auth import Actor, AuthorizationService

_SEARCH_CALLBACKS = {"menu:search", "menu:events", "menu:municipalities"}


def _register_redirect(actor: Actor, provider_bot_username: str | None) -> str:
    if provider_bot_username:
        return t("visitor.register_redirect", actor.language, username=provider_bot_username)
    return t("visitor.register_redirect_no_user", actor.language)


def create_visitor_router(channel: BotChannel = BotChannel.VISITOR) -> Router:
    """Crea el router del rol Visitante según el canal del bot."""
    router = Router(name="visitor")

    if channel == BotChannel.PROVIDER:
        router.include_router(create_register_router())
    elif channel == BotChannel.VISITOR:
        router.include_router(create_visitor_search_router())
        router.include_router(create_visitor_requests_router())

        @router.message(Command("registrar"))
        async def handle_register_redirect(
            message: Message,
            actor: Actor,
            provider_bot_username: str | None = None,
        ) -> None:
            await message.answer(_register_redirect(actor, provider_bot_username))

        @router.callback_query(F.data == "menu:register")
        async def handle_register_redirect_callback(
            callback: CallbackQuery,
            actor: Actor,
            provider_bot_username: str | None = None,
        ) -> None:
            target = callback_message(callback)
            if target is not None:
                await target.answer(_register_redirect(actor, provider_bot_username))
            await callback.answer()

    else:

        @router.message(Command("registrar"))
        async def handle_register_admin(message: Message, actor: Actor) -> None:
            AuthorizationService.require_visitor_for_registration(actor)
            await message.answer(t("reg.wrong_channel_admin", actor.language))

    if channel != BotChannel.VISITOR:

        @router.message(Command("buscar", "eventos", "municipios"))
        async def handle_search_wrong_bot(message: Message, actor: Actor) -> None:
            await message.answer(t("visitor.use_visitor_bot", actor.language))

        @router.callback_query(F.data.in_(_SEARCH_CALLBACKS))
        async def handle_search_wrong_bot_callback(callback: CallbackQuery, actor: Actor) -> None:
            target = callback_message(callback)
            if target is not None:
                await target.answer(t("visitor.use_visitor_bot", actor.language))
            await callback.answer()

    return router
