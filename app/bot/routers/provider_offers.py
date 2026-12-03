"""Prestador: creación, edición, listado y (des)activación de ofertas (Fases 5 y 6).

Trazabilidad: RF-005, RF-006, RF-007, RF-016, RF-017, HU-10, HU-11, HU-12, HU-24, HU-25, A2, A6.
"""

from collections.abc import Mapping
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import FormCb, OfferCb
from app.bot.fsm_storage import atomic_update_data
from app.bot.helpers import handle_invalid_form_input
from app.bot.keyboards import main_menu_keyboard
from app.bot.offer_form import (
    CONFIRM_STEP,
    MODE_CREATE,
    MODE_EDIT,
    PHOTO_STEP,
    FormInputError,
    build_content,
    is_optional_step,
    next_step,
    parse_step,
    snapshot_from_version,
    validate_incoming_photo,
)
from app.bot.photos import send_offer_album
from app.bot.render import (
    provider_offers_keyboard,
    render_form_summary,
    render_offer_detail,
    total_pages,
)
from app.bot.routers.helpers_ui import callback_message
from app.bot.states.provider import OfferForm
from app.core.enums import BotChannel, OfferStatus, OfferType, UserRole
from app.core.exceptions import DuplicateOfferError
from app.core.i18n import t
from app.notifications.service import NotificationService
from app.offers.models import MAX_PHOTOS_PER_VERSION
from app.offers.queries import OfferQueryService
from app.offers.service import OfferService
from app.offers.taxonomy.service import TaxonomyService
from app.users.auth import Actor, AuthorizationService
from app.users.service import UserService

_PAGE_SIZE = 6
_TEXT_PROMPTS: dict[str, str] = {
    "name": "offer.ask.name",
    "description": "offer.ask.description",
    "contact": "offer.ask.contact",
    "location": "offer.ask.location",
    "start_date": "offer.ask.start_date",
    "end_date": "offer.ask.end_date",
    "duration": "offer.ask.duration",
    "meeting_point": "offer.ask.meeting_point",
    "schedule": "offer.ask.schedule",
    "name_en": "offer.ask.name_en",
    "description_en": "offer.ask.description_en",
}
_EDITABLE = (OfferStatus.PENDIENTE, OfferStatus.APROBADA, OfferStatus.RECHAZADA)


def _cancel_row(lang: str | None) -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text=t("menu.btn.cancel", lang), callback_data="action:cancel")]


def _button(text: str, cb: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb)


