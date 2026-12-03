"""Visitante: solicitud de información o interés de reserva (Fase 8).

Trazabilidad: RF-011, RF-012, RF-014, HU-19, HU-20, BR-007, BR-014, AC-007, AC-010, A5.
"""

from collections.abc import Mapping
from datetime import date

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import RequestCb
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import cancel_keyboard, main_menu_keyboard
from app.bot.offer_form import FormInputError, parse_date
from app.bot.render import reservation_summary
from app.bot.routers.helpers_ui import callback_message
from app.bot.states.visitor import RequestForm
from app.core.enums import BotChannel, RequestType, UserRole
from app.core.exceptions import DomainValidationError
from app.core.i18n import t
from app.notifications.service import NotificationService
from app.offers.queries import OfferQueryService
from app.offers.requests.models import TouristRequest
from app.offers.requests.service import (
    MAX_PARTY_SIZE,
    MAX_REQUEST_MESSAGE_LENGTH,
    RequestService,
    validate_reservation,
)
from app.offers.service import resolve_localized_text
from app.users.auth import Actor, AuthorizationService


def _btn(text: str, cb: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb)


def validate_request_message(value: str | None) -> str:
    """Mensaje 1..500 caracteres; devuelve la clave i18n del error vía excepción."""
    cleaned = (value or "").strip()
    if not cleaned:
        raise DomainValidationError("empty", code="req.err.empty")
    if len(cleaned) > MAX_REQUEST_MESSAGE_LENGTH:
        raise DomainValidationError("too_long", code="req.err.too_long")
    return cleaned


def _with_reservation(message: str, req: TouristRequest, lang: str | None) -> str:
    summary = reservation_summary(req.request_type, req.reservation_date, req.party_size, lang)
    return f"{summary}\n\n{message}" if summary else message


