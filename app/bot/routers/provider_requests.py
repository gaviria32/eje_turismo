"""Prestador: solicitudes recibidas, respuesta y cierre (Fase 8).

Trazabilidad: RF-012, RF-014, HU-13, BR-007, BR-008, BR-014, AC-007, AC-008, A5.
"""

from collections.abc import Mapping

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import RequestCb
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import cancel_keyboard, confirm_cancel_keyboard
from app.bot.render import pager_row, reservation_summary, total_pages
from app.bot.routers.helpers_ui import callback_message
from app.bot.states.provider import ReplyForm
from app.core.enums import BotChannel, RequestStatus
from app.core.i18n import t
from app.notifications.service import NotificationService
from app.offers.requests.service import RequestService, RequestView
from app.users.auth import Actor, AuthorizationService

_PAGE_SIZE = 6
MAX_REPLY_LENGTH = 1000
_FILTERS: dict[str, RequestStatus | None] = {
    "list": None,
    "listn": RequestStatus.NUEVA,
    "listr": RequestStatus.RESPONDIDA,
    "listc": RequestStatus.CERRADA,
}
_FILTER_LABELS = {
    "list": "req.filter.all",
    "listn": "status.nueva",
    "listr": "status.respondida",
    "listc": "status.cerrada",
}


def _btn(text: str, cb: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb)


def render_request(view: RequestView, lang: str | None) -> str:
    """Texto de detalle de una solicitud para el prestador (@usuario solo si autorizado)."""
    req = view.request
    username_line = (
        t("req.detail_username", lang, username=view.visitor_username)
        if view.visitor_username
        else ""
    )
    response_block = (
        t("req.detail_response", lang, response=req.response_text) if req.response_text else ""
    )
    text = t(
        "req.detail",
        lang,
        id=req.id,
        status=t(f"status.{req.status}", lang),
        offer=view.offer_name,
        visitor=view.visitor_public_name,
        username_line=username_line,
        date=req.created_at.strftime("%Y-%m-%d %H:%M") if req.created_at else "",
        message=req.message,
        response_block=response_block,
    )
    summary = reservation_summary(req.request_type, req.reservation_date, req.party_size, lang)
    if summary:
        header, _, rest = text.partition("\n")
        text = f"{header}\n{summary}\n{rest}"
    return text


