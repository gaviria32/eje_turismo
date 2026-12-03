"""Handlers de administración para asignar y revocar roles por canal (HU-27, ADR-005)."""

import contextlib
from collections.abc import Mapping

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdminNavCb, ReasonCb, RoleCb
from app.bot.commands import refresh_commands
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import confirm_cancel_keyboard, main_menu_keyboard, skip_or_cancel_keyboard
from app.bot.states.admin import RoleForm
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.exceptions import DomainError, DomainValidationError, EntityNotFoundError
from app.core.i18n import t
from app.notifications.service import NotificationService
from app.users.auth import Actor, AuthorizationService
from app.users.models import User
from app.users.service import UserService

_MAX_REASON_LENGTH = 300


def _require_admin(actor: Actor) -> None:
    AuthorizationService.require_role(actor, (UserRole.ADMIN,))


def _channel_status_text(row: User | None, language: str | None) -> str:
    """Texto de estado de una persona en un canal (sin iniciar / rol / estado de prestador)."""
    if row is None:
        return t("admin.roles.not_started", language)
    label = t(f"role.name.{row.role}", language)
    if row.role == UserRole.PRESTADOR and row.provider_profile is not None:
        return f"{label} ({t(f'status.{row.provider_profile.status}', language)})"
    return label


def build_role_actions_keyboard(
    telegram_id: int,
    admin_row: User | None,
    provider_row: User | None,
    language: str | None,
) -> InlineKeyboardMarkup:
    """Botones aplicables según el estado de la persona en cada canal (decisión 7)."""
    rows: list[list[InlineKeyboardButton]] = []
    if provider_row is not None:
        if provider_row.role == UserRole.PRESTADOR:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=t("admin.roles.btn_revoke_provider", language),
                        callback_data=RoleCb(
                            action="pick",
                            user_id=telegram_id,
                            channel=str(BotChannel.PROVIDER),
                            role=str(UserRole.VISITANTE),
                        ).pack(),
                    )
                ]
            )
        else:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=t("admin.roles.btn_assign_provider", language),
                        callback_data=RoleCb(
                            action="pick",
                            user_id=telegram_id,
                            channel=str(BotChannel.PROVIDER),
                            role=str(UserRole.PRESTADOR),
                        ).pack(),
                    )
                ]
            )
    if admin_row is not None:
        if admin_row.role == UserRole.ADMIN:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=t("admin.roles.btn_revoke_admin", language),
                        callback_data=RoleCb(
                            action="pick",
                            user_id=telegram_id,
                            channel=str(BotChannel.ADMIN),
                            role=str(UserRole.VISITANTE),
                        ).pack(),
                    )
                ]
            )
        else:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=t("admin.roles.btn_assign_admin", language),
                        callback_data=RoleCb(
                            action="pick",
                            user_id=telegram_id,
                            channel=str(BotChannel.ADMIN),
                            role=str(UserRole.ADMIN),
                        ).pack(),
                    )
                ]
            )
    rows.append(
        [InlineKeyboardButton(text=t("menu.btn.cancel", language), callback_data="action:cancel")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def create_admin_roles_router() -> Router:
    """Crea el router de gestión de usuarios y roles por canal."""
    router = Router(name="admin_roles")

    @router.callback_query(AdminNavCb.filter(F.section == "usr"))
    async def start_role_management(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        await state.set_state(RoleForm.waiting_telegram_id)
        if callback.message is not None:
            await callback.message.answer(t("admin.roles.ask_telegram_id", actor.language))
        await callback.answer()

    @router.message(RoleForm.waiting_telegram_id)
    async def receive_target_telegram_id(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        raw = (message.text or "").strip()
        if not raw.isdigit() or int(raw) <= 0:
            await handle_invalid_form_input(
                message,
                actor.language,
                t("admin.roles.invalid_telegram_id", actor.language),
            )
            return

        target_tg_id = int(raw)
        summary = await UserService(db_session).get_user_channels_summary(target_tg_id)
        admin_row = summary[BotChannel.ADMIN]
        provider_row = summary[BotChannel.PROVIDER]
        if admin_row is None and provider_row is None:
            await state.clear()
            await message.answer(t("admin.roles.user_not_found", actor.language))
            return

        await state.set_state(RoleForm.waiting_role_choice)
        await state.update_data(target_telegram_id=target_tg_id)
        await message.answer(
            t(
                "admin.roles.channels_summary",
                actor.language,
                telegram_id=target_tg_id,
                admin_status=_channel_status_text(admin_row, actor.language),
                provider_status=_channel_status_text(provider_row, actor.language),
            ),
            reply_markup=build_role_actions_keyboard(
                target_tg_id, admin_row, provider_row, actor.language
            ),
        )

    @router.callback_query(RoleForm.waiting_role_choice, RoleCb.filter(F.action == "pick"))
    async def pick_role_action(
        callback: CallbackQuery,
        callback_data: RoleCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        if int(data.get("target_telegram_id", 0)) != callback_data.user_id:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return

        target_channel = BotChannel(callback_data.channel)
        new_role = UserRole(callback_data.role)
        target_user = await UserService(db_session).get_by_telegram_id(
            callback_data.user_id, channel=target_channel
        )
        if target_user is None:
            await state.clear()
            if callback.message is not None:
                key = (
                    "admin.roles.user_not_started_admin"
                    if target_channel == BotChannel.ADMIN
                    else "admin.roles.user_not_started_provider"
                )
                await callback.message.answer(t(key, actor.language))
            await callback.answer()
            return

        if target_user.role == new_role:
            await state.clear()
            if callback.message is not None:
                await callback.message.answer(t("admin.roles.same_role", actor.language))
            await callback.answer()
            return

        await state.update_data(
            target_channel=str(target_channel),
            target_public_name=target_user.public_name,
            new_role=str(new_role),
        )
        await state.set_state(RoleForm.waiting_reason)
        if callback.message is not None:
            await callback.message.answer(
                t("admin.reason.prompt", actor.language),
                reply_markup=skip_or_cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.callback_query(RoleForm.waiting_reason, ReasonCb.filter(F.action == "skip"))
    async def skip_role_reason(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        await state.update_data(reason=None)
        await _prompt_role_confirm(callback.message, actor, state)
        await callback.answer()

    @router.message(RoleForm.waiting_reason)
    async def receive_role_reason(
        message: Message,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        reason = (message.text or "").strip()
        if len(reason) > _MAX_REASON_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, t("admin.reason.too_long", actor.language)
            )
            return
        await state.update_data(reason=reason or None)
        await _prompt_role_confirm(message, actor, state)

    async def _prompt_role_confirm(
        msg: object,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        data = await state.get_data()
        await state.set_state(RoleForm.waiting_confirm)
        if isinstance(msg, Message):
            await msg.answer(
                t(
                    "admin.roles.confirm_change",
                    actor.language,
                    public_name=data["target_public_name"],
                    telegram_id=data["target_telegram_id"],
                    role=t(f"role.name.{data['new_role']}", actor.language),
                ),
                reply_markup=confirm_cancel_keyboard(
                    actor.language,
                    RoleCb(
                        action="confirm",
                        user_id=int(data["target_telegram_id"]),
                        channel=str(data["target_channel"]),
                        role=str(data["new_role"]),
                    ).pack(),
                ),
            )

    @router.callback_query(RoleForm.waiting_confirm, RoleCb.filter(F.action == "confirm"))
    async def confirm_role_change(
        callback: CallbackQuery,
        callback_data: RoleCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        if (
            int(data.get("target_telegram_id", 0)) != callback_data.user_id
            or str(data.get("target_channel")) != callback_data.channel
        ):
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return

        target_channel = BotChannel(str(data["target_channel"]))
        new_role = UserRole(str(data["new_role"]))
        reason: str | None = data.get("reason")
        user_service = UserService(db_session)

        try:
            updated_user, pending_profile = await user_service.assign_role_by_telegram_id(
                target_telegram_id=int(data["target_telegram_id"]),
                target_channel=target_channel,
                new_role=new_role,
                actor_id=actor.user_id,
                actor_role=actor.role,
                reason=reason,
            )
        except DomainValidationError as exc:
            await state.clear()
            key = "admin.roles.last_admin" if exc.code == "LAST_ADMIN" else "error.domain_generic"
            if callback.message is not None:
                await callback.message.answer(t(key, actor.language, detail=exc.message))
            await callback.answer()
            return
        except (DomainError, EntityNotFoundError) as exc:
            await state.clear()
            if exc.code == "SAME_ROLE":
                key = "admin.roles.same_role"
            elif exc.code == "USER_NOT_STARTED_ADMIN":
                key = "admin.roles.user_not_started_admin"
            elif exc.code == "USER_NOT_STARTED_PROVIDER":
                key = "admin.roles.user_not_started_provider"
            else:
                key = "admin.action_unavailable"
            if callback.message is not None:
                await callback.message.answer(t(key, actor.language))
            await callback.answer()
            return

        admins = await user_service.list_active_admins()
        # Commit antes de notificar (decisión 9 de la Fase 4)
        await db_session.commit()
        await state.clear()

        target_actor = Actor(
            user_id=updated_user.id,
            telegram_id=updated_user.telegram_id,
            role=new_role,
            provider_status=(
                ProviderStatus(pending_profile.status) if pending_profile is not None else None
            ),
            language=updated_user.language,
            channel=target_channel,
        )
        # El usuario pudo bloquear el bot: no debe revertir el cambio de rol.
        with contextlib.suppress(Exception):
            await refresh_commands(bots[target_channel], target_actor)

        notif_svc = NotificationService(bots)
        delivered = await notif_svc.notify_user_role_changed(
            target_user=updated_user,
            new_role=new_role,
            reply_markup=main_menu_keyboard(target_actor),
        )
        if pending_profile is not None:
            await notif_svc.notify_admins_new_provider(admins, pending_profile)

        if callback.message is not None:
            await callback.message.answer(
                t(
                    "admin.roles.updated",
                    actor.language,
                    role=t(f"role.name.{new_role}", actor.language),
                    public_name=updated_user.public_name,
                )
            )
            if not delivered:
                await callback.message.answer(t("admin.notif_delivery_failed", actor.language))
        await callback.answer()

    return router
