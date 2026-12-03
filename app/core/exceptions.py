"""Excepciones tipadas de dominio con códigos de permiso MSG-01..MSG-04 (SPEC §9)."""

from app.core.enums import ProviderStatus


class DomainError(Exception):
    """Excepción base de reglas de negocio y dominio."""

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class PermissionDeniedError(DomainError):
    """Violación de permisos o estado del prestador/rol (RNF-009, SPEC §9)."""


PERMISSION_MESSAGES: dict[str, str] = {
    "MSG-01": "No tiene permisos; su cuenta está pendiente de aprobación",
    "MSG-02": "No tiene permisos; su registro fue rechazado",
    "MSG-03": "No tiene permisos; su cuenta está suspendida",
    "MSG-04": "Acceso no autorizado",
}


def permission_error(code: str) -> PermissionDeniedError:
    """Construye una excepción `PermissionDeniedError` con el mensaje canónico MSG-0X."""
    return PermissionDeniedError(message=PERMISSION_MESSAGES[code], code=code)


def provider_status_permission_error(status: ProviderStatus) -> PermissionDeniedError:
    """Mapea el estado no aprobado de un prestador a MSG-01 / MSG-02 / MSG-03."""
    mapping = {
        ProviderStatus.PENDIENTE: "MSG-01",
        ProviderStatus.RECHAZADO: "MSG-02",
        ProviderStatus.SUSPENDIDO: "MSG-03",
    }
    code = mapping.get(status, "MSG-04")
    return permission_error(code)


class InvalidTransitionError(DomainError):
    """Transición de estado inválida o ejecutada por un actor no autorizado."""


class OwnershipError(DomainError):
    """Intento de acceso o modificación sobre un recurso de otro prestador (BR-008)."""


class DuplicateOfferError(DomainError):
    """Oferta duplicada del mismo prestador (RF-016, BR-012)."""


class DomainValidationError(DomainError):
    """Error de validación de datos de dominio (fotos, fechas, longitudes, etc.)."""


class EntityNotFoundError(DomainError):
    """Entidad solicitada inexistente."""


class TaxonomyInUseError(DomainError):
    """Intento de eliminar un municipio o categoría con ofertas asociadas (BR-010)."""


class AlreadyProcessedError(InvalidTransitionError):
    """La entidad ya fue procesada concurrentemente por otro administrador."""

    def __init__(self, current_state: str, message: str | None = None) -> None:
        super().__init__(
            message=message or f"Ya procesado (estado actual: {current_state})",
            code="ALREADY_PROCESSED",
        )
        self.current_state = current_state
