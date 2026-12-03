"""Rutas HTTP de la Mini App: la página (`/miniapp/{canal}`) y su API de datos.

La API exige el header `X-Telegram-Init-Data` firmado por el bot del mismo canal: un usuario
solo puede ver el panel del bot desde el que lo abrió y según su rol en ese bot.
"""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.logging import get_logger
from app.miniapp.auth import InvalidInitDataError, validate_init_data
from app.miniapp.service import DashboardService
from app.users.models import User

logger = get_logger(__name__)

STATIC_DIR = Path(__file__).parent / "static"

miniapp_router = APIRouter(tags=["miniapp"])


def _channel(value: str) -> BotChannel:
    try:
        return BotChannel(value)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown bot channel") from exc


@miniapp_router.get("/miniapp/{channel}", include_in_schema=False)
async def miniapp_page(channel: str) -> FileResponse:
    """Página única de la Mini App; el panel concreto lo decide la API según el usuario."""
    _channel(channel)
    return FileResponse(
        STATIC_DIR / "index.html",
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


@miniapp_router.get("/miniapp/static/{name}", include_in_schema=False)
async def miniapp_static(name: str) -> FileResponse:
    """Recursos de la página (CSS y JS propios), comunes a los 3 bots."""
    allowed = {"app.js": "text/javascript", "styles.css": "text/css"}
    if name not in allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return FileResponse(STATIC_DIR / name, media_type=allowed[name])


@miniapp_router.get("/miniapp/api/{channel}/dashboard")
async def miniapp_dashboard(
    channel: str,
    request: Request,
    x_telegram_init_data: str | None = Header(default=None),
) -> dict[str, Any]:
    """Datos del panel del usuario autenticado por la firma de Telegram."""
    resolved = _channel(channel)
    settings: Settings = request.app.state.settings
    try:
        tg_user = validate_init_data(x_telegram_init_data or "", settings.bot_token_for(resolved))
    except InvalidInitDataError as exc:
        logger.warning(
            "Mini App rechazada",
            extra={"event": "miniapp_rejected", "channel": resolved.value, "reason": str(exc)},
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid Telegram init data") from exc

    async with request.app.state.session_factory() as session:
        user = (
            await session.execute(
                select(User)
                .where(User.channel == str(resolved), User.telegram_id == tg_user.telegram_id)
                .options(selectinload(User.provider_profile))
            )
        ).scalar_one_or_none()
        if user is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Open the bot and send /start first")

        service = DashboardService(session)
        base: dict[str, Any] = {"language": user.language or "es", "name": user.public_name}

        if resolved == BotChannel.ADMIN:
            if user.role != UserRole.ADMIN:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only")
            return {**base, "kind": "admin", **await service.admin(user.language)}

        if resolved == BotChannel.PROVIDER:
            profile = user.provider_profile
            if user.role != UserRole.PRESTADOR or profile is None:
                return {**base, "kind": "provider_unregistered"}
            if profile.status != ProviderStatus.APROBADO:
                return {
                    **base,
                    "kind": "provider_not_approved",
                    "provider_status": profile.status,
                    "company": profile.company_name,
                }
            return {**base, "kind": "provider", **await service.provider(user, profile)}

        return {**base, "kind": "visitor", **await service.visitor(user)}
