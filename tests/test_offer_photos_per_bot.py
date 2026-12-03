"""Las fotos subidas al bot de prestadores deben verse en los bots admin y visitante.

Telegram solo acepta un `file_id` en el bot que lo generó. Antes, el detalle de una oferta con
fotos fallaba con «Error interno» en los bots admin y visitante.
"""

from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetFile, SendMediaGroup, SendMessage, SendPhoto, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import InputFile
from app.bot.callbacks import OfferAdminCb, SearchCb
from app.core.enums import BotChannel, UserRole
from app.core.i18n import t
from app.offers.models import OfferPhoto
from app.offers.service import OfferService
from sqlalchemy import select

from tests.harness import Harness, RecordingSession
from tests.test_phases_5_to_9 import (  # noqa: F401 - fixtures reutilizadas
    ADMIN,
    ADMIN_TG,
    PROV1_TG,
    PROVIDER,
    VISITOR,
    VISITOR_TG,
    World,
    _create_offer_via_bot,
    db_engine,
    session_factory,
    world,
)


class BotScopedFileIdsSession(RecordingSession):
    """Telegram simulado que, como el real, solo acepta `file_id` del bot que los creó."""

    def __init__(self) -> None:
        super().__init__()
        self.provider_bot_id: int | None = None

    def _check(self, bot: Bot, method: TelegramMethod[Any], media: str | InputFile) -> None:
        if not isinstance(media, str):
            return
        owner_ok = media.startswith(f"up{bot.id}_") or (
            bot.id == self.provider_bot_id and not media.startswith("up")
        )
        if not owner_ok:
            raise TelegramBadRequest(method=method, message="Bad Request: wrong file identifier")

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> TelegramType:
        if isinstance(method, SendPhoto):
            assert isinstance(method.photo, str | InputFile)
            self._check(bot, method, method.photo)
        elif isinstance(method, SendMediaGroup):
            for item in method.media:
                assert isinstance(item.media, str | InputFile)
                self._check(bot, method, item.media)
        elif isinstance(method, GetFile) and bot.id != self.provider_bot_id:
            raise TelegramBadRequest(method=method, message="Bad Request: wrong file_id")
        return await super().make_request(bot, method, timeout=timeout)


def _methods(h: Harness, channel: BotChannel, kind: type) -> list[Any]:
    bot_id = h.bots[channel].id
    return [m for b, m in h.fake.by_bot if b == bot_id and isinstance(m, kind)]


async def test_offer_photos_are_shown_in_admin_and_visitor_bots(
    world: World,  # noqa: F811
) -> None:  # noqa: F811
    fake = BotScopedFileIdsSession()
    h = Harness(world.factory, fake=fake)
    fake.provider_bot_id = h.bots[PROVIDER].id
    w = World(**{**world.__dict__, "h": h})

    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Aurora", photos=2)

    # Admin abre el detalle: las fotos se descargan del bot prestador y se suben al admin
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="detail", id=offer_id).pack())
    admin_texts = h.texts(ADMIN, ADMIN_TG)
    assert t("error.internal", "es") not in admin_texts
    assert t("offer.photos_unavailable", "es") not in admin_texts
    album = _methods(h, ADMIN, SendMediaGroup)[-1]
    assert all(not isinstance(item.media, str) for item in album.media)
    assert len(_methods(h, PROVIDER, GetFile)) == 2

    async with w.factory() as session:
        photos = (
            await session.execute(select(OfferPhoto).order_by(OfferPhoto.position))
        ).scalars().all()
        assert all(p.file_ids_by_channel.get("admin", "").startswith("up") for p in photos)

    # Segunda vez: usa los ids guardados del bot admin, sin volver a descargar
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="detail", id=offer_id).pack())
    album = _methods(h, ADMIN, SendMediaGroup)[-1]
    assert all(isinstance(item.media, str) for item in album.media)
    assert len(_methods(h, PROVIDER, GetFile)) == 2

    # Tras aprobar, el visitante también ve las fotos (con sus propios ids)
    async with w.factory() as session:
        await OfferService(session).review_offer(
            offer_id=offer_id, approve=True, actor_id=w.admin_id, actor_role=UserRole.ADMIN
        )
        await session.commit()
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="detail", value=offer_id).pack())
    visitor_texts = h.texts(VISITOR, VISITOR_TG)
    assert t("error.internal", "es") not in visitor_texts
    assert t("offer.photos_unavailable", "es") not in visitor_texts
    assert _methods(h, VISITOR, SendMediaGroup)
    async with w.factory() as session:
        photos = (await session.execute(select(OfferPhoto))).scalars().all()
        assert all(set(p.file_ids_by_channel) == {"admin", "visitor"} for p in photos)


async def test_offer_detail_still_shown_when_photos_cannot_be_sent(
    world: World,  # noqa: F811
) -> None:
    """Si Telegram no deja mostrar las fotos, se avisa y el detalle se ve igual."""
    fake = BotScopedFileIdsSession()
    h = Harness(world.factory, fake=fake)
    fake.provider_bot_id = h.bots[PROVIDER].id
    w = World(**{**world.__dict__, "h": h})
    offer_id = await _create_offer_via_bot(w, PROV1_TG, "Hotel Sin Fotos", photos=1)

    fake.provider_bot_id = -1  # el bot prestador tampoco puede descargar: fallo total
    await h.press(ADMIN, ADMIN_TG, OfferAdminCb(action="detail", id=offer_id).pack())
    texts = h.texts(ADMIN, ADMIN_TG)
    assert t("offer.photos_unavailable", "es") in texts
    assert t("error.internal", "es") not in texts
    assert any("Hotel Sin Fotos" in tx for tx in texts if isinstance(tx, str))
    assert _methods(h, ADMIN, SendMessage)
