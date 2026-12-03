"""Enumeraciones de dominio trazables a la SPEC v1.0."""

from enum import StrEnum


class UserRole(StrEnum):
    """Roles del sistema (RNF-002)."""

    VISITANTE = "visitante"
    PRESTADOR = "prestador"
    ADMIN = "admin"


class BotChannel(StrEnum):
    """Canales de bot independientes por rol (Fase 4.5)."""

    ADMIN = "admin"
    PROVIDER = "provider"
    VISITOR = "visitor"


class OfferType(StrEnum):
    """Tipos fijos de oferta turística (SPEC §3)."""

    ATRACTIVO = "atractivo"
    ALOJAMIENTO = "alojamiento"
    RESTAURANTE = "restaurante"
    RUTA = "ruta"
    EVENTO = "evento"


class ProviderStatus(StrEnum):
    """Estados del ciclo de vida de un prestador."""

    PENDIENTE = "pendiente"
    APROBADO = "aprobado"
    RECHAZADO = "rechazado"
    SUSPENDIDO = "suspendido"


class TaxonomyStatus(StrEnum):
    """Estados de municipios y categorías."""

    ACTIVO = "activo"
    INACTIVO = "inactivo"


class OfferStatus(StrEnum):
    """Estados de una oferta turística."""

    PENDIENTE = "pendiente"
    APROBADA = "aprobada"
    RECHAZADA = "rechazada"
    SUSPENDIDA = "suspendida"
    DESACTIVADA = "desactivada"


class VersionReviewStatus(StrEnum):
    """Estados de revisión de una versión de oferta (RF-007)."""

    PENDIENTE = "pendiente"
    APROBADA = "aprobada"
    RECHAZADA = "rechazada"
    REEMPLAZADA = "reemplazada"


class EventValidityStatus(StrEnum):
    """Vigencia automática de ofertas tipo evento (RF-009)."""

    ACTIVA = "activa"
    INACTIVA = "inactiva"


class RequestType(StrEnum):
    """Motivo de la solicitud: pedir información o manifestar interés en reservar."""

    INFORMACION = "informacion"
    RESERVA = "reserva"


class RequestStatus(StrEnum):
    """Estados de una solicitud de información/reserva (RF-012, RF-014)."""

    NUEVA = "nueva"
    RESPONDIDA = "respondida"
    CERRADA = "cerrada"


class ActorType(StrEnum):
    """Tipo de actor responsable de una transición o auditoría."""

    ADMIN = "admin"
    PRESTADOR = "prestador"
    VISITANTE = "visitante"
    SISTEMA = "sistema"


class AuditEntityType(StrEnum):
    """Entidades auditables en `audit_log` (RF-015, HU-07)."""

    USER = "user"
    PROVIDER = "provider"
    MUNICIPALITY = "municipality"
    CATEGORY = "category"
    OFFER = "offer"
    OFFER_VERSION = "offer_version"
    REQUEST = "request"
