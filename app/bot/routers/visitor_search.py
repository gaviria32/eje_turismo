"""Visitante: búsqueda guiada, eventos y detalle de ofertas (Fase 7).

Trazabilidad: RF-008, RF-009, RF-010, HU-17, HU-18, HU-29, BR-004, AC-005, AC-006, C2, C4.
"""

import contextlib
from collections.abc import Mapping
from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import RequestCb, SearchCb, TownCb
from app.bot.helpers import handle_invalid_form_input
from app.bot.offer_form import maps_link
from app.bot.photos import send_offer_album
from app.bot.render import (
    render_visitor_detail,
    search_results_keyboard,
    total_pages,
)
from app.bot.routers.helpers_ui import callback_message
from app.bot.states.visitor import SearchForm
from app.core.enums import BotChannel, OfferType, TaxonomyStatus, UserRole
from app.core.i18n import t
from app.offers.queries import OfferQueryService
from app.offers.service import build_visible_offers_query, resolve_localized_text
from app.offers.taxonomy.models import Municipality
from app.offers.taxonomy.service import TaxonomyService
from app.offers.views import record_offer_view
from app.users.auth import Actor, AuthorizationService

PAGE_SIZE = 5
MAX_KEYWORD = 100
_TYPES: tuple[OfferType, ...] = tuple(OfferType)


def _btn(text: str, cb: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb)


def _cancel(lang: str | None) -> list[InlineKeyboardButton]:
    return [_btn(t("menu.btn.cancel", lang), "action:cancel")]


def _require_visitor(actor: Actor) -> None:
    AuthorizationService.require_role(actor, (UserRole.VISITANTE,))


