"""Estados FSM del bot de visitantes (búsqueda y solicitudes)."""

from aiogram.fsm.state import State, StatesGroup


class SearchForm(StatesGroup):
    """Búsqueda guiada: filtros y palabra clave (HU-17)."""

    keyword = State()
    browsing = State()


class RequestForm(StatesGroup):
    """Solicitud de información o interés de reserva (HU-19, HU-20)."""

    reserve_date = State()
    party_size = State()
    message = State()
    share_choice = State()
    confirm = State()
