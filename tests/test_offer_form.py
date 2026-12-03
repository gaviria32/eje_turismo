"""Pruebas puras (sin BD) del motor de formularios y validaciones de entrada.

Cubren: RF-006, RF-017, HU-09, HU-10, HU-19, A2, A6, C1, C6, AC-011.
"""

from datetime import date

import pytest
from app.bot.offer_form import (
    MODE_CREATE,
    MODE_EDIT,
    FormInputError,
    build_content,
    maps_link,
    next_step,
    parse_date,
    parse_location,
    parse_step,
    steps_for,
    validate_incoming_photo,
)
from app.bot.registration import (
    RegistrationInputError,
    validate_company,
    validate_email,
    validate_phone,
)
from app.bot.routers.visitor_requests import validate_request_message
from app.core.enums import OfferType
from app.core.exceptions import DomainValidationError
from app.offers.models import MAX_PHOTO_SIZE_BYTES, MAX_PHOTOS_PER_VERSION


def test_steps_create_without_type_only_asks_type_and_municipality() -> None:
    assert steps_for(MODE_CREATE, None) == ["type", "municipality"]
    assert next_step(MODE_CREATE, None, None) == "type"


@pytest.mark.parametrize(
    ("offer_type", "extra"),
    [
        (OfferType.EVENTO, ["start_date", "end_date"]),
        (OfferType.RUTA, ["duration", "meeting_point", "schedule"]),
        (OfferType.ALOJAMIENTO, ["schedule"]),
        (OfferType.RESTAURANTE, ["schedule"]),
        (OfferType.ATRACTIVO, ["schedule"]),
    ],
)
def test_steps_include_type_specific_fields(offer_type: OfferType, extra: list[str]) -> None:
    steps = steps_for(MODE_CREATE, offer_type)
    assert steps[:3] == ["type", "municipality", "category"]
    assert steps[3:7] == ["name", "description", "contact", "location"]
    assert steps[7 : 7 + len(extra)] == extra
    assert steps[-3:] == ["description_en", "photos", "confirm"]


def test_schedule_is_optional_only_for_attractions_and_routes() -> None:
    from app.bot.offer_form import is_optional_step

    assert is_optional_step("schedule", OfferType.ATRACTIVO)
    assert is_optional_step("schedule", "ruta")
    assert not is_optional_step("schedule", OfferType.ALOJAMIENTO)
    assert not is_optional_step("schedule", OfferType.RESTAURANTE)
    assert is_optional_step("name_en", OfferType.ALOJAMIENTO)
    assert not is_optional_step("contact", OfferType.ATRACTIVO)


def test_edit_mode_skips_type_municipality_and_category() -> None:
    steps = steps_for(MODE_EDIT, OfferType.RUTA)
    assert steps[0] == "name"
    assert "municipality" not in steps
    assert next_step(MODE_EDIT, OfferType.RUTA, None) == "name"
    assert next_step(MODE_EDIT, OfferType.RUTA, "confirm") is None


def test_parse_location_accepts_coordinates_url_and_telegram_location() -> None:
    assert parse_location("5.0703, -75.5138") == {
        "latitude": 5.0703,
        "longitude": -75.5138,
        "map_url": None,
    }
    assert parse_location("https://maps.app.goo.gl/abc")["map_url"] == "https://maps.app.goo.gl/abc"
    assert parse_location(latitude=4.5, longitude=-75.6)["latitude"] == 4.5


@pytest.mark.parametrize("raw", ["", "no sé", "200, 10", "5.0 -999", "ftp://x.y", "http://a b"])
def test_parse_location_rejects_invalid(raw: str) -> None:
    with pytest.raises(FormInputError) as exc:
        parse_location(raw)
    assert exc.value.key == "offer.err.location"


def test_parse_date_formats_and_errors() -> None:
    assert parse_date("2030-12-31") == date(2030, 12, 31)
    assert parse_date("31/12/2030") == date(2030, 12, 31)
    for bad in ("", "mañana", "2030-13-40", "32/01/2030"):
        with pytest.raises(FormInputError) as exc:
            parse_date(bad)
        assert exc.value.key == "offer.err.date"