def create_visitor_search_router() -> Router:
    """Router de búsqueda del visitante (canal `visitor`)."""
    router = Router(name="visitor_search")

    # ------------------------------------------------------------------ inicio
    async def _ask_municipality(
        target: Message, actor: Actor, state: FSMContext, session: AsyncSession
    ) -> None:
        lang = actor.language
        municipalities = await TaxonomyService(session).list_active_municipalities()
        await state.clear()
        if not municipalities:
            await target.answer(t("search.no_municipalities", lang))
            return
        await state.set_state(SearchForm.keyword)
        await state.update_data(filters={}, step="mun")
        rows = [[_btn(t("search.any_municipality", lang), SearchCb(action="mun", value=0).pack())]]
        for municipality in municipalities:
            rows.append(
                [_btn(municipality.name, SearchCb(action="mun", value=municipality.id).pack())]
            )
        rows.append(_cancel(lang))
        await target.answer(
            t("search.ask_municipality", lang),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.message(Command("buscar"))
    async def cmd_search(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_visitor(actor)
        await _ask_municipality(message, actor, state, db_session)

    @router.callback_query(F.data == "menu:search")
    async def menu_search(
        callback: CallbackQuery, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        if target is not None:
            await _ask_municipality(target, actor, state, db_session)
        await callback.answer()

    @router.callback_query(SearchCb.filter(F.action == "new"))
    async def cb_new(
        callback: CallbackQuery, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        if target is not None:
            await _ask_municipality(target, actor, state, db_session)
        await callback.answer()

    # ------------------------------------------------------------------ pasos
    @router.callback_query(SearchCb.filter(F.action == "mun"))
    async def cb_municipality(
        callback: CallbackQuery,
        callback_data: SearchCb,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        data = await state.get_data()
        if target is None or data.get("step") != "mun":
            await callback.answer()
            return
        filters: dict[str, Any] = {"municipality_id": callback_data.value or None}
        await state.update_data(filters=filters, step="type")
        lang = actor.language
        rows = [[_btn(t("search.any_type", lang), SearchCb(action="type", value=0).pack())]]
        for index, offer_type in enumerate(_TYPES, start=1):
            rows.append(
                [
                    _btn(
                        t(f"offer_type.{offer_type}", lang),
                        SearchCb(action="type", value=index).pack(),
                    )
                ]
            )
        rows.append(_cancel(lang))
        await target.answer(
            t("search.ask_type", lang), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
        await callback.answer()

    @router.callback_query(SearchCb.filter(F.action == "type"))
    async def cb_type(
        callback: CallbackQuery,
        callback_data: SearchCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        data = await state.get_data()
        if target is None or data.get("step") != "type":
            await callback.answer()
            return
        filters = dict(data["filters"])
        lang = actor.language
        offer_type = _TYPES[callback_data.value - 1] if callback_data.value else None
        filters["offer_type"] = str(offer_type) if offer_type else None
        await state.update_data(filters=filters)
        categories = (
            await TaxonomyService(db_session).list_active_categories(offer_type)
            if offer_type
            else []
        )
        if not categories:
            await _ask_keyword(target, actor, state)
            await callback.answer()
            return
        await state.update_data(step="cat")
        rows = [[_btn(t("search.any_category", lang), SearchCb(action="cat", value=0).pack())]]
        for category in categories:
            rows.append([_btn(category.name, SearchCb(action="cat", value=category.id).pack())])
        rows.append(_cancel(lang))
        await target.answer(
            t("search.ask_category", lang),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
        await callback.answer()

    @router.callback_query(SearchCb.filter(F.action == "cat"))
    async def cb_category(
        callback: CallbackQuery,
        callback_data: SearchCb,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        data = await state.get_data()
        if target is None or data.get("step") != "cat":
            await callback.answer()
            return
        filters = dict(data["filters"])
        filters["category_id"] = callback_data.value or None
        await state.update_data(filters=filters)
        await _ask_keyword(target, actor, state)
        await callback.answer()

    async def _ask_keyword(target: Message, actor: Actor, state: FSMContext) -> None:
        lang = actor.language
        await state.update_data(step="kw")
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [_btn(t("offer.skip", lang), SearchCb(action="skip").pack())],
                _cancel(lang),
            ]
        )
        await target.answer(t("search.ask_keyword", lang), reply_markup=keyboard)

    @router.message(SearchForm.keyword, F.text)
    async def on_keyword(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_visitor(actor)
        data = await state.get_data()
        lang = actor.language
        if data.get("step") != "kw":
            await handle_invalid_form_input(message, lang, t("offer.err.empty", lang))
            return
        keyword = (message.text or "").strip()
        if not keyword:
            await handle_invalid_form_input(message, lang, t("offer.err.empty", lang))
            return
        if len(keyword) > MAX_KEYWORD:
            await handle_invalid_form_input(
                message, lang, t("offer.err.too_long", lang, max_len=MAX_KEYWORD)
            )
            return
        filters = dict(data["filters"])
        filters["keyword"] = keyword
        await state.update_data(filters=filters)
        await _show_results(message, actor, state, db_session, 1)

    @router.callback_query(SearchCb.filter(F.action == "skip"))
    async def cb_skip(
        callback: CallbackQuery, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        data = await state.get_data()
        if target is not None and data.get("step") == "kw":
            await _show_results(target, actor, state, db_session, 1)
        await callback.answer()

    # ------------------------------------------------------------------ eventos
    async def _start_events(
        target: Message, actor: Actor, state: FSMContext, session: AsyncSession
    ) -> None:
        await state.clear()
        await state.set_state(SearchForm.browsing)
        await state.update_data(filters={"events_only": True}, step="results")
        await _show_results(target, actor, state, session, 1)

    @router.message(Command("eventos"))
    async def cmd_events(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_visitor(actor)
        await _start_events(message, actor, state, db_session)

    @router.callback_query(F.data == "menu:events")
    async def menu_events(
        callback: CallbackQuery, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        if target is not None:
            await _start_events(target, actor, state, db_session)
        await callback.answer()

    # ------------------------------------------------------------------ resultados
    async def _show_results(
        target: Message,
        actor: Actor,
        state: FSMContext,
        session: AsyncSession,
        page: int,
    ) -> None:
        lang = actor.language
        data = await state.get_data()
        filters: dict[str, Any] = dict(data.get("filters") or {})
        offer_type = OfferType(filters["offer_type"]) if filters.get("offer_type") else None
        events_only = bool(filters.get("events_only"))
        items, total = await OfferQueryService(session).search_visible(
            municipality_id=filters.get("municipality_id"),
            category_id=filters.get("category_id"),
            offer_type=offer_type,
            keyword=filters.get("keyword"),
            events_only=events_only,
            page=page,
            page_size=PAGE_SIZE,
            language=lang or "es",
        )
        await state.set_state(SearchForm.browsing)
        await state.update_data(step="results")
        if not items:
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[[_btn(t("search.btn.new", lang), SearchCb(action="new").pack())]]
            )
            await target.answer(t("search.empty", lang), reply_markup=keyboard)
            return
        pages = total_pages(total, PAGE_SIZE)
        title_key = "search.events_title" if events_only else "search.results_title"
        await target.answer(
            t(title_key, lang, total=total, page=page, total_pages=pages),
            reply_markup=search_results_keyboard(items, page, pages, lang),
        )

    # ------------------------------------------------------------------ municipios
    async def _show_towns(target: Message, actor: Actor, session: AsyncSession) -> None:
        lang = actor.language
        towns = await TaxonomyService(session).list_active_municipalities()
        if not towns:
            await target.answer(t("search.no_municipalities", lang))
            return
        rows = [[_btn(town.name, TownCb(action="view", id=town.id).pack())] for town in towns]
        await target.answer(
            t("town.list_title", lang), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )

    @router.message(Command("municipios"))
    async def cmd_towns(message: Message, actor: Actor, db_session: AsyncSession) -> None:
        _require_visitor(actor)
        await _show_towns(message, actor, db_session)

    @router.callback_query(F.data == "menu:municipalities")
    async def menu_towns(callback: CallbackQuery, actor: Actor, db_session: AsyncSession) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        if target is not None:
            await _show_towns(target, actor, db_session)
        await callback.answer()

    @router.callback_query(TownCb.filter(F.action == "list"))
    async def cb_towns(callback: CallbackQuery, actor: Actor, db_session: AsyncSession) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        if target is not None:
            await _show_towns(target, actor, db_session)
        await callback.answer()

    @router.callback_query(TownCb.filter(F.action == "view"))
    async def cb_town(
        callback: CallbackQuery,
        callback_data: TownCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        """Ficha del municipio: descripción (zonas y destinos) y ofertas por tipo."""
        _require_visitor(actor)
        target = callback_message(callback)
        if target is None:
            await callback.answer()
            return
        lang = actor.language
        town = await db_session.get(Municipality, callback_data.id)
        if town is None or town.status != TaxonomyStatus.ACTIVO:
            await target.answer(t("town.unavailable", lang))
            await callback.answer()
            return
        visible = build_visible_offers_query(municipality_id=town.id).subquery()
        counts = {
            str(kind): total if isinstance(total, int) else 0
            for kind, total in (
                await db_session.execute(
                    select(visible.c.offer_type, func.count()).group_by(visible.c.offer_type)
                )
            ).all()
        }
        total = sum(counts.values())
        rows = [
            [
                _btn(
                    t(
                        "town.btn.type",
                        lang,
                        type=t(f"offer_type.{offer_type}", lang),
                        count=counts[str(offer_type)],
                    ),
                    TownCb(action="offers", id=town.id, kind=str(offer_type)).pack(),
                )
            ]
            for offer_type in _TYPES
            if counts.get(str(offer_type))
        ]
        if total:
            rows.append(
                [
                    _btn(
                        t("town.btn.all", lang, count=total),
                        TownCb(action="offers", id=town.id).pack(),
                    )
                ]
            )
        rows.append([_btn(t("town.btn.back", lang), TownCb(action="list").pack())])
        await target.answer(
            t(
                "town.detail",
                lang,
                name=town.name,
                description=(town.description or "").strip() or t("town.no_description", lang),
                total=total,
            ),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
        await callback.answer()

    @router.callback_query(TownCb.filter(F.action == "offers"))
    async def cb_town_offers(
        callback: CallbackQuery,
        callback_data: TownCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        """Lista de ofertas del municipio (todas o de un tipo), con la paginación de siempre."""
        _require_visitor(actor)
        target = callback_message(callback)
        if target is None:
            await callback.answer()
            return
        kind = callback_data.kind if callback_data.kind in {str(x) for x in _TYPES} else None
        await state.clear()
        await state.set_state(SearchForm.browsing)
        await state.update_data(
            filters={"municipality_id": callback_data.id, "offer_type": kind}, step="results"
        )
        await _show_results(target, actor, state, db_session, 1)
        await callback.answer()

    @router.callback_query(SearchCb.filter(F.action == "page"))
    async def cb_page(
        callback: CallbackQuery,
        callback_data: SearchCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        data = await state.get_data()
        if target is None:
            await callback.answer()
            return
        if "filters" not in data:
            await _ask_municipality(target, actor, state, db_session)
        else:
            await _show_results(target, actor, state, db_session, callback_data.page)
        await callback.answer()

    @router.callback_query(SearchCb.filter(F.action == "detail"))
    async def cb_detail(
        callback: CallbackQuery,
        callback_data: SearchCb,
        actor: Actor,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot] | None = None,
    ) -> None:
        _require_visitor(actor)
        target = callback_message(callback)
        if target is None:
            await callback.answer()
            return
        lang = actor.language
        detail = await OfferQueryService(db_session).get_visible_detail(callback_data.value)
        if detail is None:
            await target.answer(t("search.detail_unavailable", lang))
            await callback.answer()
            return
        await record_offer_view(db_session, detail.offer.id, actor.user_id)
        version = detail.published_version or detail.latest_version
        await send_offer_album(
            target, version.photos, channel=actor.channel, bots=bots, language=lang
        )
        if version.latitude is not None and version.longitude is not None:
            # Pin de ubicación de Telegram: se abre en el mapa de la propia app.
            name, _ = resolve_localized_text(version, lang or "es")
            with contextlib.suppress(TelegramAPIError):
                await target.answer_venue(
                    latitude=version.latitude,
                    longitude=version.longitude,
                    title=name[:64],
                    address=detail.municipality_name or "",
                )
        rows = [
            [
                _btn(
                    t("search.btn.request", lang),
                    RequestCb(action="new", id=detail.offer.id).pack(),
                ),
                _btn(
                    t("search.btn.reserve", lang),
                    RequestCb(action="reserve", id=detail.offer.id).pack(),
                ),
            ]
        ]
        link = maps_link(version.latitude, version.longitude, version.map_url)
        if link:
            rows.append([InlineKeyboardButton(text=t("search.btn.map", lang), url=link)])
        rows.append(
            [
                _btn(
                    t("search.btn.back_results", lang),
                    SearchCb(action="page", page=callback_data.page).pack(),
                )
            ]
        )
        await target.answer(
            render_visitor_detail(detail, lang),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
        await callback.answer()

    return router