def create_provider_requests_router() -> Router:
    """Router de solicitudes del prestador (canal `provider`)."""
    router = Router(name="provider_requests")

    async def _show_list(
        target: Message, actor: Actor, session: AsyncSession, action: str, page: int
    ) -> None:
        status = _FILTERS[action]
        views, total = await RequestService(session).list_for_provider(
            provider_user_id=actor.user_id,
            actor_role=actor.role,
            status=status,
            page=page,
            page_size=_PAGE_SIZE,
        )
        lang = actor.language
        pages = total_pages(total, _PAGE_SIZE)
        filter_row = [
            _btn(t(label, lang), RequestCb(action=name, page=1).pack())
            for name, label in _FILTER_LABELS.items()
        ]
        rows = [filter_row[:2], filter_row[2:]]
        for view in views:
            mark = "🗓 " if view.request.request_type == "reserva" else ""
            label = (
                f"{mark}#{view.request.id} {view.offer_name[:25]} · "
                f"{t(f'status.{view.request.status}', lang)}"
            )
            rows.append(
                [_btn(label, RequestCb(action="detail", id=view.request.id, page=page).pack())]
            )
        nav = pager_row(page, pages, lang, lambda p: RequestCb(action=action, page=p).pack())
        if nav:
            rows.append(nav)
        key = "req.list_title" if views else "req.list_empty"
        filter_name = t(_FILTER_LABELS[action], lang)
        await target.answer(
            t(key, lang, filter=filter_name, page=page, total_pages=pages),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.message(Command("solicitudes"))
    async def cmd_requests(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        await state.clear()
        await _show_list(message, actor, db_session, "list", 1)

    @router.callback_query(F.data == "menu:requests")
    async def menu_requests(
        callback: CallbackQuery, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None:
            await state.clear()
            await _show_list(target, actor, db_session, "list", 1)
        await callback.answer()

    @router.callback_query(RequestCb.filter(F.action.in_(set(_FILTERS))))
    async def cb_list(
        callback: CallbackQuery,
        callback_data: RequestCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None:
            await _show_list(target, actor, db_session, callback_data.action, callback_data.page)
        await callback.answer()

    @router.callback_query(RequestCb.filter(F.action == "detail"))
    async def cb_detail(
        callback: CallbackQuery,
        callback_data: RequestCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        view = await RequestService(db_session).get_provider_view(
            request_id=callback_data.id,
            provider_user_id=actor.user_id,
            actor_role=actor.role,
        )
        lang = actor.language
        rid = view.request.id
        rows: list[list[InlineKeyboardButton]] = []
        if view.request.status == RequestStatus.NUEVA:
            reply_cb = RequestCb(action="reply", id=rid).pack()
            rows.append([_btn(t("req.btn.reply", lang), reply_cb)])
        if view.request.status == RequestStatus.RESPONDIDA:
            close_cb = RequestCb(action="close", id=rid).pack()
            rows.append([_btn(t("req.btn.close", lang), close_cb)])
        back_cb = RequestCb(action="list", page=callback_data.page).pack()
        rows.append([_btn(t("admin.btn.back_list", lang), back_cb)])
        if target is not None:
            await target.answer(
                render_request(view, lang), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
            )
        await callback.answer()

    @router.callback_query(RequestCb.filter(F.action == "reply"))
    async def cb_reply(
        callback: CallbackQuery,
        callback_data: RequestCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        # Verifica propiedad antes de abrir el formulario (BR-008).
        view = await RequestService(db_session).get_provider_view(
            request_id=callback_data.id,
            provider_user_id=actor.user_id,
            actor_role=actor.role,
        )
        if view.request.status != RequestStatus.NUEVA:
            await callback.answer()
            return
        await state.clear()
        await state.set_state(ReplyForm.waiting_text)
        await state.update_data(request_id=view.request.id)
        if target is not None:
            await target.answer(
                t("req.ask_reply", actor.language), reply_markup=cancel_keyboard(actor.language)
            )
        await callback.answer()

    @router.message(ReplyForm.waiting_text, F.text)
    async def on_reply_text(message: Message, actor: Actor, state: FSMContext) -> None:
        AuthorizationService.require_active_provider(actor)
        text = (message.text or "").strip()
        lang = actor.language
        if not text:
            await handle_invalid_form_input(message, lang, t("offer.err.empty", lang))
            return
        if len(text) > MAX_REPLY_LENGTH:
            await handle_invalid_form_input(
                message, lang, t("offer.err.too_long", lang, max_len=MAX_REPLY_LENGTH)
            )
            return
        await state.update_data(reply_text=text)
        await state.set_state(ReplyForm.confirm)
        await message.answer(
            t("req.reply_confirm", lang, text=text),
            reply_markup=confirm_cancel_keyboard(lang, RequestCb(action="send").pack()),
        )

    @router.callback_query(RequestCb.filter(F.action == "send"))
    async def cb_send(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if await state.get_state() != ReplyForm.confirm.state:
            await callback.answer()
            return
        data = await state.get_data()
        service = RequestService(db_session)
        await service.respond_request(
            request_id=int(data["request_id"]),
            provider_user_id=actor.user_id,
            actor_role=actor.role,
            response_text=str(data["reply_text"]),
        )
        view = await service.build_view(int(data["request_id"]))
        await db_session.commit()
        await state.clear()
        delivered = await NotificationService(bots).notify_visitor_response(
            visitor_telegram_id=view.visitor_telegram_id,
            visitor_language=view.visitor_language,
            company=view.provider_company,
            offer_name=view.offer_name,
            response=str(view.request.response_text or ""),
        )
        key = "req.reply_sent" if delivered else "req.reply_not_delivered"
        if target is not None:
            await target.answer(t(key, actor.language))
        await callback.answer()

    @router.callback_query(RequestCb.filter(F.action == "close"))
    async def cb_close(
        callback: CallbackQuery,
        callback_data: RequestCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        await RequestService(db_session).close_request(
            request_id=callback_data.id,
            provider_user_id=actor.user_id,
            actor_role=actor.role,
        )
        await db_session.commit()
        target = callback_message(callback)
        if target is not None:
            await target.answer(t("req.closed", actor.language))
        await callback.answer()

    return router
