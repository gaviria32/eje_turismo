"""URL pública de la Mini App, configurada al arrancar la app (depende del túnel HTTPS)."""

from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.users.auth import Actor

_base_url: str | None = None


def configure_miniapp(base_url: str | None) -> None:
    """Fija la URL base pública (https://...) o la desactiva con `None`."""
    global _base_url
    cleaned = (base_url or "").strip().rstrip("/")
    _base_url = cleaned if cleaned.startswith("https://") else None


def panel_url(channel: BotChannel) -> str | None:
    """URL de la Mini App del canal, o `None` si no hay URL pública configurada."""
    return f"{_base_url}/miniapp/{channel.value}" if _base_url else None


def has_panel(actor: Actor) -> bool:
    """Quién ve el botón «Panel»: admin, prestador aprobado y cualquier visitante."""
    if actor.channel == BotChannel.ADMIN:
        return actor.role == UserRole.ADMIN
    if actor.channel == BotChannel.PROVIDER:
        return actor.role == UserRole.PRESTADOR and actor.provider_status == ProviderStatus.APROBADO
    return True
