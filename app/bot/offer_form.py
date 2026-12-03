"""Lógica pura (sin Telegram ni BD) del formulario de ofertas.

Define los pasos por tipo de oferta, la validación de cada campo y la construcción del
contenido enviado al dominio. Trazabilidad: RF-006, RF-017, HU-10, HU-11, HU-25, A2, A6, C1, C6.
"""

import re
from datetime import date, datetime
from typing import Any

from app.core.enums import OfferType
from app.offers.models import MAX_PHOTO_SIZE_BYTES, MAX_PHOTOS_PER_VERSION, OfferVersion
from app.offers.service import OfferContentInput, PhotoInput

MODE_CREATE = "create"
MODE_EDIT = "edit"

MAX_NAME = 255
MAX_DESCRIPTION = 2000
MAX_CONTACT = 255
MAX_MAP_URL = 500
MAX_SCHEDULE = 255
MAX_DURATION = 120
MAX_MEETING_POINT = 255

OPTIONAL_STEPS: frozenset[str] = frozenset({"name_en", "description_en"})
# El horario es obligatorio en alojamientos y restaurantes, y opcional en atractivos y rutas.
OPTIONAL_SCHEDULE_TYPES: frozenset[OfferType] = frozenset({OfferType.ATRACTIVO, OfferType.RUTA})


def is_optional_step(step: str, offer_type: OfferType | str | None) -> bool:
    """Si el paso admite «Omitir» para el tipo de oferta dado."""
    if step in OPTIONAL_STEPS:
        return True
    return step == "schedule" and offer_type in OPTIONAL_SCHEDULE_TYPES
PHOTO_STEP = "photos"
CONFIRM_STEP = "confirm"

_COORD_RE = re.compile(
    r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*(?:,|;|\s)\s*(-?\d{1,3}(?:\.\d+)?)\s*$"
)
_DATE_FORMATS: tuple[str, ...] = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")


class FormInputError(Exception):
    """Entrada inválida de un paso del formulario; `key` es la clave i18n del mensaje."""

    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


def steps_for(mode: str, offer_type: OfferType | None) -> list[str]:
    """Pasos del formulario en orden. Sin tipo definido solo se conoce el primer paso."""
    steps: list[str] = []
    if mode == MODE_CREATE:
        steps.extend(["type", "municipality"])
        if offer_type is None:
            return steps
        steps.append("category")
    elif offer_type is None:
        return steps
    steps.extend(["name", "description", "contact", "location"])
    if offer_type == OfferType.EVENTO:
        steps.extend(["start_date", "end_date"])
    elif offer_type == OfferType.RUTA:
        steps.extend(["duration", "meeting_point", "schedule"])
    else:  # alojamiento, restaurante y atractivo
        steps.append("schedule")
    steps.extend(["name_en", "description_en", PHOTO_STEP, CONFIRM_STEP])
    return steps


def next_step(mode: str, offer_type: OfferType | None, current: str | None) -> str | None:
    """Paso que sigue a `current` (o el primero si `current` es None)."""
    steps = steps_for(mode, offer_type)
    if current is None:
        return steps[0] if steps else None
    if current not in steps:
        # Tras elegir el tipo la lista crece: se continúa tras el último paso conocido.
        full = steps_for(mode, offer_type)
        return full[0] if full else None
    index = steps.index(current)
    return steps[index + 1] if index + 1 < len(steps) else None


def parse_text(value: str | None, *, max_len: int, optional: bool = False) -> str | None:
    """Valida texto libre: obligatorio no vacío y con longitud máxima."""
    cleaned = (value or "").strip()
    if not cleaned:
        if optional:
            return None
        raise FormInputError("offer.err.empty")
    if len(cleaned) > max_len:
        raise FormInputError("offer.err.too_long", max_len=max_len)
    return cleaned


