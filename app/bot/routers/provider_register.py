"""Registro de prestadores en el bot de prestadores (Fase 5).

Trazabilidad: RF-001, HU-09, A1, AC-001, MSG-01.
"""

from collections.abc import Mapping
from dataclasses import replace

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import FormCb
from app.bot.commands import refresh_commands
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import cancel_keyboard, main_menu_keyboard
from app.bot.registration import (
    RegistrationInputError,
    validate_company,
    validate_email,
    validate_phone,
)
from app.bot.routers.helpers_ui import callback_message
from app.bot.states.provider import RegisterForm
from app.core.enums import BotChannel, OfferType, ProviderStatus, UserRole
from app.core.i18n import t
from app.notifications.service import NotificationService
from app.users.auth import Actor, AuthorizationService
from app.users.service import UserService


def create_register_router() -> Router:
    """Router de autoinscripción (solo canal `provider`)."""
    router = Router(name="provider_register")

    async def _start(target: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_visitor_for_registration(actor)
        await state.clear()
        await state.set_state(RegisterForm.company_name)
        await target.answer(
            t("reg.intro", actor.language), reply_markup=cancel_keyboard(actor.language)
        )

    @router.message(Command("registrar"))
    async def cmd_register(message: Message, actor: Actor, state: FSMContext) -> None:
        await _start(message, actor, state)

    @router.callback_query(F.data == "menu:register")
    async def menu_register(callback: CallbackQuery, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_visitor_for_registration(actor)
        target = callback_message(callback)
        if target is not None:
            await _start(target, actor, state)
        await callback.answer()

    @router.message(RegisterForm.company_name, F.text)
    async def on_company(message: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_visitor_for_registration(actor)
        lang = actor.language
        try:
            company = validate_company(message.text)
        except RegistrationInputError as exc:
            await handle_invalid_form_input(message, lang, t(exc.key, lang))
            return
        await state.update_data(company=company)
        await state.set_state(RegisterForm.offer_type)
        rows = [
            [
                InlineKeyboardButton(
                    text=t(f"offer_type.{offer_type}", lang),
                    callback_data=FormCb(action="rtype", value=str(offer_type)).pack(),
                )
            ]
            for offer_type in OfferType
        ]
        rows.append(
            [InlineKeyboardButton(text=t("menu.btn.cancel", lang), callback_data="action:cancel")]
        )
        await message.answer(
            t("reg.ask_type", lang), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )

    @router.callback_query(FormCb.filter(F.action == "rtype"))
    async def on_type(
        callback: CallbackQuery, callback_data: FormCb, actor: Actor, state: FSMContext
    ) -> None:
        AuthorizationService.require_visitor_for_registration(actor)
        target = callback_message(callback)
        if target is None or await state.get_state() != RegisterForm.offer_type.state:
            await callback.answer()
            return
        await state.update_data(offer_type=str(OfferType(callback_data.value)))
        await state.set_state(RegisterForm.phone)
        await target.answer(
            t("reg.ask_phone", actor.language), reply_markup=cancel_keyboard(actor.language)
        )
        await callback.answer()

    @router.message(RegisterForm.phone, F.text)
    async def on_phone(message: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_visitor_for_registration(actor)
        lang = actor.language
        try:
            phone = validate_phone(message.text)
        except RegistrationInputError as exc:
            await handle_invalid_form_input(message, lang, t(exc.key, lang))
            return
        await state.update_data(phone=phone)
        await state.set_state(RegisterForm.email)
        await message.answer(t("reg.ask_email", lang), reply_markup=cancel_keyboard(lang))

    @router.message(RegisterForm.email, F.text)
    async def on_email(message: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_visitor_for_registration(actor)
        lang = actor.language
        try:
            email = validate_email(message.text)
        except RegistrationInputError as exc:
            await handle_invalid_form_input(message, lang, t(exc.key, lang))
            return
        await state.update_data(email=email)
        await state.set_state(RegisterForm.confirm)
        data = await state.get_data()
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("reg.btn.submit", lang),
                        callback_data=FormCb(action="rsubmit").pack(),
                    ),
                    InlineKeyboardButton(
                        text=t("menu.btn.cancel", lang), callback_data="action:cancel"
                    ),
                ]
            ]
        )
        await message.answer(
            t(
                "reg.confirm",
                lang,
                company=data["company"],
                type=t(f"offer_type.{data['offer_type']}", lang),
                phone=data["phone"],
                email=email,
            ),
            reply_markup=keyboard,
        )

    @router.callback_query(FormCb.filter(F.action == "rsubmit"))
    async def on_submit(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
        bot: Bot,
    ) -> None:
        AuthorizationService.require_visitor_for_registration(actor)
        target = callback_message(callback)
        if await state.get_state() != RegisterForm.confirm.state:
            await callback.answer()
            return
        data = await state.get_data()
        tg_user = callback.from_user
        public_name = " ".join(
            p for p in (tg_user.first_name, tg_user.last_name) if p
        ) or str(tg_user.id)
        users = UserService(db_session)
        profile = await users.register_provider(
            telegram_id=actor.telegram_id,
            public_name=public_name,
            username=tg_user.username,
            company_name=str(data["company"]),
            offer_type=OfferType(data["offer_type"]),
            phone=str(data["phone"]),
            email=str(data["email"]),
        )
        admins = await users.list_active_admins()
        await db_session.commit()
        await state.clear()

        updated = replace(
            actor, role=UserRole.PRESTADOR, provider_status=ProviderStatus.PENDIENTE
        )
        await refresh_commands(bot, updated)
        if target is not None:
            await target.answer(
                t("reg.submitted", actor.language), reply_markup=main_menu_keyboard(updated)
            )
        await callback.answer()
        await NotificationService(bots).notify_admins_new_provider(admins, profile)

    return router
