"""Estados FSM del bot de prestadores (registro, ofertas y respuesta a solicitudes)."""

from aiogram.fsm.state import State, StatesGroup


class RegisterForm(StatesGroup):
    """Autoinscripción de prestador con /registrar (HU-09)."""

    company_name = State()
    offer_type = State()
    phone = State()
    email = State()
    confirm = State()


class OfferForm(StatesGroup):
    """Creación y edición de ofertas (HU-10, HU-11, HU-25)."""

    collecting = State()
    photos = State()
    confirm = State()


class ReplyForm(StatesGroup):
    """Respuesta del prestador a una solicitud de visitante (HU-13)."""

    waiting_text = State()
    confirm = State()
