"""Administrador: revisión de ofertas y ediciones, suspensión y reactivación (Fase 6).

Trazabilidad: RF-003, RF-007, RF-015, HU-05, HU-06, HU-07, BR-005, BR-006, AC-004, A3, A4.
"""

from collections.abc import Mapping

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import OfferAdminCb
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import cancel_keyboard, confirm_cancel_keyboard
from app.bot.photos import send_offer_album
from app.bot.render import (
    admin_offers_keyboard,
    render_offer_detail,
    total_pages,
)
from app.bot.routers.helpers_ui import callback_message
from app.bot.states.admin import OfferReviewForm
from app.core.enums import BotChannel, OfferStatus, UserRole
from app.core.exceptions import AlreadyProcessedError
from app.core.i18n import t
from app.notifications.service import NotificationService
from app.offers.queries import ADMIN_OFFER_FILTERS, OfferDetail, OfferQueryService
from app.offers.service import OfferService
from app.users.auth import Actor, AuthorizationService

_PAGE_SIZE = 6
MAX_REASON_LENGTH = 300


def _require_admin(actor: Actor) -> None:
    AuthorizationService.require_role(actor, (UserRole.ADMIN,))


def _btn(text: str, cb: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb)


def _shown_name(detail: OfferDetail) -> str:
    return (detail.pending_version or detail.display_version).name


