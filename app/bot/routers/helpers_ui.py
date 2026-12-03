"""Utilidades de UI compartidas por los routers de prestador, admin y visitante."""

from aiogram.types import CallbackQuery, Message


def callback_message(callback: CallbackQuery) -> Message | None:
    """Mensaje accesible asociado a un callback (o `None` si ya no está disponible)."""
    message = callback.message
    return message if isinstance(message, Message) else None
