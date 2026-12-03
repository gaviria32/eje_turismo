"""Registro dinámico de comandos de Telegram por canal, rol e idioma (RF-018)."""

from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeChat

from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.i18n import t
from app.miniapp.links import has_panel, panel_url
from app.users.auth import Actor


def get_command_names_for_actor(actor: Actor) -> list[str]:
    """Retorna la lista ordenada de comandos visibles según canal, rol y estado."""
    commands = ["start"]
    if actor.channel == BotChannel.ADMIN and actor.role == UserRole.ADMIN:
        commands.extend(["ofertas", "reportes", "audit"])
    elif actor.channel == BotChannel.PROVIDER:
        if actor.role == UserRole.VISITANTE:
            commands.append("registrar")
        elif (
            actor.role == UserRole.PRESTADOR
            and actor.provider_status == ProviderStatus.APROBADO
        ):
            commands.extend(["crear_oferta", "editar_oferta", "solicitudes"])
    elif actor.channel == BotChannel.VISITOR:
        commands.extend(["buscar", "eventos", "municipios"])
    if has_panel(actor) and panel_url(actor.channel):
        commands.append("panel")
    commands.extend(["idioma", "ayuda", "cancelar"])
    return commands


def get_commands_for_actor(actor: Actor) -> list[BotCommand]:
    """Construye los `BotCommand` localizados para el chat del usuario."""
    return [
        BotCommand(
            command=cmd,
            description=t(f"cmd.desc.{cmd}", language=actor.language),
        )
        for cmd in get_command_names_for_actor(actor)
    ]


async def refresh_commands(bot: Bot, actor: Actor) -> None:
    """Actualiza el menú de comandos de Telegram para el chat específico en el bot dado."""
    commands = get_commands_for_actor(actor)
    await bot.set_my_commands(
        commands=commands,
        scope=BotCommandScopeChat(chat_id=actor.telegram_id),
    )
