"""Manejador global de errores de aiogram (permisos, dominio e inesperados)."""

from uuid import uuid4

from aiogram import Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, ErrorEvent, Message

from app.core.exceptions import DomainError, OwnershipError, PermissionDeniedError
from app.core.i18n import t
from app.core.logging import get_logger
from app.users.auth import Actor

logger = get_logger(__name__)


def _resolve_error_text(exc: Exception, language: str | None) -> str:
    if isinstance(exc, PermissionDeniedError):
        code = exc.code or "MSG-04"
        return t(code, language)
    if isinstance(exc, OwnershipError):
        return t("MSG-04", language)
    if isinstance(exc, DomainError):
        if exc.code == "ALREADY_HAS_ROLE":
            return t("register.already_has_role", language)
        return t("error.domain_generic", language, detail=exc.message)
    return t("error.internal", language)


def create_error_router() -> Router:
    """Crea el router de errores globales para el Dispatcher."""
    router = Router(name="errors")

    @router.errors()
    async def handle_error(event: ErrorEvent, actor: Actor | None = None) -> bool:
        exc = event.exception
        language = actor.language if actor is not None else "es"
        correlation_id = uuid4().hex[:12]

        if not isinstance(exc, DomainError):
            logger.error(
                "Error inesperado procesando update",
                extra={
                    "event": "unhandled_bot_error",
                    "correlation_id": correlation_id,
                    "telegram_id": actor.telegram_id if actor is not None else None,
                    "error_type": type(exc).__name__,
                },
            )
        else:
            logger.info(
                "Error de dominio manejado",
                extra={
                    "event": "domain_bot_error",
                    "correlation_id": correlation_id,
                    "telegram_id": actor.telegram_id if actor is not None else None,
                    "error_code": exc.code,
                },
            )

        resolved_exc = exc if isinstance(exc, Exception) else Exception(str(exc))
        text = _resolve_error_text(resolved_exc, language)
        update = event.update
        # Avisar al usuario es "mejor esfuerzo": si Telegram rechaza el aviso (chat bloqueado,
        # botón caducado...), el manejador no debe fallar. Si fallara, el webhook devolvería
        # 500 y Telegram reenviaría la misma actualización en bucle.
        try:
            if update.message is not None and isinstance(update.message, Message):
                await update.message.answer(text)
            elif update.callback_query is not None and isinstance(
                update.callback_query, CallbackQuery
            ):
                if update.callback_query.message is not None:
                    await update.callback_query.message.answer(text)
                await update.callback_query.answer()
        except TelegramAPIError as notify_exc:
            logger.warning(
                "No se pudo avisar del error al usuario",
                extra={
                    "event": "error_notice_failed",
                    "correlation_id": correlation_id,
                    "error_type": type(notify_exc).__name__,
                },
            )

        return True

    return router
