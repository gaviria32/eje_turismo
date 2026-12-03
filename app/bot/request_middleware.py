"""Middleware de peticiones a la API de Telegram compartido por los 3 bots."""

from typing import cast

from aiogram import Bot
from aiogram.client.session.middlewares.base import (
    BaseRequestMiddleware,
    NextRequestMiddlewareType,
)
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerCallbackQuery, Response, TelegramMethod
from aiogram.methods.base import TelegramType

from app.core.logging import get_logger

logger = get_logger(__name__)

_STALE_CALLBACK_MARKERS = ("query is too old", "query id is invalid")


class IgnoreStaleCallbackAnswer(BaseRequestMiddleware):
    """Ignora el rechazo de `answerCallbackQuery` cuando el botón ya caducó.

    Telegram solo acepta responder a un botón durante unos segundos. Si la actualización llega
    tarde (reintentos, app reiniciada, cola de pendientes), responder falla con
    "query is too old". Ese fallo solo quita el reloj del botón: el resto del manejador
    (guardar, enviar mensajes) debe continuar en lugar de abortar la actualización.
    """

    async def __call__(
        self,
        make_request: NextRequestMiddlewareType[TelegramType],
        bot: Bot,
        method: TelegramMethod[TelegramType],
    ) -> Response[TelegramType]:
        try:
            return await make_request(bot, method)
        except TelegramBadRequest as exc:
            if isinstance(method, AnswerCallbackQuery) and any(
                marker in exc.message.lower() for marker in _STALE_CALLBACK_MARKERS
            ):
                logger.info(
                    "Respuesta a botón caducado ignorada",
                    extra={"event": "stale_callback_answer_ignored"},
                )
                # La sesión usa este valor como resultado de la llamada (`True` para este método).
                return cast(Response[TelegramType], True)
            raise


def install_request_middlewares(bot: Bot) -> None:
    """Registra los middlewares de petición una sola vez por sesión HTTP."""
    middlewares = bot.session.middleware
    if not any(isinstance(m, IgnoreStaleCallbackAnswer) for m in middlewares):
        middlewares(IgnoreStaleCallbackAnswer())
