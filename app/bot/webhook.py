"""Handler HTTP multi-bot del webhook de Telegram (BotWebhookHandler)."""

import hmac
import time
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.types import Update
from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import ValidationError

from app.core.enums import BotChannel
from app.core.logging import get_logger

logger = get_logger(__name__)

webhook_router = APIRouter(tags=["webhook"])


def verify_webhook_secret(header_secret: str | None, expected_secret: str) -> bool:
    """Valida en tiempo constante el header `X-Telegram-Bot-Api-Secret-Token`."""
    if not header_secret:
        return False
    return hmac.compare_digest(header_secret.encode("utf-8"), expected_secret.encode("utf-8"))


class BotWebhookHandler:
    """Procesa updates entrantes de Telegram para un canal y los delega a su Dispatcher."""

    def __init__(self, bot: Bot, dispatcher: Dispatcher, webhook_secret: str) -> None:
        self._bot = bot
        self._dispatcher = dispatcher
        self._webhook_secret = webhook_secret

    def is_valid_secret(self, header_secret: str | None) -> bool:
        """Verifica si el token enviado en el header coincide con el del canal."""
        return verify_webhook_secret(header_secret, self._webhook_secret)

    async def process_raw_update(self, payload: dict[str, Any]) -> int:
        """Valida el payload JSON como `Update` y lo despacha al Dispatcher del canal."""
        update = Update.model_validate(payload, context={"bot": self._bot})
        await self._dispatcher.feed_update(bot=self._bot, update=update)
        return update.update_id


@webhook_router.post("/webhook/telegram/{channel}", status_code=status.HTTP_200_OK)
async def telegram_webhook(
    channel: str,
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, bool]:
    """Recibe updates de Telegram por canal, valida su secreto y responde 200."""
    try:
        resolved_channel = BotChannel(channel)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown bot channel",
        ) from exc

    handlers: dict[BotChannel, BotWebhookHandler] = request.app.state.webhook_handlers
    handler = handlers.get(resolved_channel)
    if handler is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown bot channel",
        )

    started_at = time.perf_counter()
    if not handler.is_valid_secret(x_telegram_bot_api_secret_token):
        logger.warning(
            "Webhook rechazado por secreto inválido",
            extra={
                "event": "webhook_rejected",
                "path": f"/webhook/telegram/{resolved_channel.value}",
                "status_code": status.HTTP_403_FORBIDDEN,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid webhook secret",
        )

    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Update payload must be a JSON object",
        )

    try:
        update_id = await handler.process_raw_update(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid Telegram update payload",
        ) from exc
    except Exception as exc:  # noqa: BLE001
        # Telegram reenvía toda actualización que no reciba 200, sin límite y reteniendo las
        # siguientes: un error persistente se convertiría en un bucle de mensajes repetidos.
        # Se registra y se confirma la recepción; el usuario ya recibió el aviso de error.
        logger.error(
            "Update descartado tras error no controlado",
            extra={
                "event": "webhook_update_failed",
                "path": f"/webhook/telegram/{resolved_channel.value}",
                "update_id": payload.get("update_id"),
                "error_type": type(exc).__name__,
            },
        )
        return {"ok": True}

    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
    logger.info(
        "Update procesado por webhook",
        extra={
            "event": "webhook_processed",
            "update_id": update_id,
            "path": f"/webhook/telegram/{resolved_channel.value}",
            "status_code": status.HTTP_200_OK,
            "duration_ms": duration_ms,
        },
    )
    return {"ok": True}
