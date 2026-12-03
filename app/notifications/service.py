"""Servicio real de notificaciones multi-bot vía Telegram (NotificationService).

Trazabilidad: HU-02, HU-03, HU-04, HU-27, Fase 4.5 Decisión 6.
"""

import asyncio
from collections.abc import Mapping, Sequence
from typing import Protocol

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import OfferAdminCb, OfferCb, ProvCb, RequestCb
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.i18n import t
from app.core.logging import get_logger
from app.users.models import ProviderProfile, User

logger = get_logger(__name__)

_MAX_RETRIES = 2


class NotificationServiceProtocol(Protocol):
    """Contrato público para el envío de notificaciones de negocio por Telegram."""

    async def send_to_channel_chat(
        self,
        channel: BotChannel,
        telegram_id: int,
        text: str,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> bool: ...


class NotificationService:
    """Despacha notificaciones por el bot correspondiente al canal del destinatario."""

    def __init__(
        self,
        bots: Mapping[BotChannel, Bot],
        max_retries: int = _MAX_RETRIES,
    ) -> None:
        self._bots = dict(bots)
        self._max_retries = max_retries

    async def send_to_channel_chat(
        self,
        channel: BotChannel,
        telegram_id: int,
        text: str,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> bool:
        """Envía un mensaje por el bot de `channel`; retorna False si falla."""
        bot = self._bots[channel]
        for attempt in range(self._max_retries + 1):
            try:
                await bot.send_message(
                    chat_id=telegram_id,
                    text=text,
                    reply_markup=reply_markup,
                )
                return True
            except (TelegramForbiddenError, TelegramBadRequest) as exc:
                logger.warning(
                    "Notificación no entregada",
                    extra={
                        "event": "notification_failed",
                        "telegram_id": telegram_id,
                        "error_type": type(exc).__name__,
                    },
                )
                return False
            except TelegramRetryAfter as exc:
                if attempt >= self._max_retries:
                    logger.warning(
                        "Notificación excedió reintentos por rate limit",
                        extra={
                            "event": "notification_failed",
                            "telegram_id": telegram_id,
                            "error_type": type(exc).__name__,
                        },
                    )
                    return False
                await asyncio.sleep(min(float(exc.retry_after), 5.0))
            except (TelegramNetworkError, TelegramServerError) as exc:
                if attempt >= self._max_retries:
                    logger.warning(
                        "Notificación falló tras reintentos transitorios",
                        extra={
                            "event": "notification_failed",
                            "telegram_id": telegram_id,
                            "error_type": type(exc).__name__,
                        },
                    )
                    return False
                await asyncio.sleep(0.1 * (attempt + 1))
        return False

    async def send_to_user(
        self,
        user: User,
        text: str,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> bool:
        """Envía un mensaje por el bot correspondiente a `user.channel`."""
        return await self.send_to_channel_chat(
            channel=BotChannel(user.channel),
            telegram_id=user.telegram_id,
            text=text,
            reply_markup=reply_markup,
        )

    async def notify_admins_new_provider(
        self,
        admins: Sequence[User],
        provider: ProviderProfile,
    ) -> tuple[int, int]:
        """Notifica a los admins activos por el bot `admin` sobre un prestador pendiente."""
        delivered = 0
        failed = 0
        for admin in admins:
            lang = admin.language
            text = t(
                "notif.admin.new_provider",
                lang,
                company_name=provider.company_name,
            )
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text=t("admin.btn.view", lang),
                            callback_data=ProvCb(
                                action="detail",
                                id=provider.id,
                            ).pack(),
                        ),
                        InlineKeyboardButton(
                            text=t("admin.btn.approve", lang),
                            callback_data=ProvCb(
                                action="approve",
                                id=provider.id,
                            ).pack(),
                        ),
                        InlineKeyboardButton(
                            text=t("admin.btn.reject", lang),
                            callback_data=ProvCb(
                                action="reject",
                                id=provider.id,
                            ).pack(),
                        ),
                    ]
                ]
            )
            if await self.send_to_channel_chat(
                BotChannel.ADMIN, admin.telegram_id, text, reply_markup=keyboard
            ):
                delivered += 1
            else:
                failed += 1
        return delivered, failed

    async def notify_provider_status_changed(
        self,
        *,
        provider_user: User,
        new_status: ProviderStatus,
        reason: str | None = None,
        reactivated: bool = False,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> bool:
        """Notifica al prestador por el bot `provider` en su idioma."""
        lang = provider_user.language
        if new_status == ProviderStatus.APROBADO and reactivated:
            text = t("notif.provider.reactivated", lang)
        elif new_status == ProviderStatus.APROBADO:
            text = t("notif.provider.approved", lang)
        elif new_status == ProviderStatus.RECHAZADO:
            if reason:
                text = t("notif.provider.rejected_reason", lang, reason=reason)
            else:
                text = t("notif.provider.rejected", lang)
        elif new_status == ProviderStatus.SUSPENDIDO:
            if reason:
                text = t("notif.provider.suspended_reason", lang, reason=reason)
            else:
                text = t("notif.provider.suspended", lang)
        else:
            return True

        return await self.send_to_channel_chat(
            BotChannel.PROVIDER,
            provider_user.telegram_id,
            text,
            reply_markup=reply_markup,
        )

    async def notify_user_role_changed(
        self,
        *,
        target_user: User,
        new_role: UserRole,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> bool:
        """Notifica al usuario por el bot del canal afectado en su idioma."""
        lang = target_user.language
        role_label = t(f"role.name.{new_role}", lang)
        text = t("notif.user.role_changed", lang, role=role_label)
        return await self.send_to_channel_chat(
            BotChannel(target_user.channel),
            target_user.telegram_id,
            text,
            reply_markup=reply_markup,
        )

    async def notify_admins_offer_pending(
        self,
        admins: Sequence[User],
        *,
        offer_id: int,
        name: str,
        company: str,
        is_edit: bool,
    ) -> tuple[int, int]:
        """Avisa a los admins de una oferta o edición pendiente con botones de acción."""
        delivered = 0
        failed = 0
        key = "notif.admin.new_version" if is_edit else "notif.admin.new_offer"
        for admin in admins:
            lang = admin.language
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text=t("admin.btn.view", lang),
                            callback_data=OfferAdminCb(action="detail", id=offer_id).pack(),
                        ),
                        InlineKeyboardButton(
                            text=t("admin.btn.approve", lang),
                            callback_data=OfferAdminCb(action="approve", id=offer_id).pack(),
                        ),
                        InlineKeyboardButton(
                            text=t("admin.btn.reject", lang),
                            callback_data=OfferAdminCb(action="reject", id=offer_id).pack(),
                        ),
                    ]
                ]
            )
            sent = await self.send_to_channel_chat(
                BotChannel.ADMIN,
                admin.telegram_id,
                t(key, lang, name=name, company=company),
                reply_markup=keyboard,
            )
            if sent:
                delivered += 1
            else:
                failed += 1
        return delivered, failed

    async def notify_admins_duplicate(
        self,
        admins: Sequence[User],
        *,
        name: str,
        offer_type: str,
        municipality: str,
    ) -> int:
        """Alerta de posible duplicado entre prestadores (RF-016, AC-013)."""
        delivered = 0
        for admin in admins:
            lang = admin.language
            text = t(
                "notif.admin.duplicate",
                lang,
                name=name,
                type=t(f"offer_type.{offer_type}", lang),
                municipality=municipality,
            )
            if await self.send_to_channel_chat(BotChannel.ADMIN, admin.telegram_id, text):
                delivered += 1
        return delivered

    async def notify_provider_offer_status(
        self,
        *,
        provider_user: User,
        offer_id: int,
        name: str,
        new_status: str,
        reason: str | None = None,
        version_event: str | None = None,
    ) -> bool:
        """Avisa al prestador del cambio de estado de su oferta o de una edición."""
        lang = provider_user.language
        if version_event == "approved":
            text = t("notif.provider.version_approved", lang, name=name)
        elif version_event == "rejected":
            text = t("notif.provider.version_rejected", lang, name=name, reason=reason or "-")
        else:
            status_label = t(f"status.{new_status}", lang).lower()
            if reason:
                text = t(
                    "notif.provider.offer_status_reason",
                    lang,
                    name=name,
                    status=status_label,
                    reason=reason,
                )
            else:
                text = t("notif.provider.offer_status", lang, name=name, status=status_label)
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("notif.provider.view_offer", lang),
                        callback_data=OfferCb(action="detail", id=offer_id).pack(),
                    )
                ]
            ]
        )
        return await self.send_to_channel_chat(
            BotChannel.PROVIDER, provider_user.telegram_id, text, reply_markup=keyboard
        )

    async def notify_provider_new_request(
        self,
        *,
        provider_telegram_id: int,
        provider_language: str | None,
        offer_name: str,
        visitor_name: str,
        message: str,
        visitor_username: str | None,
        request_id: int,
    ) -> bool:
        """Avisa al prestador de una nueva solicitud (@usuario solo si fue autorizado)."""
        username_line = (
            t("notif.provider.username_line", provider_language, username=visitor_username)
            if visitor_username
            else ""
        )
        text = t(
            "notif.provider.new_request",
            provider_language,
            offer=offer_name,
            visitor=visitor_name,
            message=message,
            username_line=username_line,
        )
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("notif.provider.view_requests", provider_language),
                        callback_data=RequestCb(action="detail", id=request_id).pack(),
                    )
                ]
            ]
        )
        return await self.send_to_channel_chat(
            BotChannel.PROVIDER, provider_telegram_id, text, reply_markup=keyboard
        )

    async def notify_visitor_response(
        self,
        *,
        visitor_telegram_id: int,
        visitor_language: str | None,
        company: str,
        offer_name: str,
        response: str,
    ) -> bool:
        """Entrega la respuesta del prestador al visitante por el bot visitante."""
        text = t(
            "notif.visitor.response",
            visitor_language,
            company=company,
            offer=offer_name,
            response=response,
        )
        return await self.send_to_channel_chat(
            BotChannel.VISITOR, visitor_telegram_id, text
        )
