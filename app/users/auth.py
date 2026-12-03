"""Servicio de autorización por canal, rol y estado de prestador (backend, no en el bot).

Trazabilidad: RNF-002, RNF-009, AC-002, AC-014, A1, A8, Fase 4.5.
"""

from collections.abc import Collection
from dataclasses import dataclass

from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.exceptions import (
    DomainError,
    DomainValidationError,
    permission_error,
    provider_status_permission_error,
)

ALLOWED_ROLES_BY_CHANNEL: dict[BotChannel, frozenset[UserRole]] = {
    BotChannel.ADMIN: frozenset({UserRole.ADMIN}),
    BotChannel.PROVIDER: frozenset({UserRole.PRESTADOR, UserRole.VISITANTE}),
    BotChannel.VISITOR: frozenset({UserRole.VISITANTE}),
}


@dataclass(frozen=True, slots=True)
class Actor:
    """Identidad autenticada por `(channel, telegram_id)` e inyectada en los handlers."""

    user_id: int
    telegram_id: int
    role: UserRole
    provider_status: ProviderStatus | None
    language: str | None
    channel: BotChannel = BotChannel.VISITOR


class AuthorizationService:
    """Valida permisos de acceso y políticas por canal en el backend."""

    @staticmethod
    def validate_channel_role(channel: BotChannel, role: UserRole) -> None:
        """Exige que `role` esté permitido en `channel` (Decisión 2)."""
        if role not in ALLOWED_ROLES_BY_CHANNEL[channel]:
            raise DomainValidationError(
                f"El rol '{role}' no está permitido en el canal '{channel}'",
                code="CHANNEL_ROLE_NOT_ALLOWED",
            )

    @staticmethod
    def require_role(actor: Actor, allowed_roles: Collection[UserRole]) -> None:
        """Exige que el actor posea alguno de los roles permitidos; si no, lanza MSG-04."""
        if actor.role not in allowed_roles:
            raise permission_error("MSG-04")

    @staticmethod
    def require_active_provider(actor: Actor) -> None:
        """Exige rol `prestador` con perfil en estado `aprobado` (MSG-01..MSG-04)."""
        if actor.role != UserRole.PRESTADOR or actor.provider_status is None:
            raise permission_error("MSG-04")
        if actor.provider_status != ProviderStatus.APROBADO:
            raise provider_status_permission_error(actor.provider_status)

    @staticmethod
    def require_visitor_for_registration(actor: Actor) -> None:
        """Solo visitantes sin rol previo pueden iniciar autoinscripción."""
        if actor.role != UserRole.VISITANTE:
            raise DomainError("Ya tiene un rol asignado.", code="ALREADY_HAS_ROLE")