def create_visitor_requests_router() -> Router:
    """Router de solicitudes del visitante (canal `visitor`)."""
    router = Router(name="visitor_requests")

    @router.callback_query(RequestCb.filter(F.action == "new"))
    async def cb_new(
        callback: CallbackQuery,
        callback_data: RequestCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        target = callback_message(callback)
        if target is None:
            await callback.answer()
            return
        lang = actor.language
        detail = await OfferQueryService(db_session).get_visible_detail(callback_data.id)
        if detail is None:
            await target.answer(t("req.not_available", lang))
            await callback.answer()
            return
        version = detail.published_version or detail.latest_version
        name, _ = resolve_localized_text(version, lang or "es")
        await state.clear()
        await state.set_state(RequestForm.message)
        await state.update_data(
            offer_id=detail.offer.id, offer_name=name, request_type=RequestType.INFORMACION
        )
        await target.answer(
            t("req.ask_message", lang, offer=name), reply_markup=cancel_keyboard(lang)
        )
        await callback.answer()

    # ------------------------------------------------------------ interés en reservar
    def _skip_keyboard(lang: str | None) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [_btn(t("req.btn.skip", lang), RequestCb(action="skip").pack())],
                [_btn(t("menu.btn.cancel", lang), "action:cancel")],
            ]
        )

    @router.callback_query(RequestCb.filter(F.action == "reserve"))
    async def cb_reserve(
        callback: CallbackQuery,
        callback_data: RequestCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        """Interés en reservar: fecha y personas (opcionales), luego el mensaje de siempre."""
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        target = callback_message(callback)
        if target is None:
            await callback.answer()
            return
        lang = actor.language
        detail = await OfferQueryService(db_session).get_visible_detail(callback_data.id)
        if detail is None:
            await target.answer(t("req.not_available", lang))
            await callback.answer()
            return
        version = detail.published_version or detail.latest_version
        name, _ = resolve_localized_text(version, lang or "es")
        await state.clear()
        await state.set_state(RequestForm.reserve_date)
        await state.update_data(
            offer_id=detail.offer.id,
            offer_name=name,
            request_type=RequestType.RESERVA,
            reservation_date=None,
            party_size=None,
        )
        await target.answer(t("req.ask_date", lang, offer=name), reply_markup=_skip_keyboard(lang))
        await callback.answer()

    async def _ask_party(target: Message, actor: Actor, state: FSMContext) -> None:
        await state.set_state(RequestForm.party_size)
        await target.answer(
            t("req.ask_party", actor.language), reply_markup=_skip_keyboard(actor.language)
        )

    async def _ask_reserve_message(target: Message, actor: Actor, state: FSMContext) -> None:
        await state.set_state(RequestForm.message)
        await target.answer(
            t("req.ask_message_reserve", actor.language),
            reply_markup=cancel_keyboard(actor.language),
        )

    @router.message(RequestForm.reserve_date, F.text)
    async def on_reserve_date(message: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        lang = actor.language
        try:
            chosen = parse_date(message.text)
        except FormInputError as exc:
            await handle_invalid_form_input(message, lang, t(exc.key, lang))
            return
        try:
            validate_reservation(RequestType.RESERVA, chosen, None)
        except DomainValidationError:
            await handle_invalid_form_input(message, lang, t("req.err.date_range", lang))
            return
        await state.update_data(reservation_date=chosen.isoformat())
        await _ask_party(message, actor, state)

    @router.message(RequestForm.party_size, F.text)
    async def on_party_size(message: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        lang = actor.language
        raw = (message.text or "").strip()
        if not raw.isdigit() or not (1 <= int(raw) <= MAX_PARTY_SIZE):
            await handle_invalid_form_input(message, lang, t("req.err.party", lang))
            return
        await state.update_data(party_size=int(raw))
        await _ask_reserve_message(message, actor, state)

    @router.callback_query(RequestCb.filter(F.action == "skip"))
    async def cb_skip(callback: CallbackQuery, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        target = callback_message(callback)
        current = await state.get_state()
        if target is not None and current == RequestForm.reserve_date.state:
            await _ask_party(target, actor, state)
        elif target is not None and current == RequestForm.party_size.state:
            await _ask_reserve_message(target, actor, state)
        await callback.answer()

    async def _confirm(target: Message, actor: Actor, state: FSMContext) -> None:
        lang = actor.language
        data = await state.get_data()
        await state.set_state(RequestForm.confirm)
        share = t("req.yes", lang) if data.get("share") else t("req.no", lang)
        reserve = data.get("request_type") == RequestType.RESERVA
        details = reservation_summary(
            str(data.get("request_type") or RequestType.INFORMACION),
            date.fromisoformat(data["reservation_date"]) if data.get("reservation_date") else None,
            data.get("party_size"),
            lang,
        )
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    _btn(t("btn.send", lang), RequestCb(action="send").pack()),
                    _btn(t("menu.btn.cancel", lang), "action:cancel"),
                ]
            ]
        )
        if reserve:
            text = t(
                "req.confirm_reserve",
                lang,
                offer=data["offer_name"],
                details=details,
                message=data["message"],
                share=share,
            )
        else:
            text = t(
                "req.confirm", lang, offer=data["offer_name"], message=data["message"], share=share
            )
        await target.answer(text, reply_markup=keyboard)

    @router.message(RequestForm.message, F.text)
    async def on_message(message: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        lang = actor.language
        try:
            text = validate_request_message(message.text)
        except DomainValidationError as exc:
            await handle_invalid_form_input(message, lang, t(str(exc.code), lang))
            return
        await state.update_data(message=text, share=False)
        username = message.from_user.username if message.from_user else None
        if not username:
            await _confirm(message, actor, state)
            return
        await state.set_state(RequestForm.share_choice)
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    _btn(t("req.btn.share_yes", lang), RequestCb(action="share", id=1).pack()),
                    _btn(t("req.btn.share_no", lang), RequestCb(action="share", id=0).pack()),
                ],
                [_btn(t("menu.btn.cancel", lang), "action:cancel")],
            ]
        )
        await message.answer(t("req.ask_share", lang), reply_markup=keyboard)

    @router.callback_query(RequestCb.filter(F.action == "share"))
    async def cb_share(
        callback: CallbackQuery,
        callback_data: RequestCb,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        target = callback_message(callback)
        if target is None or await state.get_state() != RequestForm.share_choice.state:
            await callback.answer()
            return
        await state.update_data(share=bool(callback_data.id))
        await _confirm(target, actor, state)
        await callback.answer()

    @router.callback_query(RequestCb.filter(F.action == "send"))
    async def cb_send(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        AuthorizationService.require_role(actor, (UserRole.VISITANTE,))
        target = callback_message(callback)
        if target is None or await state.get_state() != RequestForm.confirm.state:
            await callback.answer()
            return
        data = await state.get_data()
        lang = actor.language
        service = RequestService(db_session)
        try:
            req = await service.create_request(
                offer_id=int(data["offer_id"]),
                visitor_user_id=actor.user_id,
                message=str(data["message"]),
                share_username=bool(data.get("share")),
                request_type=RequestType(data.get("request_type") or RequestType.INFORMACION),
                reservation_date=(
                    date.fromisoformat(data["reservation_date"])
                    if data.get("reservation_date")
                    else None
                ),
                party_size=data.get("party_size"),
            )
        except DomainValidationError:
            await state.clear()
            await target.answer(t("req.not_available", lang))
            await callback.answer()
            return
        view = await service.build_view(req.id)
        await db_session.commit()
        await state.clear()
        await target.answer(t("req.sent", lang), reply_markup=main_menu_keyboard(actor))
        await callback.answer()
        await NotificationService(bots).notify_provider_new_request(
            provider_telegram_id=view.provider_telegram_id,
            provider_language=view.provider_language,
            offer_name=view.offer_name,
            visitor_name=view.visitor_public_name,
            message=_with_reservation(req.message, req, view.provider_language),
            visitor_username=view.visitor_username,
            request_id=req.id,
        )

    return router