def test_end_date_before_start_is_rejected_a6() -> None:
    values = {"start_date": "2030-06-10"}
    with pytest.raises(FormInputError) as exc:
        parse_step("end_date", text="2030-06-09", values=values)
    assert exc.value.key == "offer.err.end_before_start"
    assert parse_step("end_date", text="2030-06-10", values=values) == {"end_date": "2030-06-10"}


def test_text_fields_validate_required_and_length() -> None:
    with pytest.raises(FormInputError):
        parse_step("name", text="   ")
    with pytest.raises(FormInputError) as exc:
        parse_step("name", text="x" * 256)
    assert exc.value.key == "offer.err.too_long"
    assert parse_step("name_en", text="") == {"name_en": None}
    assert parse_step("description", text="  hola  ") == {"description": "hola"}


def test_photo_limits_c1_c6_ac011() -> None:
    # Exactamente 2 MiB se acepta; 2 MiB + 1 byte se rechaza (C1/C6)
    validate_incoming_photo(0, MAX_PHOTO_SIZE_BYTES)
    with pytest.raises(FormInputError) as exc:
        validate_incoming_photo(0, MAX_PHOTO_SIZE_BYTES + 1)
    assert exc.value.key == "offer.err.photo_size"
    # La décima se acepta; la undécima se rechaza (AC-011)
    validate_incoming_photo(MAX_PHOTOS_PER_VERSION - 1, 1000)
    with pytest.raises(FormInputError) as exc:
        validate_incoming_photo(MAX_PHOTOS_PER_VERSION, 1000)
    assert exc.value.key == "offer.err.photo_max"
    with pytest.raises(FormInputError):
        validate_incoming_photo(0, None)
    with pytest.raises(FormInputError):
        validate_incoming_photo(0, 0)


def test_build_content_maps_values_and_photos() -> None:
    content = build_content(
        {
            "name": "Hotel",
            "description": "Desc",
            "contact": "300",
            "latitude": 5.0,
            "longitude": -75.0,
            "schedule": "24h",
            "start_date": "2030-01-02",
            "end_date": "2030-01-03",
        },
        [{"file_id": "a", "size": 10}, {"file_id": "b", "size": 20}],
    )
    assert content.start_date == date(2030, 1, 2)
    assert content.end_date == date(2030, 1, 3)
    assert [(p.telegram_file_id, p.file_size_bytes) for p in content.photos] == [
        ("a", 10),
        ("b", 20),
    ]


def test_maps_link_prefers_coordinates() -> None:
    assert maps_link(5.0, -75.0, "https://x.y") == "https://www.google.com/maps?q=5.0,-75.0"
    assert maps_link(None, None, "https://x.y") == "https://x.y"
    assert maps_link(None, None, None) is None


def test_registration_validators() -> None:
    assert validate_company("  EcoTours  ") == "EcoTours"
    with pytest.raises(RegistrationInputError):
        validate_company("")
    with pytest.raises(RegistrationInputError):
        validate_company("x" * 256)
    assert validate_phone("+57 300 123 4567") == "+57 300 123 4567"
    for bad_phone in ("123", "abc1234567", "1" * 16):
        with pytest.raises(RegistrationInputError):
            validate_phone(bad_phone)
    assert validate_email("a@b.co") == "a@b.co"
    for bad_email in ("", "sin-arroba", "a@b", "a b@c.com"):
        with pytest.raises(RegistrationInputError):
            validate_email(bad_email)


def test_request_message_limit_500_chars_ac010() -> None:
    assert validate_request_message("x" * 500) == "x" * 500
    with pytest.raises(DomainValidationError) as exc:
        validate_request_message("x" * 501)
    assert exc.value.code == "req.err.too_long"
    with pytest.raises(DomainValidationError) as exc2:
        validate_request_message("   ")
    assert exc2.value.code == "req.err.empty"
