"""Consistencia del catálogo i18n: es/en completos, mismos placeholders y claves usadas existen."""

import re
import string
from pathlib import Path

import pytest
from app.core.i18n import CATALOG
from app.core.i18n_extra import EXTRA

APP_DIR = Path(__file__).resolve().parents[1] / "app"
_KEY_CALL = re.compile(r"""\bt\(\s*["']([A-Za-z0-9_.\-]+)["']""")


def _fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


@pytest.mark.parametrize("key", sorted(EXTRA))
def test_extra_entries_have_both_languages_with_same_placeholders(key: str) -> None:
    es, en = EXTRA[key]
    assert es.strip() and en.strip()
    assert _fields(es) == _fields(en), f"Placeholders distintos en {key}"


def test_every_extra_key_is_merged_into_catalog() -> None:
    for key, (es, en) in EXTRA.items():
        assert CATALOG[key] == {"es": es, "en": en}


def test_every_literal_translation_key_used_in_code_exists() -> None:
    missing: dict[str, str] = {}
    for path in APP_DIR.rglob("*.py"):
        for key in _KEY_CALL.findall(path.read_text(encoding="utf-8")):
            if key not in CATALOG:
                missing[key] = str(path.relative_to(APP_DIR))
    assert not missing, f"Claves i18n inexistentes: {missing}"


def test_status_keys_exist_for_every_offer_request_and_provider_state() -> None:
    from app.core.enums import OfferStatus, ProviderStatus, RequestStatus

    for enum_cls in (OfferStatus, ProviderStatus, RequestStatus):
        for member in enum_cls:
            assert f"status.{member.value}" in CATALOG, member


def test_every_command_has_a_description_in_both_languages() -> None:
    from app.bot.commands import get_command_names_for_actor
    from app.core.enums import BotChannel, ProviderStatus, UserRole
    from app.users.auth import Actor

    actors = [
        Actor(1, 1, UserRole.ADMIN, None, "es", BotChannel.ADMIN),
        Actor(2, 2, UserRole.PRESTADOR, ProviderStatus.APROBADO, "es", BotChannel.PROVIDER),
        Actor(3, 3, UserRole.VISITANTE, None, "es", BotChannel.PROVIDER),
        Actor(4, 4, UserRole.VISITANTE, None, "es", BotChannel.VISITOR),
    ]
    for actor in actors:
        for cmd in get_command_names_for_actor(actor):
            assert f"cmd.desc.{cmd}" in CATALOG, cmd
