"""Máquinas de estado puras (sin dependencias de BD) con tabla de transiciones y actores."""

from app.core.enums import (
    ActorType,
    OfferStatus,
    ProviderStatus,
    RequestStatus,
    TaxonomyStatus,
    VersionReviewStatus,
)
from app.core.exceptions import InvalidTransitionError

# Tabla: (estado_origen, estado_destino) -> conjunto de actores permitidos
PROVIDER_TRANSITIONS: dict[tuple[ProviderStatus, ProviderStatus], frozenset[ActorType]] = {
    (ProviderStatus.PENDIENTE, ProviderStatus.APROBADO): frozenset({ActorType.ADMIN}),
    (ProviderStatus.PENDIENTE, ProviderStatus.RECHAZADO): frozenset({ActorType.ADMIN}),
    (ProviderStatus.APROBADO, ProviderStatus.SUSPENDIDO): frozenset({ActorType.ADMIN}),
    (ProviderStatus.SUSPENDIDO, ProviderStatus.APROBADO): frozenset({ActorType.ADMIN}),
    (ProviderStatus.RECHAZADO, ProviderStatus.APROBADO): frozenset({ActorType.ADMIN}),
}

OFFER_TRANSITIONS: dict[tuple[OfferStatus, OfferStatus], frozenset[ActorType]] = {
    (OfferStatus.PENDIENTE, OfferStatus.APROBADA): frozenset({ActorType.ADMIN}),
    (OfferStatus.PENDIENTE, OfferStatus.RECHAZADA): frozenset({ActorType.ADMIN}),
    (OfferStatus.APROBADA, OfferStatus.SUSPENDIDA): frozenset({ActorType.ADMIN}),
    (OfferStatus.SUSPENDIDA, OfferStatus.APROBADA): frozenset({ActorType.ADMIN}),
    (OfferStatus.RECHAZADA, OfferStatus.PENDIENTE): frozenset({ActorType.PRESTADOR}),
    (OfferStatus.PENDIENTE, OfferStatus.DESACTIVADA): frozenset({ActorType.PRESTADOR}),
    (OfferStatus.APROBADA, OfferStatus.DESACTIVADA): frozenset({ActorType.PRESTADOR}),
    (OfferStatus.DESACTIVADA, OfferStatus.PENDIENTE): frozenset({ActorType.PRESTADOR}),
    (OfferStatus.DESACTIVADA, OfferStatus.APROBADA): frozenset({ActorType.PRESTADOR}),
}

VERSION_TRANSITIONS: dict[
    tuple[VersionReviewStatus, VersionReviewStatus], frozenset[ActorType]
] = {
    (VersionReviewStatus.PENDIENTE, VersionReviewStatus.APROBADA): frozenset({ActorType.ADMIN}),
    (VersionReviewStatus.PENDIENTE, VersionReviewStatus.RECHAZADA): frozenset({ActorType.ADMIN}),
    (VersionReviewStatus.PENDIENTE, VersionReviewStatus.REEMPLAZADA): frozenset(
        {ActorType.PRESTADOR, ActorType.SISTEMA}
    ),
    (VersionReviewStatus.APROBADA, VersionReviewStatus.REEMPLAZADA): frozenset(
        {ActorType.ADMIN, ActorType.SISTEMA}
    ),
}

REQUEST_TRANSITIONS: dict[tuple[RequestStatus, RequestStatus], frozenset[ActorType]] = {
    (RequestStatus.NUEVA, RequestStatus.RESPONDIDA): frozenset({ActorType.PRESTADOR}),
    (RequestStatus.RESPONDIDA, RequestStatus.CERRADA): frozenset({ActorType.PRESTADOR}),
}

TAXONOMY_TRANSITIONS: dict[tuple[TaxonomyStatus, TaxonomyStatus], frozenset[ActorType]] = {
    (TaxonomyStatus.ACTIVO, TaxonomyStatus.INACTIVO): frozenset({ActorType.ADMIN}),
    (TaxonomyStatus.INACTIVO, TaxonomyStatus.ACTIVO): frozenset({ActorType.ADMIN}),
}


def validate_transition[StateT](
    transitions: dict[tuple[StateT, StateT], frozenset[ActorType]],
    current_state: StateT,
    target_state: StateT,
    actor_type: ActorType,
) -> StateT:
    """Valida que la transición exista y que el actor esté autorizado para ejecutarla."""
    allowed_actors = transitions.get((current_state, target_state))
    if allowed_actors is None:
        raise InvalidTransitionError(
            f"Transición no permitida: {current_state} -> {target_state}"
        )
    if actor_type not in allowed_actors:
        raise InvalidTransitionError(
            f"Actor '{actor_type}' no autorizado para {current_state} -> {target_state}"
        )
    return target_state


def validate_offer_transition(
    current_state: OfferStatus,
    target_state: OfferStatus,
    actor_type: ActorType,
    status_before_deactivation: OfferStatus | None = None,
) -> OfferStatus:
    """Valida transición de oferta incluyendo restauración exacta al reactivar (HU-12)."""
    validate_transition(OFFER_TRANSITIONS, current_state, target_state, actor_type)
    if (
        current_state == OfferStatus.DESACTIVADA
        and status_before_deactivation is not None
        and target_state != status_before_deactivation
    ):
        raise InvalidTransitionError(
            "Al activar una oferta desactivada debe volver exactamente a "
            f"'{status_before_deactivation}'"
        )
    if current_state == OfferStatus.DESACTIVADA and status_before_deactivation is None:
        raise InvalidTransitionError(
            "No existe estado previo registrado para reactivar la oferta"
        )
    return target_state
