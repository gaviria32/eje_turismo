"""Utilidades puras de normalización de texto de dominio."""

import re
import unicodedata

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_name(value: str) -> str:
    """Normaliza un nombre a minúsculas, sin tildes y con espacios colapsados (BR-012)."""
    stripped = _WHITESPACE_RE.sub(" ", value.strip())
    decomposed = unicodedata.normalize("NFKD", stripped)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return without_accents.casefold()