async def _step_keyboard(
    step: str,
    data: dict[str, Any],
    lang: str | None,
    session: AsyncSession,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if step == "type":
        for offer_type in OfferType:
            rows.append(
                [
                    _button(
                        t(f"offer_type.{offer_type}", lang),
                        FormCb(action="type", value=str(offer_type)).pack(),
                    )
                ]
            )
    elif step == "municipality":
        for municipality in await TaxonomyService(session).list_active_municipalities():
            rows.append(
                [
                    _button(
                        municipality.name,
                        FormCb(action="mun", value=str(municipality.id)).pack(),
                    )
                ]
            )
    elif step == "category":
        categories = await TaxonomyService(session).list_active_categories(
            OfferType(data["offer_type"])
        )
        for category in categories:
            rows.append(
                [_button(category.name, FormCb(action="cat", value=str(category.id)).pack())]
            )
        rows.append([_button(t("offer.skip", lang), FormCb(action="cat", value="0").pack())])
    elif step == PHOTO_STEP:
        rows.append(
            [_button(t("btn.finish_photos", lang), FormCb(action="photos_done").pack())]
        )
    elif step == CONFIRM_STEP:
        key = "btn.send" if data["mode"] == MODE_EDIT else "offer.btn.submit"
        rows.append([_button(t(key, lang), FormCb(action="submit").pack())])
    else:
        if is_optional_step(step, data.get("offer_type")):
            rows.append([_button(t("offer.skip", lang), FormCb(action="skip").pack())])
        if data["mode"] == MODE_EDIT:
            rows.append([_button(t("btn.keep", lang), FormCb(action="keep").pack())])
    rows.append(_cancel_row(lang))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _summary(data: dict[str, Any], lang: str | None) -> str:
    return render_form_summary(
        data["values"],
        data["photos"],
        lang,
        offer_type=data.get("offer_type"),
        municipality=data.get("municipality_name"),
        category=data.get("category_name"),
    )


async def _advance(
    target: Message,
    state: FSMContext,
    actor: Actor,
    session: AsyncSession,
    current: str | None,
) -> None:
    """Calcula el siguiente paso, ajusta el estado FSM y muestra su pregunta."""
    data = await state.get_data()
    lang = actor.language
    offer_type = OfferType(data["offer_type"]) if data.get("offer_type") else None
    nxt = next_step(data["mode"], offer_type, current)
    while nxt == "category":
        categories = await TaxonomyService(session).list_active_categories(
            offer_type or OfferType.ATRACTIVO
        )
        if categories:
            break
        await state.update_data(category_id=None, category_name=None)
        nxt = next_step(data["mode"], offer_type, "category")
    if nxt is None:
        nxt = CONFIRM_STEP
    await state.update_data(step=nxt)
    data = await state.get_data()
    keyboard = await _step_keyboard(nxt, data, lang, session)
    if nxt == CONFIRM_STEP:
        await state.set_state(OfferForm.confirm)
        key = "offer.confirm_edit" if data["mode"] == MODE_EDIT else "offer.confirm"
        await target.answer(t(key, lang, summary=_summary(data, lang)), reply_markup=keyboard)
        return
    if nxt == PHOTO_STEP:
        await state.set_state(OfferForm.photos)
        text = t(
            "offer.ask.photos",
            lang,
            max_photos=MAX_PHOTOS_PER_VERSION,
            count=len(data["photos"]),
        )
        if data["mode"] == MODE_EDIT:
            text += t("offer.ask.photos_edit_note", lang)
        await target.answer(text, reply_markup=keyboard)
        return
    await state.set_state(OfferForm.collecting)
    prompt_key = {
        "type": "offer.ask.type",
        "municipality": "offer.ask.municipality",
        "category": "offer.ask.category",
    }.get(nxt) or _TEXT_PROMPTS[nxt]
    await target.answer(t(prompt_key, lang), reply_markup=keyboard)


def create_provider_offers_router() -> Router:
    """Router de ofertas del prestador (solo canal `provider`)."""
    router = Router(name="provider_offers")

    # ------------------------------------------------------------------ crear
    async def _start_create(
        target: Message,
        actor: Actor,
        state: FSMContext,
        session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        await state.clear()
        if not await TaxonomyService(session).list_active_municipalities():
            await target.answer(t("offer.err.no_taxonomy", actor.language))
            return
        await state.set_data(
            {
                "mode": MODE_CREATE,
                "offer_id": None,
                "offer_type": None,
                "municipality_id": None,
                "municipality_name": None,
                "category_id": None,
                "category_name": None,
                "values": {},
                "photos": [],
                "photos_touched": False,
                "step": "type",
            }
        )
        await target.answer(t("offer.form.intro_create", actor.language))
        await _advance(target, state, actor, session, None)

    @router.message(Command("crear_oferta"))
    async def cmd_create(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        await _start_create(message, actor, state, db_session)

    @router.callback_query(F.data == "menu:create_offer")
    async def menu_create(
        callback: CallbackQuery, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None:
            await _start_create(target, actor, state, db_session)
        await callback.answer()

    # ------------------------------------------------------------------ entradas del formulario
    @router.callback_query(FormCb.filter(F.action.in_({"type", "mun", "cat"})))
    async def on_choice(
        callback: CallbackQuery,
        callback_data: FormCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        data = await state.get_data()
        target = callback_message(callback)
        expected = {"type": "type", "mun": "municipality", "cat": "category"}
        if target is None or data.get("step") != expected[callback_data.action]:
            await callback.answer()
            return
        if callback_data.action == "type":
            await state.update_data(offer_type=str(OfferType(callback_data.value)))
        elif callback_data.action == "mun":
            municipality = await TaxonomyService(db_session).get_municipality(
                int(callback_data.value)
            )
            await state.update_data(
                municipality_id=municipality.id, municipality_name=municipality.name
            )
        else:
            category_id = int(callback_data.value)
            if category_id == 0:
                await state.update_data(category_id=None, category_name=None)
            else:
                category = await TaxonomyService(db_session).get_category(category_id)
                await state.update_data(category_id=category.id, category_name=category.name)
        await _advance(target, state, actor, db_session, str(data["step"]))
        await callback.answer()

    @router.callback_query(FormCb.filter(F.action.in_({"skip", "keep"})))
    async def on_skip_keep(
        callback: CallbackQuery,
        callback_data: FormCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        data = await state.get_data()
        target = callback_message(callback)
        step = str(data.get("step"))
        if target is None or await state.get_state() != OfferForm.collecting.state:
            await callback.answer()
            return
        if callback_data.action == "skip" and is_optional_step(step, data.get("offer_type")):
            values = dict(data["values"])
            values[step] = None
            await state.update_data(values=values)
        elif callback_data.action == "keep" and data["mode"] != MODE_EDIT:
            await callback.answer()
            return
        await _advance(target, state, actor, db_session, step)
        await callback.answer()

    @router.message(OfferForm.collecting, F.text | F.location)
    async def on_text_input(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        data = await state.get_data()
        step = str(data["step"])
        lang = actor.language
        if step in ("type", "municipality", "category"):
            await handle_invalid_form_input(message, lang, t("offer.err.empty", lang))
            return
        try:
            if message.location is not None:
                if step != "location":
                    raise FormInputError("offer.err.empty")
                parsed = parse_step(
                    step,
                    latitude=message.location.latitude,
                    longitude=message.location.longitude,
                )
            else:
                parsed = parse_step(step, text=message.text, values=data["values"])
        except FormInputError as exc:
            await handle_invalid_form_input(message, lang, t(exc.key, lang, **exc.params))
            return
        if step == "name":
            try:
                await _check_duplicate(db_session, actor, data, str(parsed["name"]))
            except DuplicateOfferError:
                await handle_invalid_form_input(message, lang, t("offer.err.own_duplicate", lang))
                return
        values = dict(data["values"])
        values.update(parsed)
        await state.update_data(values=values)
        await _advance(message, state, actor, db_session, step)

    # ------------------------------------------------------------------ fotos
    @router.message(OfferForm.photos, F.photo)
    async def on_photo(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        lang = actor.language
        largest = message.photo[-1] if message.photo else None
        if largest is None:
            return

        def _append_photo(current: dict[str, Any]) -> dict[str, Any]:
            # Se ejecuta bajo bloqueo: las fotos de un álbum llegan como updates paralelos.
            photos: list[dict[str, Any]] = list(current.get("photos", []))
            if current.get("mode") == MODE_EDIT and not current.get("photos_touched"):
                photos = []
            validate_incoming_photo(len(photos), largest.file_size)
            photos.append({"file_id": largest.file_id, "size": int(largest.file_size or 0)})
            return {**current, "photos": photos, "photos_touched": True}

        try:
            data = await atomic_update_data(state, _append_photo)
        except FormInputError as exc:
            await handle_invalid_form_input(message, lang, t(exc.key, lang, **exc.params))
            return
        photos = data["photos"]
        await message.answer(
            t(
                "offer.photo.received",
                lang,
                count=len(photos),
                max_photos=MAX_PHOTOS_PER_VERSION,
            ),
            reply_markup=await _step_keyboard(PHOTO_STEP, data, lang, db_session),
        )

    @router.message(OfferForm.photos, F.document)
    async def on_photo_document(message: Message, actor: Actor) -> None:
        AuthorizationService.require_active_provider(actor)
        await handle_invalid_form_input(
            message, actor.language, t("offer.photo.as_document", actor.language)
        )

    @router.message(OfferForm.photos, F.text)
    async def on_photo_text(message: Message, actor: Actor) -> None:
        AuthorizationService.require_active_provider(actor)
        await handle_invalid_form_input(
            message,
            actor.language,
            t("offer.ask.photos", actor.language, max_photos=MAX_PHOTOS_PER_VERSION, count=0),
        )

    @router.callback_query(FormCb.filter(F.action == "photos_done"))
    async def on_photos_done(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None and await state.get_state() == OfferForm.photos.state:
            await _advance(target, state, actor, db_session, PHOTO_STEP)
        await callback.answer()

    # ------------------------------------------------------------------ enviar
    @router.callback_query(FormCb.filter(F.action == "submit"))
    async def on_submit(
        callback: CallbackQuery,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
        bots: Mapping[BotChannel, Bot],
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is None or await state.get_state() != OfferForm.confirm.state:
            await callback.answer()
            return
        data = await state.get_data()
        lang = actor.language
        content = build_content(data["values"], data["photos"])
        service = OfferService(db_session)
        try:
            if data["mode"] == MODE_CREATE:
                result = await service.create_offer(
                    provider_user_id=actor.user_id,
                    actor_role=actor.role,
                    offer_type=OfferType(data["offer_type"]),
                    municipality_id=int(data["municipality_id"]),
                    category_id=data.get("category_id"),
                    content=content,
                )
            else:
                result = await service.edit_offer(
                    offer_id=int(data["offer_id"]),
                    provider_user_id=actor.user_id,
                    actor_role=actor.role,
                    content=content,
                )
        except DuplicateOfferError:
            await callback.answer()
            await target.answer(t("offer.err.own_duplicate", lang))
            return
        detail = await OfferQueryService(db_session).build_detail(result.offer.id)
        admins = await UserService(db_session).list_active_admins()
        await db_session.commit()
        await state.clear()

        if data["mode"] == MODE_CREATE:
            reply = t("offer.created", lang)
        elif data.get("prev_status") == OfferStatus.RECHAZADA:
            reply = t("offer.edited_resubmitted", lang)
        else:
            reply = t("offer.edited_pending", lang)
        await target.answer(reply, reply_markup=main_menu_keyboard(actor))
        await callback.answer()

        notifier = NotificationService(bots)
        await notifier.notify_admins_offer_pending(
            admins,
            offer_id=result.offer.id,
            name=content.name,
            company=detail.provider_company,
            is_edit=data["mode"] == MODE_EDIT,
        )
        if result.is_possible_duplicate:
            await notifier.notify_admins_duplicate(
                admins,
                name=content.name,
                offer_type=str(detail.offer.offer_type),
                municipality=detail.municipality_name,
            )

    # ------------------------------------------------------------------ mis ofertas
    async def _show_list(target: Message, actor: Actor, session: AsyncSession, page: int) -> None:
        items, total = await OfferQueryService(session).list_provider_offers(
            provider_user_id=actor.user_id,
            actor_role=actor.role,
            page=page,
            page_size=_PAGE_SIZE,
        )
        if not items:
            await target.answer(t("myoffers.empty", actor.language))
            return
        pages = total_pages(total, _PAGE_SIZE)
        await target.answer(
            t("myoffers.title", actor.language, page=page, total_pages=pages),
            reply_markup=provider_offers_keyboard(items, page, pages, actor.language),
        )

    @router.message(Command("editar_oferta"))
    async def cmd_edit(
        message: Message, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        await state.clear()
        await _show_list(message, actor, db_session, 1)

    @router.callback_query(F.data == "menu:edit_offer")
    async def menu_edit(
        callback: CallbackQuery, actor: Actor, state: FSMContext, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None:
            await state.clear()
            await _show_list(target, actor, db_session, 1)
        await callback.answer()

    @router.callback_query(OfferCb.filter(F.action == "list"))
    async def cb_list(
        callback: CallbackQuery,
        callback_data: OfferCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None:
            await _show_list(target, actor, db_session, callback_data.page)
        await callback.answer()

    @router.callback_query(OfferCb.filter(F.action == "detail"))
    async def cb_detail(
        callback: CallbackQuery,
        callback_data: OfferCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is not None:
            await _show_detail(target, actor, db_session, callback_data.id, callback_data.page)
        await callback.answer()

    async def _show_detail(
        target: Message, actor: Actor, session: AsyncSession, offer_id: int, page: int
    ) -> None:
        queries = OfferQueryService(session)
        detail = await queries.get_provider_offer_detail(
            offer_id=offer_id, provider_user_id=actor.user_id, actor_role=actor.role
        )
        lang = actor.language
        reason = None
        if detail.offer.status == OfferStatus.RECHAZADA:
            reason = await queries.get_last_rejection_reason(offer_id)
        await send_offer_album(
            target,
            detail.latest_version.photos,
            channel=BotChannel.PROVIDER,
            bots=None,
            language=lang,
        )
        status = OfferStatus(detail.offer.status)
        rows: list[list[InlineKeyboardButton]] = []
        if status in _EDITABLE:
            key = (
                "myoffers.btn.resubmit"
                if status == OfferStatus.RECHAZADA
                else "myoffers.btn.edit"
            )
            rows.append([_button(t(key, lang), OfferCb(action="edit", id=offer_id).pack())])
        if status in (OfferStatus.PENDIENTE, OfferStatus.APROBADA):
            rows.append(
                [
                    _button(
                        t("myoffers.btn.deactivate", lang),
                        OfferCb(action="deactivate", id=offer_id, page=page).pack(),
                    )
                ]
            )
        if status == OfferStatus.DESACTIVADA:
            rows.append(
                [
                    _button(
                        t("myoffers.btn.activate", lang),
                        OfferCb(action="activate", id=offer_id, page=page).pack(),
                    )
                ]
            )
        rows.append(
            [_button(t("admin.btn.back_list", lang), OfferCb(action="list", page=page).pack())]
        )
        await target.answer(
            render_offer_detail(detail, lang, rejection_reason=reason, show_pending=True),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(OfferCb.filter(F.action.in_({"deactivate", "activate"})))
    async def cb_toggle(
        callback: CallbackQuery,
        callback_data: OfferCb,
        actor: Actor,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        service = OfferService(db_session)
        offer = await service.get_provider_offer(callback_data.id, actor.user_id, actor.role)
        if callback_data.action == "deactivate":
            target_status = OfferStatus.DESACTIVADA
            done_key = "myoffers.deactivated"
        else:
            target_status = OfferStatus(offer.status_before_deactivation or "pendiente")
            done_key = "myoffers.activated"
        await service.change_offer_status(
            offer_id=callback_data.id,
            target_status=target_status,
            actor_id=actor.user_id,
            actor_role=UserRole.PRESTADOR,
        )
        await db_session.commit()
        if target is not None:
            await target.answer(t(done_key, actor.language))
            await _show_detail(target, actor, db_session, callback_data.id, callback_data.page)
        await callback.answer()

    # ------------------------------------------------------------------ editar
    @router.callback_query(OfferCb.filter(F.action == "edit"))
    async def cb_edit(
        callback: CallbackQuery,
        callback_data: OfferCb,
        actor: Actor,
        state: FSMContext,
        db_session: AsyncSession,
    ) -> None:
        AuthorizationService.require_active_provider(actor)
        target = callback_message(callback)
        if target is None:
            await callback.answer()
            return
        detail = await OfferQueryService(db_session).get_provider_offer_detail(
            offer_id=callback_data.id, provider_user_id=actor.user_id, actor_role=actor.role
        )
        if OfferStatus(detail.offer.status) not in _EDITABLE:
            await target.answer(t("myoffers.cannot_edit", actor.language))
            await callback.answer()
            return
        values, photos = snapshot_from_version(detail.latest_version)
        await state.clear()
        await state.set_data(
            {
                "mode": MODE_EDIT,
                "offer_id": detail.offer.id,
                "offer_type": detail.offer.offer_type,
                "municipality_id": detail.offer.municipality_id,
                "municipality_name": detail.municipality_name,
                "category_id": detail.offer.category_id,
                "category_name": detail.category_name,
                "values": values,
                "photos": photos,
                "photos_touched": False,
                "prev_status": str(detail.offer.status),
                "step": "name",
            }
        )
        await target.answer(
            t("offer.form.intro_edit", actor.language, name=detail.latest_version.name)
        )
        await _advance(target, state, actor, db_session, None)
        await callback.answer()

    async def _check_duplicate(
        session: AsyncSession, actor: Actor, data: dict[str, Any], name: str
    ) -> None:
        if data.get("municipality_id") is None or not data.get("offer_type"):
            return
        await OfferService(session).check_own_duplicate(
            provider_user_id=actor.user_id,
            actor_role=actor.role,
            offer_type=OfferType(data["offer_type"]),
            municipality_id=int(data["municipality_id"]),
            name=name,
            exclude_offer_id=data.get("offer_id"),
        )

    return router
