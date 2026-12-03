"""Handlers de administración para municipios y categorías (RF-001, HU-01)."""

from math import ceil

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdminNavCb, CatCb, MunCb, ReasonCb
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import cancel_keyboard, confirm_cancel_keyboard, skip_or_cancel_keyboard
from app.bot.states.admin import CategoryForm, MunicipalityForm
from app.core.enums import OfferType, TaxonomyStatus, UserRole
from app.core.exceptions import (
    DomainValidationError,
    EntityNotFoundError,
    InvalidTransitionError,
    TaxonomyInUseError,
)
from app.core.i18n import t
from app.offers.taxonomy.service import MAX_TAXONOMY_NAME_LENGTH, TaxonomyService
from app.users.auth import Actor, AuthorizationService

_PAGE_SIZE = 8
_MAX_REASON_LENGTH = 300


def _require_admin(actor: Actor) -> None:
    AuthorizationService.require_role(actor, (UserRole.ADMIN,))


def _mun_list_keyboard(
    items: list[tuple[int, str, str]],
    page: int,
    total_pages: int,
    lang: str | None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for mun_id, name, status in items:
        badge = "✅" if status == TaxonomyStatus.ACTIVO else "⛔"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{badge} {name}",
                    callback_data=MunCb(action="detail", id=mun_id, page=page).pack(),
                )
            ]
        )
    nav_row: list[InlineKeyboardButton] = []
    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                text=t("admin.btn.prev", lang),
                callback_data=AdminNavCb(section="mun", page=page - 1).pack(),
            )
        )
    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                text=t("admin.btn.next", lang),
                callback_data=AdminNavCb(section="mun", page=page + 1).pack(),
            )
        )
    if nav_row:
        rows.append(nav_row)
    rows.append(
        [
            InlineKeyboardButton(
                text=t("admin.btn.create", lang),
                callback_data=MunCb(action="create").pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _cat_list_keyboard(
    items: list[tuple[int, str, str, str]],
    offer_type: str,
    page: int,
    total_pages: int,
    lang: str | None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=t("admin.btn.all", lang),
                callback_data=CatCb(action="filter", offer_type="all", page=1).pack(),
            ),
            InlineKeyboardButton(
                text=t("offer_type.alojamiento", lang),
                callback_data=CatCb(
                    action="filter", offer_type=OfferType.ALOJAMIENTO, page=1
                ).pack(),
            ),
            InlineKeyboardButton(
                text=t("offer_type.restaurante", lang),
                callback_data=CatCb(
                    action="filter", offer_type=OfferType.RESTAURANTE, page=1
                ).pack(),
            ),
        ]
    ]
    for cat_id, otype, name, status in items:
        badge = "✅" if status == TaxonomyStatus.ACTIVO else "⛔"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{badge} [{otype}] {name}",
                    callback_data=CatCb(
                        action="detail", id=cat_id, offer_type=offer_type, page=page
                    ).pack(),
                )
            ]
        )
    nav_row: list[InlineKeyboardButton] = []
    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                text=t("admin.btn.prev", lang),
                callback_data=CatCb(action="filter", offer_type=offer_type, page=page - 1).pack(),
            )
        )
    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                text=t("admin.btn.next", lang),
                callback_data=CatCb(action="filter", offer_type=offer_type, page=page + 1).pack(),
            )
        )
    if nav_row:
        rows.append(nav_row)
    rows.append(
        [
            InlineKeyboardButton(
                text=t("admin.btn.create", lang),
                callback_data=CatCb(action="create").pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def create_admin_taxonomy_router() -> Router:
    """Crea el router de gestión de municipios y categorías."""
    router = Router(name="admin_taxonomy")

    # ---------------- MUNICIPIOS ----------------

    @router.callback_query(AdminNavCb.filter(F.section == "mun"))
    async def list_municipalities(
        callback: CallbackQuery,
        callback_data: AdminNavCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        svc = TaxonomyService(db_session)
        items, total = await svc.list_municipalities(page=callback_data.page, page_size=_PAGE_SIZE)
        total_pages = max(1, ceil(total / _PAGE_SIZE))
        if callback.message is not None:
            if not items:
                await callback.message.answer(
                    t("admin.mun.empty", actor.language),
                    reply_markup=_mun_list_keyboard([], 1, 1, actor.language),
                )
            else:
                await callback.message.answer(
                    t(
                        "admin.mun.list_title",
                        actor.language,
                        page=callback_data.page,
                        total_pages=total_pages,
                    ),
                    reply_markup=_mun_list_keyboard(
                        [(m.id, m.name, m.status) for m in items],
                        callback_data.page,
                        total_pages,
                        actor.language,
                    ),
                )
        await callback.answer()

    @router.callback_query(MunCb.filter(F.action == "create"))
    async def start_create_municipality(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        await state.set_state(MunicipalityForm.waiting_create_name)
        await state.update_data(flow="mun_create")
        if callback.message is not None:
            await callback.message.answer(
                t("admin.mun.ask_name", actor.language),
                reply_markup=cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.message(MunicipalityForm.waiting_create_name)
    async def receive_mun_create_name(
        message: Message,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        name = (message.text or "").strip()
        if not name or len(name) > MAX_TAXONOMY_NAME_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, f"1-{MAX_TAXONOMY_NAME_LENGTH} caracteres"
            )
            return
        await state.update_data(name=name)
        await state.set_state(MunicipalityForm.waiting_create_description)
        await message.answer(
            t("admin.mun.ask_desc", actor.language),
            reply_markup=skip_or_cancel_keyboard(actor.language),
        )

    @router.callback_query(
        MunicipalityForm.waiting_create_description, ReasonCb.filter(F.action == "skip")
    )
    async def skip_mun_create_desc(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        name = str(data.get("name", ""))
        mun = await TaxonomyService(db_session).create_municipality(
            name=name,
            description=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
        )
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(t("admin.mun.created", actor.language, name=mun.name))
        await callback.answer()

    @router.message(MunicipalityForm.waiting_create_description)
    async def receive_mun_create_desc(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        name = str(data.get("name", ""))
        desc = (message.text or "").strip() or None
        try:
            mun = await TaxonomyService(db_session).create_municipality(
                name=name,
                description=desc,
                actor_id=actor.user_id,
                actor_role=actor.role,
            )
        except DomainValidationError as exc:
            await handle_invalid_form_input(message, actor.language, exc.message)
            return
        await state.clear()
        await message.answer(t("admin.mun.created", actor.language, name=mun.name))

    @router.callback_query(MunCb.filter(F.action == "detail"))
    async def detail_municipality(
        callback: CallbackQuery,
        callback_data: MunCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        try:
            mun = await TaxonomyService(db_session).get_municipality(callback_data.id)
        except EntityNotFoundError:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return

        toggle_label = (
            t("admin.btn.deactivate", actor.language)
            if mun.status == TaxonomyStatus.ACTIVO
            else t("admin.btn.activate", actor.language)
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("admin.btn.edit", actor.language),
                        callback_data=MunCb(action="edit", id=mun.id).pack(),
                    ),
                    InlineKeyboardButton(
                        text=toggle_label,
                        callback_data=MunCb(action="toggle", id=mun.id).pack(),
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text=t("admin.btn.delete", actor.language),
                        callback_data=MunCb(action="del", id=mun.id).pack(),
                    ),
                    InlineKeyboardButton(
                        text=t("admin.btn.back_list", actor.language),
                        callback_data=AdminNavCb(section="mun", page=callback_data.page).pack(),
                    ),
                ],
            ]
        )
        if callback.message is not None:
            await callback.message.answer(
                t(
                    "admin.mun.detail",
                    actor.language,
                    name=mun.name,
                    status=t(f"status.{mun.status}", actor.language),
                    description=mun.description or t("common.not_provided", actor.language),
                ),
                reply_markup=kb,
            )
        await callback.answer()

    @router.callback_query(MunCb.filter(F.action == "edit"))
    async def start_edit_municipality(
        callback: CallbackQuery,
        callback_data: MunCb,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        await state.set_state(MunicipalityForm.waiting_edit_name)
        await state.update_data(municipality_id=callback_data.id)
        if callback.message is not None:
            await callback.message.answer(
                t("admin.mun.ask_name", actor.language),
                reply_markup=cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.message(MunicipalityForm.waiting_edit_name)
    async def receive_mun_edit_name(
        message: Message,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        name = (message.text or "").strip()
        if not name or len(name) > MAX_TAXONOMY_NAME_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, f"1-{MAX_TAXONOMY_NAME_LENGTH} caracteres"
            )
            return
        await state.update_data(name=name)
        await state.set_state(MunicipalityForm.waiting_edit_description)
        await message.answer(
            t("admin.mun.ask_desc", actor.language),
            reply_markup=skip_or_cancel_keyboard(actor.language),
        )

    @router.callback_query(
        MunicipalityForm.waiting_edit_description, ReasonCb.filter(F.action == "skip")
    )
    async def skip_mun_edit_desc(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        mun = await TaxonomyService(db_session).update_municipality(
            municipality_id=int(data["municipality_id"]),
            name=str(data["name"]),
            description=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
        )
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(t("admin.mun.updated", actor.language, name=mun.name))
        await callback.answer()

    @router.message(MunicipalityForm.waiting_edit_description)
    async def receive_mun_edit_desc(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        desc = (message.text or "").strip() or None
        mun = await TaxonomyService(db_session).update_municipality(
            municipality_id=int(data["municipality_id"]),
            name=str(data["name"]),
            description=desc,
            actor_id=actor.user_id,
            actor_role=actor.role,
        )
        await state.clear()
        await message.answer(t("admin.mun.updated", actor.language, name=mun.name))

    @router.callback_query(MunCb.filter(F.action == "toggle"))
    async def start_toggle_municipality(
        callback: CallbackQuery,
        callback_data: MunCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        svc = TaxonomyService(db_session)
        try:
            mun = await svc.get_municipality(callback_data.id)
        except EntityNotFoundError:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return

        target = (
            TaxonomyStatus.INACTIVO
            if mun.status == TaxonomyStatus.ACTIVO
            else TaxonomyStatus.ACTIVO
        )
        await state.set_state(MunicipalityForm.waiting_toggle_reason)
        await state.update_data(municipality_id=mun.id, target_status=str(target))
        if callback.message is not None:
            await callback.message.answer(
                t("admin.reason.prompt", actor.language),
                reply_markup=skip_or_cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.callback_query(
        MunicipalityForm.waiting_toggle_reason, ReasonCb.filter(F.action == "skip")
    )
    async def skip_mun_toggle_reason(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        await state.update_data(reason=None)
        await _prompt_mun_toggle_confirm(callback.message, actor, state, db_session)
        await callback.answer()

    @router.message(MunicipalityForm.waiting_toggle_reason)
    async def receive_mun_toggle_reason(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        reason = (message.text or "").strip()
        if len(reason) > _MAX_REASON_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, t("admin.reason.too_long", actor.language)
            )
            return
        await state.update_data(reason=reason or None)
        await _prompt_mun_toggle_confirm(message, actor, state, db_session)

    async def _prompt_mun_toggle_confirm(
        msg: object,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        data = await state.get_data()
        mun_id = int(data["municipality_id"])
        target = TaxonomyStatus(str(data["target_status"]))
        svc = TaxonomyService(db_session)
        mun = await svc.get_municipality(mun_id)
        if target == TaxonomyStatus.INACTIVO:
            offers_count = await svc.count_offers_by_municipality(mun_id)
            await state.set_state(MunicipalityForm.waiting_toggle_confirm)
            if isinstance(msg, Message):
                await msg.answer(
                    t(
                        "admin.mun.confirm_deactivate",
                        actor.language,
                        name=mun.name,
                        offers_count=offers_count,
                    ),
                    reply_markup=confirm_cancel_keyboard(
                        actor.language, MunCb(action="confirm_toggle", id=mun_id).pack()
                    ),
                )
        else:
            updated = await svc.set_municipality_status(
                mun_id,
                target,
                actor.user_id,
                actor.role,
                reason=data.get("reason"),
            )
            await state.clear()
            if isinstance(msg, Message):
                await msg.answer(
                    t(
                        "admin.mun.status_changed",
                        actor.language,
                        name=updated.name,
                        status=t(f"status.{updated.status}", actor.language),
                    )
                )

    @router.callback_query(MunCb.filter(F.action == "confirm_toggle"))
    async def confirm_toggle_municipality(
        callback: CallbackQuery,
        callback_data: MunCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        if int(data.get("municipality_id", 0)) != callback_data.id:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        target = TaxonomyStatus(str(data["target_status"]))
        try:
            updated = await TaxonomyService(db_session).set_municipality_status(
                callback_data.id,
                target,
                actor.user_id,
                actor.role,
                reason=data.get("reason"),
            )
        except InvalidTransitionError:
            await state.clear()
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(
                t(
                    "admin.mun.status_changed",
                    actor.language,
                    name=updated.name,
                    status=t(f"status.{updated.status}", actor.language),
                )
            )
        await callback.answer()

    @router.callback_query(MunCb.filter(F.action == "del"))
    async def start_delete_municipality(
        callback: CallbackQuery,
        callback_data: MunCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        try:
            mun = await TaxonomyService(db_session).get_municipality(callback_data.id)
        except EntityNotFoundError:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        await state.set_state(MunicipalityForm.waiting_delete_confirm)
        await state.update_data(municipality_id=mun.id)
        if callback.message is not None:
            await callback.message.answer(
                t("admin.mun.confirm_delete", actor.language, name=mun.name),
                reply_markup=confirm_cancel_keyboard(
                    actor.language, MunCb(action="confirm_del", id=mun.id).pack()
                ),
            )
        await callback.answer()

    @router.callback_query(MunCb.filter(F.action == "confirm_del"))
    async def confirm_delete_municipality(
        callback: CallbackQuery,
        callback_data: MunCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        svc = TaxonomyService(db_session)
        try:
            mun = await svc.get_municipality(callback_data.id)
            name = mun.name
            await svc.delete_municipality(callback_data.id, actor.user_id, actor.role)
        except TaxonomyInUseError as exc:
            await state.clear()
            if callback.message is not None:
                await callback.message.answer(
                    t("error.domain_generic", actor.language, detail=exc.message)
                )
            await callback.answer()
            return
        except EntityNotFoundError:
            await state.clear()
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(t("admin.mun.deleted", actor.language, name=name))
        await callback.answer()

    # ---------------- CATEGORÍAS ----------------

    @router.callback_query(AdminNavCb.filter(F.section == "cat"))
    async def list_categories_nav(
        callback: CallbackQuery,
        callback_data: AdminNavCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        await _render_categories_list(callback, actor, db_session, "all", callback_data.page)

    @router.callback_query(CatCb.filter(F.action == "filter"))
    async def list_categories_filtered(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        await _render_categories_list(
            callback, actor, db_session, callback_data.offer_type, callback_data.page
        )

    async def _render_categories_list(
        callback: CallbackQuery,
        actor: Actor,
        db_session: AsyncSession,
        offer_type_filter: str,
        page: int,
    ) -> None:
        _require_admin(actor)
        resolved_type = None if offer_type_filter == "all" else OfferType(offer_type_filter)
        items, total = await TaxonomyService(db_session).list_categories(
            offer_type=resolved_type, page=page, page_size=_PAGE_SIZE
        )
        total_pages = max(1, ceil(total / _PAGE_SIZE))
        if callback.message is not None:
            if not items:
                await callback.message.answer(
                    t("admin.cat.empty", actor.language),
                    reply_markup=_cat_list_keyboard([], offer_type_filter, 1, 1, actor.language),
                )
            else:
                await callback.message.answer(
                    t(
                        "admin.cat.list_title",
                        actor.language,
                        page=page,
                        total_pages=total_pages,
                    ),
                    reply_markup=_cat_list_keyboard(
                        [(c.id, c.offer_type, c.name, c.status) for c in items],
                        offer_type_filter,
                        page,
                        total_pages,
                        actor.language,
                    ),
                )
        await callback.answer()

    @router.callback_query(CatCb.filter(F.action == "create"))
    async def start_create_category(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        await state.set_state(CategoryForm.waiting_create_type)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t(f"offer_type.{ot}", actor.language),
                        callback_data=CatCb(action="type", offer_type=str(ot)).pack(),
                    )
                ]
                for ot in OfferType
            ]
            + [
                [
                    InlineKeyboardButton(
                        text=t("menu.btn.cancel", actor.language),
                        callback_data="action:cancel",
                    )
                ]
            ]
        )
        if callback.message is not None:
            await callback.message.answer(t("admin.cat.ask_type", actor.language), reply_markup=kb)
        await callback.answer()

    @router.callback_query(CategoryForm.waiting_create_type, CatCb.filter(F.action == "type"))
    async def pick_category_type(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        await state.update_data(offer_type=callback_data.offer_type)
        await state.set_state(CategoryForm.waiting_create_name)
        if callback.message is not None:
            await callback.message.answer(
                t("admin.cat.ask_name", actor.language),
                reply_markup=cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.message(CategoryForm.waiting_create_name)
    async def receive_cat_create_name(
        message: Message,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        name = (message.text or "").strip()
        if not name or len(name) > MAX_TAXONOMY_NAME_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, f"1-{MAX_TAXONOMY_NAME_LENGTH} caracteres"
            )
            return
        await state.update_data(name=name)
        await state.set_state(CategoryForm.waiting_create_description)
        await message.answer(
            t("admin.cat.ask_desc", actor.language),
            reply_markup=skip_or_cancel_keyboard(actor.language),
        )

    @router.callback_query(
        CategoryForm.waiting_create_description, ReasonCb.filter(F.action == "skip")
    )
    async def skip_cat_create_desc(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        cat = await TaxonomyService(db_session).create_category(
            offer_type=OfferType(str(data["offer_type"])),
            name=str(data["name"]),
            description=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
        )
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(
                t(
                    "admin.cat.created",
                    actor.language,
                    name=cat.name,
                    offer_type=t(f"offer_type.{cat.offer_type}", actor.language),
                )
            )
        await callback.answer()

    @router.message(CategoryForm.waiting_create_description)
    async def receive_cat_create_desc(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        desc = (message.text or "").strip() or None
        cat = await TaxonomyService(db_session).create_category(
            offer_type=OfferType(str(data["offer_type"])),
            name=str(data["name"]),
            description=desc,
            actor_id=actor.user_id,
            actor_role=actor.role,
        )
        await state.clear()
        await message.answer(
            t(
                "admin.cat.created",
                actor.language,
                name=cat.name,
                offer_type=t(f"offer_type.{cat.offer_type}", actor.language),
            )
        )

    @router.callback_query(CatCb.filter(F.action == "detail"))
    async def detail_category(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        try:
            cat = await TaxonomyService(db_session).get_category(callback_data.id)
        except EntityNotFoundError:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        toggle_label = (
            t("admin.btn.deactivate", actor.language)
            if cat.status == TaxonomyStatus.ACTIVO
            else t("admin.btn.activate", actor.language)
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("admin.btn.edit", actor.language),
                        callback_data=CatCb(action="edit", id=cat.id).pack(),
                    ),
                    InlineKeyboardButton(
                        text=toggle_label,
                        callback_data=CatCb(action="toggle", id=cat.id).pack(),
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text=t("admin.btn.delete", actor.language),
                        callback_data=CatCb(action="del", id=cat.id).pack(),
                    ),
                    InlineKeyboardButton(
                        text=t("admin.btn.back_list", actor.language),
                        callback_data=CatCb(
                            action="filter",
                            offer_type=callback_data.offer_type,
                            page=callback_data.page,
                        ).pack(),
                    ),
                ],
            ]
        )
        if callback.message is not None:
            await callback.message.answer(
                t(
                    "admin.cat.detail",
                    actor.language,
                    name=cat.name,
                    offer_type=t(f"offer_type.{cat.offer_type}", actor.language),
                    status=t(f"status.{cat.status}", actor.language),
                    description=cat.description or t("common.not_provided", actor.language),
                ),
                reply_markup=kb,
            )
        await callback.answer()

    @router.callback_query(CatCb.filter(F.action == "edit"))
    async def start_edit_category(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        await state.set_state(CategoryForm.waiting_edit_name)
        await state.update_data(category_id=callback_data.id)
        if callback.message is not None:
            await callback.message.answer(
                t("admin.cat.ask_name", actor.language),
                reply_markup=cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.message(CategoryForm.waiting_edit_name)
    async def receive_cat_edit_name(
        message: Message,
        actor: Actor,
        state: FSMContext,
    ) -> None:
        _require_admin(actor)
        name = (message.text or "").strip()
        if not name or len(name) > MAX_TAXONOMY_NAME_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, f"1-{MAX_TAXONOMY_NAME_LENGTH} caracteres"
            )
            return
        await state.update_data(name=name)
        await state.set_state(CategoryForm.waiting_edit_description)
        await message.answer(
            t("admin.cat.ask_desc", actor.language),
            reply_markup=skip_or_cancel_keyboard(actor.language),
        )

    @router.callback_query(
        CategoryForm.waiting_edit_description, ReasonCb.filter(F.action == "skip")
    )
    async def skip_cat_edit_desc(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        cat = await TaxonomyService(db_session).update_category(
            category_id=int(data["category_id"]),
            name=str(data["name"]),
            description=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
        )
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(t("admin.cat.updated", actor.language, name=cat.name))
        await callback.answer()

    @router.message(CategoryForm.waiting_edit_description)
    async def receive_cat_edit_desc(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        desc = (message.text or "").strip() or None
        cat = await TaxonomyService(db_session).update_category(
            category_id=int(data["category_id"]),
            name=str(data["name"]),
            description=desc,
            actor_id=actor.user_id,
            actor_role=actor.role,
        )
        await state.clear()
        await message.answer(t("admin.cat.updated", actor.language, name=cat.name))

    @router.callback_query(CatCb.filter(F.action == "toggle"))
    async def start_toggle_category(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        svc = TaxonomyService(db_session)
        try:
            cat = await svc.get_category(callback_data.id)
        except EntityNotFoundError:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        target = (
            TaxonomyStatus.INACTIVO
            if cat.status == TaxonomyStatus.ACTIVO
            else TaxonomyStatus.ACTIVO
        )
        await state.set_state(CategoryForm.waiting_toggle_reason)
        await state.update_data(category_id=cat.id, target_status=str(target))
        if callback.message is not None:
            await callback.message.answer(
                t("admin.reason.prompt", actor.language),
                reply_markup=skip_or_cancel_keyboard(actor.language),
            )
        await callback.answer()

    @router.callback_query(CategoryForm.waiting_toggle_reason, ReasonCb.filter(F.action == "skip"))
    async def skip_cat_toggle_reason(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        await state.update_data(reason=None)
        await _prompt_cat_toggle_confirm(callback.message, actor, state, db_session)
        await callback.answer()

    @router.message(CategoryForm.waiting_toggle_reason)
    async def receive_cat_toggle_reason(
        message: Message,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        reason = (message.text or "").strip()
        if len(reason) > _MAX_REASON_LENGTH:
            await handle_invalid_form_input(
                message, actor.language, t("admin.reason.too_long", actor.language)
            )
            return
        await state.update_data(reason=reason or None)
        await _prompt_cat_toggle_confirm(message, actor, state, db_session)

    async def _prompt_cat_toggle_confirm(
        msg: object,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        data = await state.get_data()
        cat_id = int(data["category_id"])
        target = TaxonomyStatus(str(data["target_status"]))
        svc = TaxonomyService(db_session)
        cat = await svc.get_category(cat_id)
        if target == TaxonomyStatus.INACTIVO:
            offers_count = await svc.count_offers_by_category(cat_id)
            await state.set_state(CategoryForm.waiting_toggle_confirm)
            if isinstance(msg, Message):
                await msg.answer(
                    t(
                        "admin.cat.confirm_deactivate",
                        actor.language,
                        name=cat.name,
                        offers_count=offers_count,
                    ),
                    reply_markup=confirm_cancel_keyboard(
                        actor.language, CatCb(action="confirm_toggle", id=cat_id).pack()
                    ),
                )
        else:
            updated = await svc.set_category_status(
                cat_id,
                target,
                actor.user_id,
                actor.role,
                reason=data.get("reason"),
            )
            await state.clear()
            if isinstance(msg, Message):
                await msg.answer(
                    t(
                        "admin.cat.status_changed",
                        actor.language,
                        name=updated.name,
                        status=t(f"status.{updated.status}", actor.language),
                    )
                )

    @router.callback_query(CatCb.filter(F.action == "confirm_toggle"))
    async def confirm_toggle_category(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        data = await state.get_data()
        if int(data.get("category_id", 0)) != callback_data.id:
            if callback.message is not None:
                await callback.message.answer(t("admin.action_unavailable", actor.language))
            await callback.answer()
            return
        target = TaxonomyStatus(str(data["target_status"]))
        updated = await TaxonomyService(db_session).set_category_status(
            callback_data.id,
            target,
            actor.user_id,
            actor.role,
            reason=data.get("reason"),
        )
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(
                t(
                    "admin.cat.status_changed",
                    actor.language,
                    name=updated.name,
                    status=t(f"status.{updated.status}", actor.language),
                )
            )
        await callback.answer()

    @router.callback_query(CatCb.filter(F.action == "del"))
    async def start_delete_category(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        cat = await TaxonomyService(db_session).get_category(callback_data.id)
        await state.set_state(CategoryForm.waiting_delete_confirm)
        await state.update_data(category_id=cat.id)
        if callback.message is not None:
            await callback.message.answer(
                t("admin.cat.confirm_delete", actor.language, name=cat.name),
                reply_markup=confirm_cancel_keyboard(
                    actor.language, CatCb(action="confirm_del", id=cat.id).pack()
                ),
            )
        await callback.answer()

    @router.callback_query(CatCb.filter(F.action == "confirm_del"))
    async def confirm_delete_category(
        callback: CallbackQuery,
        callback_data: CatCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        _require_admin(actor)
        svc = TaxonomyService(db_session)
        try:
            cat = await svc.get_category(callback_data.id)
            name = cat.name
            await svc.delete_category(callback_data.id, actor.user_id, actor.role)
        except TaxonomyInUseError as exc:
            await state.clear()
            if callback.message is not None:
                await callback.message.answer(
                    t("error.domain_generic", actor.language, detail=exc.message)
                )
            await callback.answer()
            return
        await state.clear()
        if callback.message is not None:
            await callback.message.answer(t("admin.cat.deleted", actor.language, name=name))
        await callback.answer()

    return router
