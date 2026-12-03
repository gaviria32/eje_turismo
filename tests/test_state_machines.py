"""Pruebas unitarias para las máquinas de estado puras (sin base de datos)."""

import pytest
from app.core.enums import (
    ActorType,
    OfferStatus,
    ProviderStatus,
    RequestStatus,
    TaxonomyStatus,
    VersionReviewStatus,
)
from app.core.exceptions import InvalidTransitionError
from app.core.state_machines import (
    PROVIDER_TRANSITIONS,
    REQUEST_TRANSITIONS,
    TAXONOMY_TRANSITIONS,
    VERSION_TRANSITIONS,
    validate_offer_transition,
    validate_transition,
)


@pytest.mark.parametrize(
    ("current", "target", "actor"),
    [
        (ProviderStatus.PENDIENTE, ProviderStatus.APROBADO, ActorType.ADMIN),
        (ProviderStatus.PENDIENTE, ProviderStatus.RECHAZADO, ActorType.ADMIN),
        (ProviderStatus.APROBADO, ProviderStatus.SUSPENDIDO, ActorType.ADMIN),
        (ProviderStatus.SUSPENDIDO, ProviderStatus.APROBADO, ActorType.ADMIN),
        (ProviderStatus.RECHAZADO, ProviderStatus.APROBADO, ActorType.ADMIN),
    ],
)
def test_provider_valid_transitions(
    current: ProviderStatus,
    target: ProviderStatus,
    actor: ActorType,
) -> None:
    assert validate_transition(PROVIDER_TRANSITIONS, current, target, actor) == target


@pytest.mark.parametrize(
    ("current", "target", "actor"),
    [
        (ProviderStatus.PENDIENTE, ProviderStatus.APROBADO, ActorType.PRESTADOR),
        (ProviderStatus.APROBADO, ProviderStatus.PENDIENTE, ActorType.ADMIN),
        (ProviderStatus.PENDIENTE, ProviderStatus.SUSPENDIDO, ActorType.ADMIN),
        (ProviderStatus.SUSPENDIDO, ProviderStatus.RECHAZADO, ActorType.ADMIN),
    ],
)
def test_provider_invalid_transitions(
    current: ProviderStatus,
    target: ProviderStatus,
    actor: ActorType,
) -> None:
    with pytest.raises(InvalidTransitionError):
        validate_transition(PROVIDER_TRANSITIONS, current, target, actor)


@pytest.mark.parametrize(
    ("current", "target", "actor", "prev_before_deact"),
    [
        (OfferStatus.PENDIENTE, OfferStatus.APROBADA, ActorType.ADMIN, None),
        (OfferStatus.PENDIENTE, OfferStatus.RECHAZADA, ActorType.ADMIN, None),
        (OfferStatus.APROBADA, OfferStatus.SUSPENDIDA, ActorType.ADMIN, None),
        (OfferStatus.SUSPENDIDA, OfferStatus.APROBADA, ActorType.ADMIN, None),
        (OfferStatus.RECHAZADA, OfferStatus.PENDIENTE, ActorType.PRESTADOR, None),
        (OfferStatus.PENDIENTE, OfferStatus.DESACTIVADA, ActorType.PRESTADOR, None),
        (OfferStatus.APROBADA, OfferStatus.DESACTIVADA, ActorType.PRESTADOR, None),
        (
            OfferStatus.DESACTIVADA,
            OfferStatus.PENDIENTE,
            ActorType.PRESTADOR,
            OfferStatus.PENDIENTE,
        ),
        (OfferStatus.DESACTIVADA, OfferStatus.APROBADA, ActorType.PRESTADOR, OfferStatus.APROBADA),
    ],
)
def test_offer_valid_transitions(
    current: OfferStatus,
    target: OfferStatus,
    actor: ActorType,
    prev_before_deact: OfferStatus | None,
) -> None:
    result = validate_offer_transition(current, target, actor, prev_before_deact)
    assert result == target


@pytest.mark.parametrize(
    ("current", "target", "actor", "prev_before_deact"),
    [
        (OfferStatus.PENDIENTE, OfferStatus.APROBADA, ActorType.PRESTADOR, None),
        (OfferStatus.RECHAZADA, OfferStatus.PENDIENTE, ActorType.ADMIN, None),
        (OfferStatus.APROBADA, OfferStatus.DESACTIVADA, ActorType.ADMIN, None),
        (OfferStatus.DESACTIVADA, OfferStatus.APROBADA, ActorType.PRESTADOR, OfferStatus.PENDIENTE),
        (OfferStatus.DESACTIVADA, OfferStatus.PENDIENTE, ActorType.PRESTADOR, OfferStatus.APROBADA),
    ],
)
def test_offer_invalid_transitions(
    current: OfferStatus,
    target: OfferStatus,
    actor: ActorType,
    prev_before_deact: OfferStatus | None,
) -> None:
    with pytest.raises(InvalidTransitionError):
        validate_offer_transition(current, target, actor, prev_before_deact)


def test_version_request_and_taxonomy_transitions() -> None:
    assert (
        validate_transition(
            VERSION_TRANSITIONS,
            VersionReviewStatus.PENDIENTE,
            VersionReviewStatus.APROBADA,
            ActorType.ADMIN,
        )
        == VersionReviewStatus.APROBADA
    )
    assert (
        validate_transition(
            REQUEST_TRANSITIONS,
            RequestStatus.NUEVA,
            RequestStatus.RESPONDIDA,
            ActorType.PRESTADOR,
        )
        == RequestStatus.RESPONDIDA
    )
    assert (
        validate_transition(
            TAXONOMY_TRANSITIONS,
            TaxonomyStatus.ACTIVO,
            TaxonomyStatus.INACTIVO,
            ActorType.ADMIN,
        )
        == TaxonomyStatus.INACTIVO
    )
    with pytest.raises(InvalidTransitionError):
        validate_transition(
            REQUEST_TRANSITIONS,
            RequestStatus.NUEVA,
            RequestStatus.CERRADA,
            ActorType.PRESTADOR,
        )
    with pytest.raises(InvalidTransitionError):
        validate_transition(
            TAXONOMY_TRANSITIONS,
            TaxonomyStatus.ACTIVO,
            TaxonomyStatus.INACTIVO,
            ActorType.PRESTADOR,
        )
