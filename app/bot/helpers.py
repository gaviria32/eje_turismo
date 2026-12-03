"""Helpers reutilizables para formularios conversacionales y mensajes."""

from aiogram.types import Message

from app.bot.keyboards import cancel_keyboard
from app.core.i18n import t


async def handle_invalid_form_input(
    message: Message,
    language: str | None,
    reason: str,
) -> None:
    """Explica entrada inválida y ofrece reintentar o cancelar sin cambiar el estado FSM."""
    await message.answer(
        text=t("form.invalid_input", language, reason=reason),
        reply_markup=cancel_keyboard(language),
    )
