"""Router común: idioma, /start, /ayuda y /cancelar."""

from dataclasses import replace

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.commands import get_command_names_for_actor, refresh_commands
from app.bot.keyboards import language_keyboard, main_menu_keyboard, panel_button
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.i18n import t
from app.miniapp.links import has_panel, panel_url
from app.users.auth import Actor
from app.users.service import UserService


def _build_welcome_text(actor: Actor) -> str:
    if actor.channel == BotChannel.ADMIN and actor.role == UserRole.ADMIN:
        return t("welcome.admin", actor.language)
    if actor.channel == BotChannel.PROVIDER:
        if actor.role == UserRole.PRESTADOR:
            status_label = str(actor.provider_status or ProviderStatus.PENDIENTE)
            return t("welcome.prestador", actor.language, provider_status=status_label)
        return t("welcome.visitante", actor.language)
    return t("welcome.visitante", actor.language)


def _build_help_text(
    actor: Actor,
    provider_bot_username: str | None = None,
) -> str:
    lines = [t("help.header", actor.language)]
    for cmd in get_command_names_for_actor(actor):
        desc = t(f"cmd.desc.{cmd}", actor.language)
        lines.append(f"/{cmd} - {desc}")
    if (
        actor.channel == BotChannel.PROVIDER
        and actor.role == UserRole.PRESTADOR
        and actor.provider_status in (
            ProviderStatus.PENDIENTE,
            ProviderStatus.RECHAZADO,
            ProviderStatus.SUSPENDIDO,
        )
    ):
        lines.append("")
        lines.append(t(f"help.provider_status_{actor.provider_status}", actor.language))
    elif actor.channel == BotChannel.VISITOR:
        lines.append("")
        if provider_bot_username:
            lines.append(
                t("visitor.register_redirect", actor.language, username=provider_bot_username)
            )
        else:
            lines.append(t("visitor.register_redirect_no_user", actor.language))
    return "\n".join(lines)


def create_common_router() -> Router:
    """Crea el router común para comandos transversales de todos los canales."""
    router = Router(name="common")

    @router.message(CommandStart())
    async def handle_start(message: Message, actor: Actor, bot: Bot) -> None:
        await refresh_commands(bot, actor)
        await message.answer(
            text=_build_welcome_text(actor),
            reply_markup=main_menu_keyboard(actor),
        )

    @router.message(Command("idioma"))
    async def handle_language_command(message: Message, actor: Actor) -> None:
        await message.answer(
            text=t("lang.prompt", actor.language),
            reply_markup=language_keyboard(),
        )

    @router.callback_query(F.data == "menu:language")
    async def handle_language_menu_callback(callback: CallbackQuery, actor: Actor) -> None:
        if callback.message is not None:
            await callback.message.answer(
                text=t("lang.prompt", actor.language),
                reply_markup=language_keyboard(),
            )
        await callback.answer()

    @router.callback_query(F.data.in_({"lang:es", "lang:en"}))
    async def handle_language_selection(
        callback: CallbackQuery,
        actor: Actor,
        db_session: AsyncSession,
        bot: Bot,
    ) -> None:
        selected_lang = "en" if callback.data == "lang:en" else "es"
        await UserService(db_session).set_language(
            actor.telegram_id,
            selected_lang,
            channel=actor.channel,
        )
        updated_actor = replace(actor, language=selected_lang)
        await refresh_commands(bot, updated_actor)

        if callback.message is not None:
            await callback.message.answer(t(f"lang.set.{selected_lang}", selected_lang))
            await callback.message.answer(
                text=_build_welcome_text(updated_actor),
                reply_markup=main_menu_keyboard(updated_actor),
            )
        await callback.answer()

    @router.message(Command("panel"))
    async def handle_panel_command(message: Message, actor: Actor) -> None:
        url = panel_url(actor.channel)
        if not has_panel(actor):
            await message.answer(t("panel.not_allowed", actor.language))
            return
        if url is None:
            await message.answer(t("panel.unavailable", actor.language))
            return
        await message.answer(
            t("panel.open", actor.language),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[panel_button(url, actor.language)]]
            ),
        )

    @router.message(Command("ayuda"))
    async def handle_help_command(
        message: Message,
        actor: Actor,
        provider_bot_username: str | None = None,
    ) -> None:
        await message.answer(_build_help_text(actor, provider_bot_username))

    @router.callback_query(F.data == "menu:help")
    async def handle_help_callback(
        callback: CallbackQuery,
        actor: Actor,
        provider_bot_username: str | None = None,
    ) -> None:
        if callback.message is not None:
            await callback.message.answer(_build_help_text(actor, provider_bot_username))
        await callback.answer()

    @router.message(Command("cancelar"))
    async def handle_cancel_command(
        message: Message,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        current_state = await state.get_state()
        if current_state is None:
            await message.answer(t("cancel.nothing", actor.language))
            return
        await state.clear()
        await message.answer(t("cancel.done", actor.language))
        await message.answer(
            text=_build_welcome_text(actor),
            reply_markup=main_menu_keyboard(actor),
        )

    @router.callback_query(F.data == "action:cancel")
    async def handle_cancel_callback(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        current_state = await state.get_state()
        if callback.message is not None:
            if current_state is None:
                await callback.message.answer(t("cancel.nothing", actor.language))
            else:
                await state.clear()
                await callback.message.answer(t("cancel.done", actor.language))
                await callback.message.answer(
                    text=_build_welcome_text(actor),
                    reply_markup=main_menu_keyboard(actor),
                )
        await callback.answer()

    return router
