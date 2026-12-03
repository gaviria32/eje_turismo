"""Router del asistente: atiende el texto libre que ningún otro manejador reconoce.

Se incluye el ÚLTIMO en cada Dispatcher. Por eso los comandos, los botones y los formularios
conversacionales tienen siempre prioridad: el asistente solo recibe lo que antes quedaba sin
respuesta (texto libre fuera de un formulario, o comandos desconocidos como "/menu").
"""

import contextlib
import re

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent import ConversationAgent
from app.ai.tools import ToolContext
from app.bot.keyboards import main_menu_keyboard
from app.bot.states.visitor import SearchForm
from app.core.i18n import t
from app.core.logging import get_logger
from app.users.auth import Actor

logger = get_logger(__name__)

# Estados en los que el usuario no está escribiendo un dato de formulario.
_FREE_STATES = {None, SearchForm.browsing.state}
_MARKDOWN_EMPHASIS = re.compile(r"(\*\*|__)")


def _clean(text: str) -> str:
    """Los mensajes se envían como texto plano: se quitan las marcas de negrita Markdown."""
    return _MARKDOWN_EMPHASIS.sub("", text).strip()


def create_ai_router() -> Router:
    """Crea el router de lenguaje natural (común a los 3 bots)."""
    router = Router(name="ai_assistant")

    @router.message(F.text)
    async def on_free_text(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bot: Bot,
        dispatcher: Dispatcher,
        ai_agent: ConversationAgent | None = None,
    ) -> None:
        lang = actor.language
        if await state.get_state() not in _FREE_STATES:
            # A mitad de un formulario el texto no se interpreta como conversación.
            await message.answer(t("ai.in_form", lang))
            return
        if ai_agent is None:
            await message.answer(t("ai.unavailable", lang), reply_markup=main_menu_keyboard(actor))
            return
        if not ai_agent.rate_limiter.allow((actor.channel.value, actor.telegram_id)):
            await message.answer(t("ai.rate_limited", lang))
            return

        # Las herramientas despachan actualizaciones anidadas con su propia sesión de BD:
        # se confirma la de este update para no retener bloqueos (p. ej. la fila del usuario).
        await db_session.commit()
        with contextlib.suppress(TelegramAPIError):
            await bot.send_chat_action(chat_id=message.chat.id, action="typing")

        ctx = ToolContext(
            actor=actor,
            message=message,
            state=state,
            session=db_session,
            dispatcher=dispatcher,
            bot=bot,
        )
        try:
            result = await ai_agent.reply(ctx, message.text or "")
        except Exception as exc:  # noqa: BLE001 - sin IA el bot debe seguir siendo usable
            await db_session.rollback()
            logger.warning(
                "El asistente no pudo responder",
                extra={"event": "ai_failed", "error_type": type(exc).__name__},
            )
            await message.answer(t("ai.error", lang), reply_markup=main_menu_keyboard(actor))
            return

        if result.text:
            await message.answer(_clean(result.text))
        elif not result.actions:
            await message.answer(t("ai.error", lang), reply_markup=main_menu_keyboard(actor))

    return router
