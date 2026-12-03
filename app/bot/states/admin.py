"""Estados FSM del panel de administración."""

from aiogram.fsm.state import State, StatesGroup


class MunicipalityForm(StatesGroup):
    """Flujo conversacional para crear, editar o cambiar estado de municipios."""

    waiting_create_name = State()
    waiting_create_description = State()
    waiting_edit_name = State()
    waiting_edit_description = State()
    waiting_toggle_reason = State()
    waiting_toggle_confirm = State()
    waiting_delete_confirm = State()


class CategoryForm(StatesGroup):
    """Flujo conversacional para crear, editar o cambiar estado de categorías."""

    waiting_create_type = State()
    waiting_create_name = State()
    waiting_create_description = State()
    waiting_edit_name = State()
    waiting_edit_description = State()
    waiting_toggle_reason = State()
    waiting_toggle_confirm = State()
    waiting_delete_confirm = State()


class ProviderReasonForm(StatesGroup):
    """Flujo de confirmación/motivo para aprobar, rechazar, suspender o reactivar."""

    waiting_reason = State()
    waiting_confirm = State()


class RoleForm(StatesGroup):
    """Flujo de asignación/revocación de roles por `telegram_id` (HU-27)."""

    waiting_telegram_id = State()
    waiting_role_choice = State()
    waiting_reason = State()
    waiting_confirm = State()


class OfferReviewForm(StatesGroup):
    """Revisión de ofertas por el administrador: motivo y confirmación (HU-05, HU-06)."""

    waiting_reason = State()
    waiting_confirm = State()
