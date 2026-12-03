"""Fábricas de routers de aiogram organizados por rol."""

from app.bot.routers.admin import create_admin_router
from app.bot.routers.common import create_common_router
from app.bot.routers.provider import create_provider_router
from app.bot.routers.visitor import create_visitor_router

__all__ = [
    "create_admin_router",
    "create_common_router",
    "create_provider_router",
    "create_visitor_router",
]
