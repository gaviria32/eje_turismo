"""Router principal de Administrador: agrupa los sub-routers del panel."""

from aiogram import Router

from app.bot.routers.admin_offers import create_admin_offers_router
from app.bot.routers.admin_providers import create_admin_providers_router
from app.bot.routers.admin_reports import create_admin_reports_router
from app.bot.routers.admin_roles import create_admin_roles_router
from app.bot.routers.admin_taxonomy import create_admin_taxonomy_router


def create_admin_router() -> Router:
    """Crea el router del rol Administrador."""
    router = Router(name="admin")
    router.include_router(create_admin_taxonomy_router())
    router.include_router(create_admin_providers_router())
    router.include_router(create_admin_roles_router())
    router.include_router(create_admin_offers_router())
    router.include_router(create_admin_reports_router())
    return router
