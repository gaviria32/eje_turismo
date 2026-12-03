"""Módulo BotWebhookHandler: punto de entrada Telegram en modo webhook y routers por rol."""

from app.bot.dispatcher import create_bot, create_dispatcher
from app.bot.webhook import BotWebhookHandler, verify_webhook_secret, webhook_router

__all__ = [
    "BotWebhookHandler",
    "create_bot",
    "create_dispatcher",
    "verify_webhook_secret",
    "webhook_router",
]