def create_admin_offers_router() -> Router:
    """Router de revisión de ofertas para administradores."""
    router = Router(name="admin_offers")

    async def _show_list(
        target: Message, actor: Actor, session: AsyncSession, status_filter: str, page: int
    ) -> None:
        if status_filter not in ADMIN_OFFER_FILTERS:
            status_filter = "pending"
        items, total = await OfferQueryService(session).list_admin_offers(
            actor_role=actor.role,
            status_filter=status_filter,
            page=page,
            page_size=_PAGE_SIZE,
        )
        lang = actor.language
        pages = total_pages(total, _PAGE_SIZE)
        key = "aof.menu_title" if items else "aof.empty"
        await target.answer(
            t(
                key,
                lang,
                filter=t(f"aof.filter.{status_filter}", lang),
                page=page,
                total_pages=pages,
            ),
            reply_markup=admin_offers_keyboard(items, status_filter, page, pages, lang),
        )

    @router.message(Command("ofertas"))
    async def cmd_offers(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_admin(actor)
        await state.clear()
        await _show_list(message, actor, db_session, "pending", 1)

    @router.callback_query(OfferAdminCb.filter(F.action == "list"))
    async def cb_list(
        callback: CallbackQuery,
        callback_data: OfferAdminCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        target = callback_message(callback)
        if target is not None:
            await _show_list(
                target, actor, db_session, callback_data.status, callback_data.page
            )
        await callback.answer()

    @router.callback_query(OfferAdminCb.filter(F.action == "detail"))
    async def cb_detail(
        callback: CallbackQuery,
        callback_data: OfferAdminCb,
        actor: Actor,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot] | None = None,
    ) -> None:
        _require_admin(actor)
        target = callback_message(callback)
        if target is None:
            await callback.answer()
            return
        lang = actor.language
        detail = await OfferQueryService(db_session).build_detail(callback_data.id)
        shown = detail.pending_version or detail.display_version
        await send_offer_album(
            target, shown.photos, channel=actor.channel, bots=bots, language=lang
        )
        oid = detail.offer.id
        status = OfferStatus(detail.offer.status)
        rows: list[list[InlineKeyboardButton]] = []
        if status == OfferStatus.PENDIENTE:
            approve_cb = OfferAdminCb(action="approve", id=oid).pack()
            reject_cb = OfferAdminCb(action="reject", id=oid).pack()
            rows.append(
                [
                    _btn(t("admin.btn.approve", lang), approve_cb),
                    _btn(t("admin.btn.reject", lang), reject_cb),
                ]
            )
        elif status == OfferStatus.APROBADA:
            if detail.pending_version is not None:
                rows.append(
                    [
                        _btn(
                            t("aof.btn.approve_version", lang),
                            OfferAdminCb(action="approve", id=oid).pack(),
                        ),
                        _btn(
                            t("aof.btn.reject_version", lang),
                            OfferAdminCb(action="reject", id=oid).pack(),
                        ),
                    ]
                )
            rows.append(
                [_btn(t("aof.btn.suspend", lang), OfferAdminCb(action="suspend", id=oid).pack())]
            )
        elif status == OfferStatus.SUSPENDIDA:
            rows.append(
                [
                    _btn(
                        t("aof.btn.reactivate", lang),
                        OfferAdminCb(action="reactivate", id=oid).pack(),
                    )
                ]
            )
        back = OfferAdminCb(action="list", status=callback_data.status, page=callback_data.page)
        rows.append([_btn(t("admin.btn.back_list", lang), back.pack())])
        text = render_offer_detail(detail, lang, show_provider=True, show_pending=True)
        if detail.pending_version is not None and status == OfferStatus.APROBADA:
            text = f"{t('aof.pending_version_title', lang)}\n{text}"
        await target.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await callback.answer()

    # ------------------------------------------------------------------ aprobar / reactivar
    async def _notify_result(
        bots: Mapping[BotChannel, Bot],
        detail: OfferDetail,
        *,
        name: str,
        new_status: str,
        reason: str | None = None,
        version_event: str | None = None,
    ) -> None:
        await NotificationService(bots).notify_provider_offer_status(
            provider_user=detail.provider_user,
            offer_id=detail.offer.id,
            name=name,
            new_status=new_status,
            reason=reason,
            version_event=version_event,
        )

    async def _already(target: Message | None, actor: Actor, state_name: str) -> None:
        if target is not None:
            await target.answer(t("aof.already_processed", actor.language, state=state_name))

    @router.callback_query(OfferAdminCb.filter(F.action == "approve"))
    async def cb_approve(
        callback: CallbackQuery,
        callback_data: OfferAdminCb,
        actor: Actor,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        _require_admin(actor)
        target = callback_message(callback)
        queries = OfferQueryService(db_session)
        detail = await queries.build_detail(callback_data.id)
        name = _shown_name(detail)
        try:
            result = await OfferService(db_session).review_offer(
                offer_id=callback_data.id,
                approve=True,
                actor_id=actor.user_id,
                actor_role=actor.role,
            )
        except AlreadyProcessedError as exc:
            await db_session.rollback()
            await _already(target, actor, t(f"status.{exc.current_state}", actor.language))
            await callback.answer()
            return
        await db_session.commit()
        done_key = "aof.done_approved" if result.kind == "offer" else "aof.done_version_approved"
        if target is not None:
            await target.answer(t(done_key, actor.language, name=name))
        await callback.answer()
        await _notify_result(
            bots,
            detail,
            name=name,
            new_status="aprobada",
            version_event="approved" if result.kind == "version" else None,
        )

    @router.callback_query(OfferAdminCb.filter(F.action == "reactivate"))
    async def cb_reactivate(
        callback: CallbackQuery,
        callback_data: OfferAdminCb,
        actor: Actor,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        _require_admin(actor)
        target = callback_message(callback)
        detail = await OfferQueryService(db_session).build_detail(callback_data.id)
        name = _shown_name(detail)
        try:
            await OfferService(db_session).change_offer_status(
                offer_id=callback_data.id,
                target_status=OfferStatus.APROBADA,
                actor_id=actor.user_id,
                actor_role=actor.role,
                expected_status=OfferStatus.SUSPENDIDA,
            )
        except AlreadyProcessedError as exc:
            await db_session.rollback()
            await _already(target, actor, t(f"status.{exc.current_state}", actor.language))
            await callback.answer()
            return
        await db_session.commit()
        if target is not None:
            await target.answer(t("aof.done_reactivated", actor.language, name=name))
        await callback.answer()
        await _notify_result(bots, detail, name=name, new_status="aprobada")

    # ------------------------------------------------------------------ rechazar / suspender
    @router.callback_query(OfferAdminCb.filter(F.action.in_({"reject", "suspend"})))
    async def cb_start_reason(
        callback: CallbackQuery,
        callback_data: OfferAdminCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        target = callback_message(callback)
        detail = await OfferQueryService(db_session).build_detail(callback_data.id)
        is_version = (
            callback_data.action == "reject"
            and detail.offer.status == OfferStatus.APROBADA
            and detail.pending_version is not None
        )
        await state.clear()
        await state.set_state(OfferReviewForm.waiting_reason)
        await state.update_data(
            offer_id=detail.offer.id,
            action=callback_data.action,
            is_version=is_version,
            expected_status=str(detail.offer.status),
            name=_shown_name(detail),
        )
        if target is not None:
            await target.answer(
                t("aof.reason_prompt", actor.language),
                reply_markup=cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.message(OfferReviewForm.waiting_reason, F.text)
    async def on_reason(message: Message, actor: Actor, state: FSMContext) -> None:
        _require_admin(actor)
        lang = actor.language
        reason = (message.text or "").strip()
        if not reason:
            await handle_invalid_form_input(message, lang, t("aof.reason_empty", lang))
            return
        if len(reason) > MAX_REASON_LENGTH:
            await handle_invalid_form_input(
                message, lang, t("offer.err.too_long", lang, max_len=MAX_REASON_LENGTH)
            )
            return
        data = await state.get_data()
        await state.update_data(reason=reason)
        await state.set_state(OfferReviewForm.waiting_confirm)
        if data["action"] == "suspend":
            key = "aof.confirm_suspend"
        elif data["is_version"]:
            key = "aof.confirm_reject_version"
        else:
            key = "aof.confirm_reject"
        await message.answer(
            t(key, lang, name=data["name"], reason=reason),
            reply_markup=confirm_cancel_keyboard(
                lang, OfferAdminCb(action="confirm", id=int(data["offer_id"])).pack()
            ),
        )

    @router.callback_query(OfferAdminCb.filter(F.action == "confirm"))
    async def cb_confirm(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        _require_admin(actor)
        target = callback_message(callback)
        if await state.get_state() != OfferReviewForm.waiting_confirm.state:
            await callback.answer()
            return
        data = await state.get_data()
        offer_id = int(data["offer_id"])
        reason = str(data["reason"])
        name = str(data["name"])
        expected = OfferStatus(data["expected_status"])
        detail = await OfferQueryService(db_session).build_detail(offer_id)
        service = OfferService(db_session)
        try:
            if data["action"] == "suspend":
                await service.change_offer_status(
                    offer_id=offer_id,
                    target_status=OfferStatus.SUSPENDIDA,
                    actor_id=actor.user_id,
                    actor_role=actor.role,
                    reason=reason,
                    expected_status=expected,
                )
                done_key, status, event = "aof.done_suspended", "suspendida", None
            else:
                result = await service.review_offer(
                    offer_id=offer_id,
                    approve=False,
                    actor_id=actor.user_id,
                    actor_role=actor.role,
                    reason=reason,
                    expected_status=expected,
                )
                if result.kind == "version":
                    done_key, status, event = "aof.done_version_rejected", "aprobada", "rejected"
                else:
                    done_key, status, event = "aof.done_rejected", "rechazada", None
        except AlreadyProcessedError as exc:
            await db_session.rollback()
            await state.clear()
            await _already(target, actor, t(f"status.{exc.current_state}", actor.language))
            await callback.answer()
            return
        await db_session.commit()
        await state.clear()
        if target is not None:
            await target.answer(t(done_key, actor.language, name=name))
        await callback.answer()
        await _notify_result(
            bots, detail, name=name, new_status=status, reason=reason, version_event=event
        )

    return router
