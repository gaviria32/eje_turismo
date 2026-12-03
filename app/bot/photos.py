"""Envío de las fotos de una oferta por cualquiera de los 3 bots.

Telegram asigna a cada archivo un `file_id` que **solo es válido en el bot que lo recibió**. Las
fotos llegan por el bot de prestadores, así que los bots admin y visitante no pueden reenviar ese
id: la primera vez descargan la foto con el bot de prestadores, la suben con su propio bot y
guardan el `file_id` resultante en `OfferPhoto.file_ids_by_channel` para las siguientes veces.
"""

import contextlib
from collections.abc import Mapping, Sequence

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import BufferedInputFile, InputMediaPhoto, MediaUnion, Message

from app.core.enums import BotChannel
from app.core.i18n import t
from app.core.logging import get_logger
from app.offers.models import MAX_PHOTOS_PER_VERSION, OfferPhoto

logger = get_logger(__name__)


class PhotoUnavailableError(Exception):
    """La foto no se pudo obtener del bot de prestadores."""


def _ordered(photos: Sequence[OfferPhoto]) -> list[OfferPhoto]:
    return sorted(photos, key=lambda photo: photo.position)[:MAX_PHOTOS_PER_VERSION]


async def _send(target: Message, media: Sequence[str | BufferedInputFile]) -> list[Message]:
    """Envía una foto o un álbum y devuelve los mensajes en el orden de las fotos."""
    if len(media) == 1:
        return [await target.answer_photo(photo=media[0])]
    items: list[MediaUnion] = [InputMediaPhoto(media=item) for item in media]
    return list(await target.answer_media_group(media=items))


async def _upload_from_provider_bot(
    target: Message,
    photos: list[OfferPhoto],
    channel: BotChannel,
    provider_bot: Bot,
) -> None:
    files: list[str | BufferedInputFile] = []
    for photo in photos:
        buffer = await provider_bot.download(photo.telegram_file_id)
        if buffer is None:
            raise PhotoUnavailableError(f"No se pudo descargar la foto {photo.id}")
        files.append(BufferedInputFile(buffer.read(), filename=f"oferta_{photo.id}.jpg"))
    sent = await _send(target, files)
    for photo, message in zip(photos, sent, strict=False):
        if message.photo:
            # Asignar un dict nuevo para que SQLAlchemy detecte el cambio en JSONB.
            photo.file_ids_by_channel = {
                **(photo.file_ids_by_channel or {}),
                channel.value: message.photo[-1].file_id,
            }


async def send_offer_album(
    target: Message,
    photos: Sequence[OfferPhoto],
    *,
    channel: BotChannel,
    bots: Mapping[BotChannel, Bot] | None,
    language: str | None,
) -> None:
    """Muestra las fotos de una oferta en el chat de `target` usando ids válidos para `channel`.

    Nunca lanza errores de Telegram: si las fotos no se pueden mostrar se avisa con un texto y
    el detalle de la oferta (que se envía después) se ve igual.
    """
    ordered = _ordered(photos)
    if not ordered:
        return
    try:
        if channel == BotChannel.PROVIDER:
            await _send(target, [photo.telegram_file_id for photo in ordered])
            return

        cached = [(photo.file_ids_by_channel or {}).get(channel.value) for photo in ordered]
        if all(cached):
            try:
                await _send(target, [str(file_id) for file_id in cached])
                return
            except TelegramBadRequest:
                # Id guardado inválido (p. ej. se cambió el token del bot): se vuelve a subir.
                logger.info(
                    "file_id en caché inválido, se vuelve a subir la foto",
                    extra={"event": "photo_cache_invalid", "channel": channel.value},
                )

        if bots is None or BotChannel.PROVIDER not in bots:
            raise PhotoUnavailableError("Bot de prestadores no disponible")
        await _upload_from_provider_bot(target, ordered, channel, bots[BotChannel.PROVIDER])
    except (TelegramAPIError, PhotoUnavailableError) as exc:
        logger.warning(
            "No se pudieron mostrar las fotos de la oferta",
            extra={
                "event": "offer_photos_failed",
                "channel": channel.value,
                "error_type": type(exc).__name__,
            },
        )
        with contextlib.suppress(TelegramAPIError):
            await target.answer(t("offer.photos_unavailable", language))
