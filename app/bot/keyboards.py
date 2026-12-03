"""Teclados inline reutilizables por canal, rol, idioma y cancelación."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from app.bot.callbacks import AdminNavCb, OfferAdminCb, ReasonCb
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.i18n import t
from app.miniapp.links import has_panel, panel_url
from app.users.auth import Actor


def language_keyboard() -> InlineKeyboardMarkup:
    """Selector bilingüe de idioma (HU-16)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("lang.btn.es", "es"),
                    callback_data="lang:es",
                ),
                InlineKeyboardButton(
                    text=t("lang.btn.en", "en"),
                    callback_data="lang:en",
                ),
            ]
        ]
    )


def panel_button(url: str, language: str | None) -> InlineKeyboardButton:
    """Botón que abre la Mini App (panel visual) dentro de Telegram."""
    return InlineKeyboardButton(text=t("menu.btn.panel", language), web_app=WebAppInfo(url=url))


def cancel_keyboard(language: str | None) -> InlineKeyboardMarkup:
    """Botón reutilizable de cancelación para formularios (RNF-010)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("menu.btn.cancel", language),
                    callback_data="action:cancel",
                )
            ]
        ]
    )


def main_menu_keyboard(actor: Actor) -> InlineKeyboardMarkup:
    """Menú principal según el canal, rol y estado del actor en su idioma."""
    lang = actor.language
    rows: list[list[InlineKeyboardButton]] = []

    if actor.channel == BotChannel.ADMIN and actor.role == UserRole.ADMIN:
        rows.extend(
            [
                [
                    InlineKeyboardButton(
                        text=t("admin.btn.municipalities", lang),
                        callback_data=AdminNavCb(section="mun").pack(),
                    ),
                    InlineKeyboardButton(
                        text=t("admin.btn.categories", lang),
                        callback_data=AdminNavCb(section="cat").pack(),
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text=t("admin.btn.providers", lang),
                        callback_data=AdminNavCb(section="prov").pack(),
                    ),
                    InlineKeyboardButton(
                        text=t("admin.btn.users_roles", lang),
                        callback_data=AdminNavCb(section="usr", action="start").pack(),
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text=t("admin.btn.offers", lang),
                        callback_data=OfferAdminCb(action="list", status="pending").pack(),
                    )
                ],
                [
                    InlineKeyboardButton(
                        text=t("menu.btn.reports", lang),
                        callback_data="menu:reports",
                    ),
                    InlineKeyboardButton(
                        text=t("menu.btn.audit", lang),
                        callback_data="menu:audit",
                    ),
                ],
            ]
        )
    elif actor.channel == BotChannel.PROVIDER:
        if actor.role == UserRole.VISITANTE:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=t("menu.btn.register", lang),
                        callback_data="menu:register",
                    )
                ]
            )
        elif (
            actor.role == UserRole.PRESTADOR
            and actor.provider_status == ProviderStatus.APROBADO
        ):
            rows.append(
                [
                    InlineKeyboardButton(
                        text=t("menu.btn.create_offer", lang),
                        callback_data="menu:create_offer",
                    ),
                    InlineKeyboardButton(
                        text=t("menu.btn.my_offers", lang),
                        callback_data="menu:edit_offer",
                    ),
                ]
            )
            rows.append(
                [
                    InlineKeyboardButton(
                        text=t("menu.btn.requests", lang),
                        callback_data="menu:requests",
                    )
                ]
            )
    elif actor.channel == BotChannel.VISITOR:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("menu.btn.search", lang),
                    callback_data="menu:search",
                ),
                InlineKeyboardButton(
                    text=t("menu.btn.events", lang),
                    callback_data="menu:events",
                ),
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("menu.btn.municipalities", lang),
                    callback_data="menu:municipalities",
                )
            ]
        )

    url = panel_url(actor.channel)
    if url and has_panel(actor):
        rows.append([panel_button(url, lang)])

    rows.append(
        [
            InlineKeyboardButton(
                text=t("menu.btn.language", lang),
                callback_data="menu:language",
            ),
            InlineKeyboardButton(
                text=t("menu.btn.help", lang),
                callback_data="menu:help",
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def skip_or_cancel_keyboard(language: str | None) -> InlineKeyboardMarkup:
    """Botones Omitir y Cancelar para pasos opcionales."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("admin.btn.skip", language),
                    callback_data=ReasonCb(action="skip").pack(),
                ),
                InlineKeyboardButton(
                    text=t("menu.btn.cancel", language),
                    callback_data="action:cancel",
                ),
            ]
        ]
    )


def confirm_cancel_keyboard(language: str | None, confirm_cb: str) -> InlineKeyboardMarkup:
    """Botones Confirmar y Cancelar para acciones críticas."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("admin.btn.confirm", language),
                    callback_data=confirm_cb,
                ),
                InlineKeyboardButton(
                    text=t("menu.btn.cancel", language),
                    callback_data="action:cancel",
                ),
            ]
        ]
    )
