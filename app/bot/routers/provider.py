"""Router de prestador por canal: gestión de ofertas y solicitudes (Fases 5, 6 y 8)."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.bot.routers.helpers_ui import callback_message
from app.bot.routers.provider_offers import create_provider_offers_router
from app.bot.routers.provider_requests import create_provider_requests_router
from app.core.enums import BotChannel
from app.core.i18n import t
from app.users.auth import Actor, AuthorizationService

_PROVIDER_COMMANDS = ("crear_oferta", "editar_oferta", "solicitudes")
_PROVIDER_CALLBACKS = {"menu:create_offer", "menu:edit_offer", "menu:requests"}


def create_provider_router(channel: BotChannel = BotChannel.PROVIDER) -> Router:
    """Crea el router del rol Prestador.

    En el canal `provider` incluye los flujos reales. En otros canales solo responde con las
    guardias de permisos (MSG-04 para quien no es prestador aprobado) y la indicación de bot.
    """
    router = Router(name="provider")
    if channel == BotChannel.PROVIDER:
        router.include_router(create_provider_offers_router())
        router.include_router(create_provider_requests_router())
        return router

    @router.message(Command(*_PROVIDER_COMMANDS))
    async def handle_wrong_bot(message: Message, actor: Actor) -> None:
        AuthorizationService.require_active_provider(actor)
        await message.answer(t("provider.use_provider_bot", actor.language))

    @router.callback_query(F.data.in_(_PROVIDER_CALLBACKS))
    async def handle_wrong_bot_callback(callback: CallbackQuery, actor: Actor) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None:
            await target.answer(t("provider.use_provider_bot", actor.language))
        await callback.answer()

    return router
