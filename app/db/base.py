"""Base declarativa SQLAlchemy 2.x para los modelos de dominio (Fase 2)."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Clase base para los modelos ORM del proyecto."""
