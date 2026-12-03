"""Registro centralizado de modelos ORM para autodescubrimiento de Alembic."""

from app.ai.models import AIConversation
from app.audit.models import AuditLog
from app.bot.models import FSMState
from app.offers.models import Offer, OfferPhoto, OfferVersion
from app.offers.requests.models import TouristRequest
from app.offers.taxonomy.models import Category, Municipality
from app.offers.views import OfferView
from app.users.models import ProviderProfile, User

__all__ = [
    "AIConversation",
    "AuditLog",
    "Category",
    "FSMState",
    "Municipality",
    "Offer",
    "OfferPhoto",
    "OfferVersion",
    "OfferView",
    "ProviderProfile",
    "TouristRequest",
    "User",
]
