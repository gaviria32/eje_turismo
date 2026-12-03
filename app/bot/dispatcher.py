"""Fábricas de Bot y Dispatcher de aiogram 3.x por canal (admin | provider | visitor)."""

from typing import TYPE_CHECKING

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.fsm.storage.base import BaseStorage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.errors import create_error_router
from app.bot.fsm_storage import PostgresFSMStorage
from app.bot.middlewares import BotContextRegistry, IdentityMiddleware
from app.bot.request_middleware import install_request_middlewares
from app.bot.routers import (
    create_admin_router,
    create_common_router,
    create_provider_router,
    create_visitor_router,
)
from app.core.enums import BotChannel

if TYPE_CHECKING:
    from app.ai.agent import ConversationAgent


def create_bot(token: str, session: BaseSession | None = None) -> Bot:
    """Instancia el cliente Bot de aiogram con el token configurado y sus middlewares."""
    bot = Bot(token=token, session=session) if session is not None else Bot(token=token)
    install_request_middlewares(bot)
    return bot


def create_dispatcher(
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    storage: BaseStorage | None = None,
    channel: BotChannel = BotChannel.VISITOR,
    registry: BotContextRegistry | None = None,
    ai_agent: "ConversationAgent | None" = None,
) -> Dispatcher:
    """Crea el Dispatcher de un canal con FSM en PostgreSQL, identidad y routers.

    Los routers con guardias de permisos se registran en los tres canales (AC-014); los
    flujos de negocio de cada canal solo se activan en el bot que les corresponde.
    """
    resolved_storage = storage
    if resolved_storage is None and session_factory is not None:
        resolved_storage = PostgresFSMStorage(session_factory=session_factory)

    dispatcher = Dispatcher(storage=resolved_storage)

    if session_factory is not None:
        identity_mw = IdentityMiddleware(
            session_factory=session_factory,
            channel=channel,
            registry=registry,
        )
        dispatcher.update.outer_middleware(identity_mw)

    dispatcher.include_router(create_error_router())
    dispatcher.include_router(create_common_router())
    dispatcher.include_router(create_admin_router())
    dispatcher.include_router(create_provider_router(channel))
    dispatcher.include_router(create_visitor_router(channel))
    # El asistente va al final: solo recibe el texto que ningún otro manejador reconoce.
    from app.ai.router import create_ai_router

    dispatcher.include_router(create_ai_router())
    if ai_agent is not None:
        dispatcher["ai_agent"] = ai_agent
    return dispatcher