def parse_location(
    text: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> dict[str, Any]:
    """Acepta ubicación de Telegram, `lat,lon` o un enlace http(s) de mapa (decisión 9)."""
    if latitude is not None and longitude is not None:
        _check_coordinates(latitude, longitude)
        return {"latitude": latitude, "longitude": longitude, "map_url": None}
    raw = (text or "").strip()
    if raw.lower().startswith(("http://", "https://")) and " " not in raw:
        if len(raw) > MAX_MAP_URL:
            raise FormInputError("offer.err.too_long", max_len=MAX_MAP_URL)
        return {"latitude": None, "longitude": None, "map_url": raw}
    match = _COORD_RE.match(raw)
    if match is None:
        raise FormInputError("offer.err.location")
    lat, lon = float(match.group(1)), float(match.group(2))
    _check_coordinates(lat, lon)
    return {"latitude": lat, "longitude": lon, "map_url": None}


def _check_coordinates(latitude: float, longitude: float) -> None:
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise FormInputError("offer.err.location")


def parse_date(value: str | None) -> date:
    """Convierte `AAAA-MM-DD` o `DD/MM/AAAA` en fecha; falla con mensaje claro (A6)."""
    raw = (value or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()  # noqa: DTZ007 - fecha sin zona
        except ValueError:
            continue
    raise FormInputError("offer.err.date")


def parse_step(
    step: str,
    *,
    text: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    values: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Valida la entrada del paso y devuelve los campos a fusionar en `values`."""
    current = values or {}
    if step == "name":
        return {"name": parse_text(text, max_len=MAX_NAME)}
    if step == "description":
        return {"description": parse_text(text, max_len=MAX_DESCRIPTION)}
    if step == "contact":
        return {"contact": parse_text(text, max_len=MAX_CONTACT)}
    if step == "location":
        return parse_location(text, latitude, longitude)
    if step == "schedule":
        return {"schedule": parse_text(text, max_len=MAX_SCHEDULE)}
    if step == "duration":
        return {"duration": parse_text(text, max_len=MAX_DURATION)}
    if step == "meeting_point":
        return {"meeting_point": parse_text(text, max_len=MAX_MEETING_POINT)}
    if step == "start_date":
        return {"start_date": parse_date(text).isoformat()}
    if step == "end_date":
        end = parse_date(text)
        start_raw = current.get("start_date")
        if start_raw and end < date.fromisoformat(str(start_raw)):
            raise FormInputError("offer.err.end_before_start")
        return {"end_date": end.isoformat()}
    if step == "name_en":
        return {"name_en": parse_text(text, max_len=MAX_NAME, optional=True)}
    if step == "description_en":
        return {"description_en": parse_text(text, max_len=MAX_DESCRIPTION, optional=True)}
    raise FormInputError("offer.err.empty")


def validate_incoming_photo(current_count: int, file_size: int | None) -> None:
    """Valida una foto recibida: máximo 10 y <= 2 MiB exactos (RF-017, AC-011, C1, C6)."""
    if current_count >= MAX_PHOTOS_PER_VERSION:
        raise FormInputError("offer.err.photo_max", max_photos=MAX_PHOTOS_PER_VERSION)
    if file_size is None or file_size <= 0:
        raise FormInputError("offer.err.photo_unknown_size")
    if file_size > MAX_PHOTO_SIZE_BYTES:
        raise FormInputError("offer.err.photo_size")


def build_content(values: dict[str, Any], photos: list[dict[str, Any]]) -> OfferContentInput:
    """Construye el `OfferContentInput` del dominio desde los valores del formulario."""
    start_raw = values.get("start_date")
    end_raw = values.get("end_date")
    return OfferContentInput(
        name=str(values.get("name") or ""),
        description=str(values.get("description") or ""),
        contact=str(values.get("contact") or ""),
        latitude=values.get("latitude"),
        longitude=values.get("longitude"),
        map_url=values.get("map_url"),
        name_en=values.get("name_en"),
        description_en=values.get("description_en"),
        schedule=values.get("schedule"),
        duration=values.get("duration"),
        meeting_point=values.get("meeting_point"),
        start_date=date.fromisoformat(str(start_raw)) if start_raw else None,
        end_date=date.fromisoformat(str(end_raw)) if end_raw else None,
        photos=tuple(
            PhotoInput(
                telegram_file_id=str(p["file_id"]),
                file_size_bytes=int(p["size"]),
            )
            for p in photos
        ),
    )


def snapshot_from_version(version: OfferVersion) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Valores y fotos de una versión existente para precargar la edición (HU-11)."""
    values: dict[str, Any] = {
        "name": version.name,
        "description": version.description,
        "contact": version.contact,
        "latitude": version.latitude,
        "longitude": version.longitude,
        "map_url": version.map_url,
        "name_en": version.name_en,
        "description_en": version.description_en,
        "schedule": version.schedule,
        "duration": version.duration,
        "meeting_point": version.meeting_point,
        "start_date": version.start_date.isoformat() if version.start_date else None,
        "end_date": version.end_date.isoformat() if version.end_date else None,
    }
    photos = [
        {"file_id": p.telegram_file_id, "size": p.file_size_bytes}
        for p in sorted(version.photos, key=lambda ph: ph.position)
    ]
    return values, photos


def maps_link(latitude: float | None, longitude: float | None, map_url: str | None) -> str | None:
    """Enlace de mapa: URL propia o Google Maps con coordenadas (HU-18, decisión 9)."""
    if latitude is not None and longitude is not None:
        return f"https://www.google.com/maps?q={latitude},{longitude}"
    return map_url or None
