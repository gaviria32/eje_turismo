"""Renderizado de texto y álbumes de fotos para ofertas, resúmenes y paginación."""

from collections.abc import Sequence
from datetime import date
from math import ceil
from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from app.bot.callbacks import OfferAdminCb, OfferCb, SearchCb
from app.bot.offer_form import maps_link
from app.core.enums import OfferStatus
from app.core.i18n import t
from app.offers.models import OfferVersion
from app.offers.queries import OfferDetail, OfferListItem
from app.offers.service import resolve_localized_text

MAX_TEXT = 3800


def total_pages(total: int, page_size: int) -> int:
    """Número de páginas (mínimo 1)."""
    return max(1, ceil(total / page_size))


def clip(text: str, limit: int = MAX_TEXT) -> str:
    """Recorta un texto al límite de mensaje de Telegram."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def reservation_summary(
    request_type: str,
    reservation_date: date | None,
    party_size: int | None,
    lang: str | None,
) -> str:
    """Línea «🗓 Interés en reservar · Fecha · Personas» (vacía si es solo información)."""
    if request_type != "reserva":
        return ""
    parts = [t("req.kind.reserva", lang)]
    if reservation_date is not None:
        parts.append(t("req.kind.date", lang, date=reservation_date.strftime("%d/%m/%Y")))
    if party_size is not None:
        parts.append(t("req.kind.party", lang, count=party_size))
    if len(parts) == 1:
        parts.append(t("req.kind.unspecified", lang))
    return " · ".join(parts)


def _line(label_key: str, value: object, lang: str | None) -> str:
    return f"{t(label_key, lang)}: {value}"


def render_version_lines(
    version: OfferVersion,
    lang: str | None,
    *,
    localized: bool,
) -> list[str]:
    """Campos de contenido de una versión (con idioma localizado para visitantes)."""
    if localized:
        name, description = resolve_localized_text(version, lang or "es")
    else:
        name, description = version.name, version.description
    lines = [
        _line("offer.summary.name", name, lang),
        _line("offer.summary.description", description, lang),
        _line("offer.summary.contact", version.contact, lang),
    ]
    link = maps_link(version.latitude, version.longitude, version.map_url)
    if link:
        lines.append(_line("offer.summary.map", link, lang))
    if version.start_date:
        lines.append(_line("offer.summary.start_date", version.start_date.isoformat(), lang))
    if version.end_date:
        lines.append(_line("offer.summary.end_date", version.end_date.isoformat(), lang))
    if version.duration:
        lines.append(_line("offer.summary.duration", version.duration, lang))
    if version.meeting_point:
        lines.append(_line("offer.summary.meeting_point", version.meeting_point, lang))
    if version.schedule:
        lines.append(_line("offer.summary.schedule", version.schedule, lang))
    if not localized:
        if version.name_en:
            lines.append(_line("offer.summary.name_en", version.name_en, lang))
        if version.description_en:
            lines.append(_line("offer.summary.description_en", version.description_en, lang))
    lines.append(_line("offer.summary.photos", len(version.photos), lang))
    return lines


def status_label(detail: OfferDetail, lang: str | None) -> str:
    """Estado legible de la oferta, indicando «En revisión» si hay edición pendiente."""
    label = t(f"status.{detail.offer.status}", lang)
    if detail.offer.status == OfferStatus.APROBADA and detail.pending_version is not None:
        label = f"{label} · {t('status.in_review', lang)}"
    return label


def render_offer_detail(
    detail: OfferDetail,
    lang: str | None,
    *,
    rejection_reason: str | None = None,
    show_provider: bool = False,
    show_pending: bool = False,
) -> str:
    """Texto de detalle para prestador/admin (contenido íntegro y estado)."""
    version = detail.pending_version if show_pending and detail.pending_version else (
        detail.display_version
    )
    lines = [
        _line("offer.summary.type", t(f"offer_type.{detail.offer.offer_type}", lang), lang),
        _line("offer.summary.municipality", detail.municipality_name, lang),
        _line(
            "offer.summary.category",
            detail.category_name or t("offer.summary.none", lang),
            lang,
        ),
        _line("offer.summary.status", status_label(detail, lang), lang),
    ]
    if show_provider:
        lines.append(_line("offer.summary.provider", detail.provider_company, lang))
    if detail.offer.is_possible_duplicate:
        lines.append(t("aof.possible_duplicate", lang))
    lines.extend(render_version_lines(version, lang, localized=False))
    if rejection_reason and detail.offer.status == OfferStatus.RECHAZADA:
        lines.append(_line("offer.summary.rejection", rejection_reason, lang))
    return clip("\n".join(lines))


def render_visitor_detail(detail: OfferDetail, lang: str | None) -> str:
    """Texto de detalle para visitantes: versión publicada en su idioma con respaldo a es."""
    version = detail.published_version or detail.latest_version
    lines = [
        _line("offer.summary.type", t(f"offer_type.{detail.offer.offer_type}", lang), lang),
        _line("offer.summary.municipality", detail.municipality_name, lang),
    ]
    if detail.category_name:
        lines.append(_line("offer.summary.category", detail.category_name, lang))
    lines.append(_line("offer.summary.provider", detail.provider_company, lang))
    lines.extend(render_version_lines(version, lang, localized=True))
    return clip("\n".join(lines))


def render_form_summary(
    values: dict[str, Any],
    photos: Sequence[object],
    lang: str | None,
    *,
    offer_type: str | None,
    municipality: str | None,
    category: str | None,
) -> str:
    """Resumen previo a la confirmación del formulario de ofertas."""
    none = t("offer.summary.none", lang)
    lines: list[str] = []
    if offer_type:
        lines.append(_line("offer.summary.type", t(f"offer_type.{offer_type}", lang), lang))
    if municipality:
        lines.append(_line("offer.summary.municipality", municipality, lang))
    if category is not None or offer_type:
        lines.append(_line("offer.summary.category", category or none, lang))
    for key in ("name", "description", "contact"):
        lines.append(_line(f"offer.summary.{key}", values.get(key) or none, lang))
    link = maps_link(values.get("latitude"), values.get("longitude"), values.get("map_url"))
    lines.append(_line("offer.summary.map", link or none, lang))
    for key in (
        "start_date",
        "end_date",
        "duration",
        "meeting_point",
        "schedule",
        "name_en",
        "description_en",
    ):
        if values.get(key):
            lines.append(_line(f"offer.summary.{key}", values[key], lang))
    lines.append(_line("offer.summary.photos", len(photos), lang))
    return clip("\n".join(lines), 3000)


def pager_row(
    page: int,
    pages: int,
    lang: str | None,
    make_cb: Any,
) -> list[InlineKeyboardButton]:
    """Fila Anterior/Siguiente; `make_cb(page)` construye el callback_data."""
    row: list[InlineKeyboardButton] = []
    if page > 1:
        row.append(
            InlineKeyboardButton(text=t("admin.btn.prev", lang), callback_data=make_cb(page - 1))
        )
    if page < pages:
        row.append(
            InlineKeyboardButton(text=t("admin.btn.next", lang), callback_data=make_cb(page + 1))
        )
    return row


def provider_offers_keyboard(
    items: Sequence[OfferListItem],
    page: int,
    pages: int,
    lang: str | None,
) -> InlineKeyboardMarkup:
    """Lista paginada de ofertas propias."""
    rows = [
        [
            InlineKeyboardButton(
                text=_item_label(item, lang),
                callback_data=OfferCb(action="detail", id=item.offer.id, page=page).pack(),
            )
        ]
        for item in items
    ]
    nav = pager_row(page, pages, lang, lambda p: OfferCb(action="list", page=p).pack())
    if nav:
        rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _item_label(item: OfferListItem, lang: str | None) -> str:
    label = f"{item.name[:40]} ({t(f'status.{item.offer.status}', lang)})"
    if item.has_pending_version:
        label = f"{label} · {t('status.in_review', lang)}"
    return label


def admin_offers_keyboard(
    items: Sequence[OfferListItem],
    status_filter: str,
    page: int,
    pages: int,
    lang: str | None,
) -> InlineKeyboardMarkup:
    """Lista paginada de ofertas para el administrador con filtros."""
    filters = [
        InlineKeyboardButton(
            text=t(f"aof.filter.{name}", lang),
            callback_data=OfferAdminCb(action="list", status=name).pack(),
        )
        for name in ("pending", "approved", "rejected", "suspended", "all")
    ]
    rows: list[list[InlineKeyboardButton]] = [filters[:3], filters[3:]]
    for item in items:
        label = f"{item.name[:30]} · {item.provider_company[:20]}"
        if item.has_pending_version:
            label = f"{label} · {t('status.in_review', lang)}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=OfferAdminCb(
                        action="detail", id=item.offer.id, status=status_filter, page=page
                    ).pack(),
                )
            ]
        )
    nav = pager_row(
        page,
        pages,
        lang,
        lambda p: OfferAdminCb(action="list", status=status_filter, page=p).pack(),
    )
    if nav:
        rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def search_results_keyboard(
    items: Sequence[OfferListItem],
    page: int,
    pages: int,
    lang: str | None,
) -> InlineKeyboardMarkup:
    """Resultados de búsqueda del visitante (5 por página)."""
    rows = [
        [
            InlineKeyboardButton(
                text=item.name[:60],
                callback_data=SearchCb(action="detail", value=item.offer.id, page=page).pack(),
            )
        ]
        for item in items
    ]
    nav = pager_row(page, pages, lang, lambda p: SearchCb(action="page", page=p).pack())
    if nav:
        rows.append(nav)
    rows.append(
        [
            InlineKeyboardButton(
                text=t("search.btn.new", lang),
                callback_data=SearchCb(action="new").pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
