"""CLI para registrar, consultar y eliminar webhooks de los 3 bots sin usar curl."""

import argparse
import asyncio
import json
from collections.abc import Mapping
from typing import Any

from aiogram import Bot

from app.bot.dispatcher import create_bot
from app.core.config import Settings, get_settings
from app.core.enums import BotChannel

ALLOWED_UPDATES: list[str] = ["message", "callback_query"]


def build_bots_from_settings(settings: Settings) -> dict[BotChannel, Bot]:
    """Instancia un `Bot` por cada canal configurado."""
    return {
        channel: create_bot(settings.bot_token_for(channel))
        for channel in BotChannel
    }


async def set_webhooks(
    settings: Settings,
    bots: Mapping[BotChannel, Bot],
    *,
    drop_pending: bool = False,
) -> list[dict[str, Any]]:
    """Registra los 3 webhooks en Telegram con su URL y secreto por canal."""
    if not settings.WEBHOOK_BASE_URL.startswith("https://"):
        raise ValueError("WEBHOOK_BASE_URL debe usar https://")

    results: list[dict[str, Any]] = []
    for channel in BotChannel:
        url = settings.webhook_url_for(channel)
        secret = settings.webhook_secret_for(channel)
        ok = await bots[channel].set_webhook(
            url=url,
            secret_token=secret,
            allowed_updates=ALLOWED_UPDATES,
            drop_pending_updates=drop_pending,
        )
        results.append({"channel": channel.value, "url": url, "ok": bool(ok)})
    return results


async def get_webhooks_info(bots: Mapping[BotChannel, Bot]) -> list[dict[str, Any]]:
    """Consulta el estado actual de los 3 webhooks en Telegram."""
    results: list[dict[str, Any]] = []
    for channel in BotChannel:
        info = await bots[channel].get_webhook_info()
        results.append(
            {
                "channel": channel.value,
                "url": info.url,
                "pending_update_count": info.pending_update_count,
                "last_error_date": info.last_error_date.isoformat()
                if info.last_error_date
                else None,
                "last_error_message": info.last_error_message,
            }
        )
    return results


async def delete_webhooks(
    bots: Mapping[BotChannel, Bot],
    *,
    drop_pending: bool = False,
) -> list[dict[str, Any]]:
    """Elimina los 3 webhooks en Telegram."""
    results: list[dict[str, Any]] = []
    for channel in BotChannel:
        ok = await bots[channel].delete_webhook(drop_pending_updates=drop_pending)
        results.append({"channel": channel.value, "deleted": bool(ok)})
    return results


async def _run_cli(action: str, drop_pending: bool) -> None:
    settings = get_settings()
    bots = build_bots_from_settings(settings)
    try:
        if action == "set":
            output = await set_webhooks(settings, bots, drop_pending=drop_pending)
        elif action == "info":
            output = await get_webhooks_info(bots)
        else:
            output = await delete_webhooks(bots, drop_pending=drop_pending)
        print(json.dumps(output, ensure_ascii=False, indent=2))
    finally:
        for bot in bots.values():
            await bot.session.close()


def main() -> None:
    """Punto de entrada CLI: `python -m app.bot.webhooks set | info | delete`."""
    parser = argparse.ArgumentParser(description="Gestión de webhooks multi-bot")
    parser.add_argument("action", choices=["set", "info", "delete"])
    parser.add_argument("--drop-pending", action="store_true")
    args = parser.parse_args()
    asyncio.run(_run_cli(args.action, args.drop_pending))


if __name__ == "__main__":
    main()
