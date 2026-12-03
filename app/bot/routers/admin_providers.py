"""Handlers de administración para prestadores (RF-002, HU-02, HU-03, HU-04)."""

from collections.abc import Mapping
from dataclasses import replace
from math import ceil

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdminNavCb, ProvCb, ReasonCb
from app.bot.commands import refresh_commands
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import confirm_cancel_keyboard, main_menu_keyboard, skip_or_cancel_keyboard
from app.bot.states.admin import ProviderReasonForm
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.exceptions import AlreadyProcessedError, EntityNotFoundError
from app.core.i18n import t
from app.notifications.service import NotificationService
from app.users.auth import Actor, AuthorizationService
from app.users.service import UserService

_PAGE_SIZE = 8
_MAX_REASON_LENGTH = 300


def _require_admin(actor: Actor) -> None:
    AuthorizationService.require_role(actor, (UserRole.ADMIN,))


def _provider_list_keyboard(
    providers: list[tuple[int, str, str]],
    status_filter: str,
    page: int,
    total_pages: int,
    lang: str | None,
) -> InlineKeyboardMarkup:
    filter_row = [
        InlineKeyboardButton(
            text=t("admin.btn.all", lang),
            callback_data=ProvCb(action="filter", status="all", page=1).pack(),
        ),
        InlineKeyboardButton(
            text=t("status.pendiente", lang),
            callback_data=ProvCb(action="filter", status=ProviderStatus.PENDIENTE, page=1).pack(),
        ),
        InlineKeyboardButton(
            text=t("status.aprobado", lang),
            callback_data=ProvCb(action="filter", status=ProviderStatus.APROBADO, page=1).pack(),
        ),
        InlineKeyboardButton(
            text=t("status.suspendido", lang),
            callback_data=ProvCb(action="filter", status=ProviderStatus.SUSPENDIDO, page=1).pack(),
        ),
    ]
    rows: list[list[InlineKeyboardButton]] = [filter_row]
    for prov_id, company_name, status in providers:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{company_name} ({t(f'status.{status}', lang)})",
                    callback_data=ProvCb(
                        action="detail", id=prov_id, status=status_filter, page=page
                    ).pack(),
                )
            ]
        )
    nav_row: list[InlineKeyboardButton] = []
    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                text=t("admin.btn.prev", lang),
                callback_data=ProvCb(action="filter", status=status_filter, page=page - 1).pack(),
            )
        )
    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                text=t("admin.btn.next", lang),
                callback_data=ProvCb(action="filter", status=status_filter, page=page + 1).pack(),
            )
        )
    if nav_row:
        rows.append(nav_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def create_admin_providers_router() -> Router:
    """Crea el router de gestión de prestadores para administradores."""
    router = Router(name="admin_providers")

    @router.callback_query(AdminNavCb.filter(F.section == "prov"))
    async def list_providers_nav(
        callback: CallbackQuery,
        callback_data: AdminNavCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        await _render_providers_list(callback, actor, db_session, "all", callback_data.page)

    @router.callback_query(ProvCb.filter(F.action == "filter"))
    async def list_providers_filtered(
        callback: CallbackQuery,
        callback_data: ProvCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        await _render_providers_list(
            callback, actor, db_session, callback_data.status, callback_data.page
        )

    async def _render_providers_list(
        callback: CallbackQuery,
        actor: Actor,
        db_session: AsyncSession,
        status_filter: str,
        page: int,
    ) -> None:
        _require_admin(actor)
        resolved = None if status_filter == "all" else ProviderStatus(status_filter)
        items, total = await UserService(db_session).list_providers(
            status=resolved, page=page, page_size=_PAGE_SIZE
        )
        total_pages = max(1, ceil(total / _PAGE_SIZE))
        if callback.message is not None:
            if not items:
                await callback.message.answer(
                    t("admin.prov.empty", actor.language),
                    reply_markup=_provider_list_keyboard([], status_filter, 1, 1, actor.language),
                )
            else:
                await callback.message.answer(
                    t(
                        "admin.prov.list_title",
                        actor.language,
                        page=page,
                        total_pages=total_pages,
                    ),
                    reply_markup=_provider_list_keyboard(
                        [(p.id, p.company_name, p.status) for p in items],
                        status_filter,
                        page,
                        total_pages,
                        actor.language,
                    ),
                )
        await callback.answer()

    @router.callback_query(ProvCb.filter(F.action == "detail"))
    async def detail_provider(
        callback: CallbackQuery,
        callback_data: ProvCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        try:
            prov = await UserService(db_session).get_provider_detail(callback_data.id)
        except EntityNotFoundError:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return

        action_buttons: list[InlineKeyboardButton] = []
        if prov.status == ProviderStatus.PENDIENTE:
            action_buttons = [
                InlineKeyboardButton(
                    text=t("admin.btn.approve", actor.language),
                    callback_data=ProvCb(action="approve", id=prov.id).pack(),
                ),
                InlineKeyboardButton(
                    text=t("admin.btn.reject", actor.language),
                    callback_data=ProvCb(action="reject", id=prov.id).pack(),
                ),
            ]
        elif prov.status == ProviderStatus.APROBADO:
            action_buttons = [
                InlineKeyboardButton(
                    text=t("admin.btn.suspend", actor.language),
                    callback_data=ProvCb(action="suspend", id=prov.id).pack(),
                )
            ]
        elif prov.status == ProviderStatus.SUSPENDIDO:
            action_buttons = [
                InlineKeyboardButton(
                    text=t("admin.btn.reactivate", actor.language),
                    callback_data=ProvCb(action="reactivate", id=prov.id).pack(),
                )
            ]
        elif prov.status == ProviderStatus.RECHAZADO:
            action_buttons = [
                InlineKeyboardButton(
                    text=t("admin.btn.approve", actor.language),
                    callback_data=ProvCb(action="approve", id=prov.id).pack(),
                )
            ]

        rows: list[list[InlineKeyboardButton]] = []
        if action_buttons:
            rows.append(action_buttons)
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("admin.btn.back_list", actor.language),
                    callback_data=ProvCb(
                        action="filter",
                        status=callback_data.status,
                        page=callback_data.page,
                    ).pack(),
                )
            ]
        )
        offer_type_label = (
            t(f"offer_type.{prov.offer_type}", actor.language)
            if prov.offer_type
            else t("common.not_provided", actor.language)
        )
        if callback.message is not None:
            await callback.message.answer(
                t(
                    "admin.prov.detail",
                    actor.language,
                    company_name=prov.company_name,
                    offer_type=offer_type_label,
                    phone=prov.phone or t("common.not_provided", actor.language),
                    email=prov.email or t("common.not_provided", actor.language),
                    status=t(f"status.{prov.status}", actor.language),
                    created_at=prov.created_at.strftime("%Y-%m-%d %H:%M UTC"),
                ),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            )
        await callback.answer()

    @router.callback_query(ProvCb.filter(F.action.in_({"approve", "reactivate"})))
    async def start_simple_provider_transition(
        callback: CallbackQuery,
        callback_data: ProvCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        prov = await UserService(db_session).get_provider_detail(callback_data.id)
        expected_from = (
            ProviderStatus.SUSPENDIDO
            if callback_data.action == "reactivate"
            else ProviderStatus(prov.status)
        )
        if callback_data.action == "approve" and prov.status not in (
            ProviderStatus.PENDIENTE,
            ProviderStatus.RECHAZADO,
        ):
            if callback.message is not None:
                await callback.message.answer(
                    t(
                        "admin.prov.already_processed",
                        actor.language,
                        status=t(f"status.{prov.status}", actor.language),
                    )
                )
            await callback.answer()
            return
        if callback_data.action == "reactivate" and prov.status != ProviderStatus.SUSPENDIDO:
            if callback.message is not None:
                await callback.message.answer(
                    t(
                        "admin.prov.already_processed",
                        actor.language,
                        status=t(f"status.{prov.status}", actor.language),
                    )
                )
            await callback.answer()
            return

        await state.set_state(ProviderReasonForm.waiting_confirm)
        await state.update_data(
            provider_id=prov.id,
            target_status=str(ProviderStatus.APROBADO),
            expected_from=str(expected_from),
            reactivated=(callback_data.action == "reactivate"),
            reason=None,
        )
        prompt_key = (
            "admin.prov.confirm_reactivate"
            if callback_data.action == "reactivate"
            else "admin.prov.confirm_approve"
        )
        if callback.message is not None:
            await callback.message.answer(
                t(prompt_key, actor.language, company_name=prov.company_name),
                reply_markup=confirm_cancel_keyboard(
                    actor.language,
                    ProvCb(action="confirm", id=prov.id).pack(),
                ),
            )
        await callback.answer()

    @router.callback_query(ProvCb.filter(F.action.in_({"reject", "suspend"})))
    async def start_reason_provider_transition(
        callback: CallbackQuery,
        callback_data: ProvCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        prov = await UserService(db_session).get_provider_detail(callback_data.id)
        expected_from = (
            ProviderStatus.PENDIENTE
            if callback_data.action == "reject"
            else ProviderStatus.APROBADO
        )
        if prov.status != expected_from:
            if callback.message is not None:
                await callback.message.answer(
                    t(
                        "admin.prov.already_processed",
                        actor.language,
                        status=t(f"status.{prov.status}", actor.language),
                    )
                )
            await callback.answer()
            return

        target = (
            ProviderStatus.RECHAZADO
            if callback_data.action == "reject"
            else ProviderStatus.SUSPENDIDO
        )
        await state.set_state(ProviderReasonForm.waiting_reason)
        await state.update_data(
            provider_id=prov.id,
            target_status=str(target),
            expected_from=str(expected_from),
            reactivated=False,
        )
        if callback.message is not None:
            await callback.message.answer(
                t("admin.reason.prompt_recommended", actor.language),
                reply_markup=skip_or_cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.callback_query(ProviderReasonForm.waiting_reason, ReasonCb.filter(F.action == "skip"))
    async def skip_provider_reason(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        _require_admin(actor)
        await _execute_provider_transition(
            callback.message, actor, state, db_session, bots, reason=None
        )
        await callback.answer()

    @router.message(ProviderReasonForm.waiting_reason)
    async def receive_provider_reason(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        _require_admin(actor)
        reason = (message.text or "").strip()
        if len(reason) > _MAX_REASON_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, t("admin.reason.too_long", actor.language)
            )
            return
        await _execute_provider_transition(
            message, actor, state, db_session, bots, reason=reason or None
        )

    @router.callback_query(ProviderReasonForm.waiting_confirm, ProvCb.filter(F.action == "confirm"))
    async def confirm_provider_transition(
        callback: CallbackQuery,
        callback_data: ProvCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        if int(data.get("provider_id", 0)) != callback_data.id:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        await _execute_provider_transition(
            callback.message, actor, state, db_session, bots, reason=data.get("reason")
        )
        await callback.answer()

    async def _execute_provider_transition(
        msg: object,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
        *,
        reason: str | None,
    ) -> None:
        data = await state.get_data()
        provider_id = int(data["provider_id"])
        target = ProviderStatus(str(data["target_status"]))
        expected_from = ProviderStatus(str(data["expected_from"]))
        reactivated = bool(data.get("reactivated", False))

        try:
            updated = await UserService(db_session).change_provider_status(
                provider_id=provider_id,
                target_status=target,
                actor_id=actor.user_id,
                actor_role=actor.role,
                reason=reason,
                expected_from_status=expected_from,
            )
        except AlreadyProcessedError as exc:
            await state.clear()
            if isinstance(msg, Message):
                await msg.answer(
                    t(
                        "admin.prov.already_processed",
                        actor.language,
                        status=t(f"status.{exc.current_state}", actor.language),
                    )
                )
            return

        # Commit antes de notificar (Decisión 9)
        await db_session.commit()
        await state.clear()

        provider_user = updated.user
        notif_markup: InlineKeyboardMarkup | None = None
        if target == ProviderStatus.APROBADO:
            target_actor = Actor(
                user_id=provider_user.id,
                telegram_id=provider_user.telegram_id,
                role=UserRole(provider_user.role),
                provider_status=ProviderStatus.APROBADO,
                language=provider_user.language,
                channel=BotChannel.PROVIDER,
            )
            await refresh_commands(bots[BotChannel.PROVIDER], target_actor)
            notif_markup = main_menu_keyboard(replace(target_actor))

        delivered = await NotificationService(bots).notify_provider_status_changed(
            provider_user=provider_user,
            new_status=target,
            reason=reason,
            reactivated=reactivated,
            reply_markup=notif_markup,
        )

        if isinstance(msg, Message):
            await msg.answer(
                t(
                    "admin.prov.status_updated",
                    actor.language,
                    company_name=updated.company_name,
                    status=t(f"status.{updated.status}", actor.language),
                )
            )
            if not delivered:
                await msg.answer(t("admin.notif_delivery_failed", actor.language))

    return router
