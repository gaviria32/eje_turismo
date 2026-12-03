"""Validación de `initData` de Telegram Mini Apps (firma HMAC con el token de cada bot).

Telegram firma los datos de inicio de la Mini App con el token del bot que la abrió. Solo los
datos validados aquí identifican al usuario; `initDataUnsafe` del navegador nunca se usa.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from aiogram.utils.web_app import safe_parse_webapp_init_data

# La página pide los datos al abrirse; una firma más vieja que esto se rechaza.
MAX_INIT_DATA_AGE = timedelta(hours=24)


class InvalidInitDataError(Exception):
    """`initData` ausente, alterado, firmado por otro bot o caducado."""


@dataclass(frozen=True, slots=True)
class MiniAppUser:
    """Usuario de Telegram autenticado por la firma de la Mini App."""

    telegram_id: int
    first_name: str
    language_code: str | None


def validate_init_data(
    init_data: str,
    bot_token: str,
    *,
    now: datetime | None = None,
    max_age: timedelta = MAX_INIT_DATA_AGE,
) -> MiniAppUser:
    """Verifica firma y antigüedad de `initData` y devuelve el usuario que abrió la Mini App."""
    if not init_data:
        raise InvalidInitDataError("Falta initData")
    try:
        parsed = safe_parse_webapp_init_data(token=bot_token, init_data=init_data)
    except ValueError as exc:
        raise InvalidInitDataError("Firma de initData inválida") from exc
    if parsed.user is None:
        raise InvalidInitDataError("initData sin usuario")
    auth_date = parsed.auth_date
    if auth_date.tzinfo is None:
        auth_date = auth_date.replace(tzinfo=UTC)
    if (now or datetime.now(UTC)) - auth_date > max_age:
        raise InvalidInitDataError("initData caducado")
    return MiniAppUser(
        telegram_id=parsed.user.id,
        first_name=parsed.user.first_name,
        language_code=parsed.user.language_code,
    )
