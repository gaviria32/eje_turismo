"""Validaciones puras del registro de prestadores (HU-09, A1)."""

import re

MAX_COMPANY = 255
_PHONE_CHARS = re.compile(r"^\+?[0-9 ()\-]+$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


class RegistrationInputError(Exception):
    """Entrada inválida del registro; `key` es la clave i18n del mensaje."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def validate_company(value: str | None) -> str:
    """Nombre de empresa obligatorio de hasta 255 caracteres."""
    cleaned = (value or "").strip()
    if not cleaned or len(cleaned) > MAX_COMPANY:
        raise RegistrationInputError("reg.err.company")
    return cleaned


def validate_phone(value: str | None) -> str:
    """Teléfono con 7 a 15 dígitos; admite +, espacios, paréntesis y guiones."""
    cleaned = (value or "").strip()
    digits = re.sub(r"\D", "", cleaned)
    if not _PHONE_CHARS.match(cleaned) or not 7 <= len(digits) <= 15:
        raise RegistrationInputError("reg.err.phone")
    return cleaned


def validate_email(value: str | None) -> str:
    """Correo electrónico con formato básico válido (máx. 255 caracteres)."""
    cleaned = (value or "").strip()
    if len(cleaned) > 255 or not _EMAIL.match(cleaned):
        raise RegistrationInputError("reg.err.email")
    return cleaned
