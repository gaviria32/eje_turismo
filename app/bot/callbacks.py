"""Fábricas tipadas de CallbackData (máx. 64 bytes, sin PII)."""

from aiogram.filters.callback_data import CallbackData


class AdminNavCb(CallbackData, prefix="adm"):
    """Navegación principal del panel de administración."""

    section: str
    action: str = "list"
    page: int = 1


class MunCb(CallbackData, prefix="mun"):
    """Acciones sobre municipios."""

    action: str
    id: int = 0
    page: int = 1


class CatCb(CallbackData, prefix="cat"):
    """Acciones sobre categorías."""

    action: str
    id: int = 0
    offer_type: str = "all"
    page: int = 1


class ProvCb(CallbackData, prefix="prv"):
    """Acciones sobre prestadores."""

    action: str
    id: int = 0
    status: str = "all"
    page: int = 1


class RoleCb(CallbackData, prefix="rol"):
    """Acciones sobre asignación/revocación de roles por canal."""

    action: str
    user_id: int = 0
    channel: str = ""
    role: str = ""


class ReasonCb(CallbackData, prefix="rsn"):
    """Botones de omisión o confirmación en paso de motivo opcional."""

    action: str


class FormCb(CallbackData, prefix="frm"):
    """Botones de formularios conversacionales (tipo, municipio, categoría, omitir, etc.)."""

    action: str
    value: str = ""


class OfferCb(CallbackData, prefix="ofr"):
    """Acciones del prestador sobre sus ofertas (listar, ver, editar, desactivar, activar)."""

    action: str
    id: int = 0
    page: int = 1


class OfferAdminCb(CallbackData, prefix="aof"):
    """Acciones del administrador sobre la revisión de ofertas."""

    action: str
    id: int = 0
    status: str = "pending"
    page: int = 1


class SearchCb(CallbackData, prefix="sch"):
    """Navegación de búsqueda del visitante (municipio, tipo, categoría, páginas, detalle)."""

    action: str
    value: int = 0
    page: int = 1


class TownCb(CallbackData, prefix="twn"):
    """Guía de municipios del visitante (lista, ficha y ofertas del municipio)."""

    action: str
    id: int = 0
    kind: str = ""


class RequestCb(CallbackData, prefix="req"):
    """Acciones sobre solicitudes (visitante: crear; prestador: ver, responder, cerrar)."""

    action: str
    id: int = 0
    page: int = 1
