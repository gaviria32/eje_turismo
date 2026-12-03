"""Planificador APScheduler: vigencia de eventos (RF-009, HU-22) y limpieza de FSM.

Trazabilidad: RF-009, BR-009, AC-006, C2, RNF-006, RNF-007.
"""

from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.fsm_storage import PostgresFSMStorage
from app.core.logging import get_logger
from app.offers.service import OfferService

logger = get_logger(__name__)

# Clave del advisory lock de PostgreSQL: evita que varias réplicas ejecuten el job a la vez.
EXPIRE_EVENTS_LOCK_KEY = 7_340_001


class SchedulerServiceProtocol(Protocol):
    """Contrato público para el ciclo de vida del planificador de tareas."""

    def start(self) -> None:
        """Inicia el planificador y registra los jobs configurados."""
        ...

    def shutdown(self) -> None:
        """Detiene el planificador de forma ordenada."""
        ...

    async def expire_past_events(self) -> int:
        """Marca como inactivos los eventos vencidos y retorna el total actualizado."""
        ...


class SchedulerService:
    """Ejecuta el job diario de eventos vencidos a las 00:00 `America/Bogota`."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        timezone: str = "America/Bogota",
        fsm_storage: PostgresFSMStorage | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tz = ZoneInfo(timezone)
        self._fsm_storage = fsm_storage
        self._scheduler = AsyncIOScheduler(timezone=self._tz)

    def start(self) -> None:
        """Registra los jobs e inicia el planificador (requiere un event loop activo)."""
        self._scheduler.add_job(
            self.expire_past_events,
            CronTrigger(hour=0, minute=0, timezone=self._tz),
            id="expire_events",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )
        if self._fsm_storage is not None:
            self._scheduler.add_job(
                self._fsm_storage.cleanup_expired,
                CronTrigger(minute=15, timezone=self._tz),
                id="cleanup_fsm",
                replace_existing=True,
                coalesce=True,
                max_instances=1,
            )
        self._scheduler.start()
        logger.info("Planificador iniciado", extra={"event": "scheduler_started"})

    def shutdown(self) -> None:
        """Detiene el planificador sin esperar jobs en curso."""
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("Planificador detenido", extra={"event": "scheduler_stopped"})

    def today_bogota(self) -> date:
        """Fecha de negocio actual en la zona horaria configurada."""
        return datetime.now(self._tz).date()

    async def expire_past_events(self, today: date | None = None) -> int:
        """Pone en vigencia `inactiva` los eventos con `end_date < hoy` (el estado no cambia)."""
        reference = today or self.today_bogota()
        async with self._session_factory() as session:
            locked: bool = (
                await session.execute(
                    text("SELECT pg_try_advisory_xact_lock(:key)"),
                    {"key": EXPIRE_EVENTS_LOCK_KEY},
                )
            ).scalar_one()
            if not locked:
                logger.info(
                    "Job de eventos omitido: otra réplica lo está ejecutando",
                    extra={"event": "expire_events_skipped"},
                )
                return 0
            updated = await OfferService(session).expire_past_events(reference)
            await session.commit()
        logger.info(
            "Eventos vencidos ocultados",
            extra={"event": "expire_events_done", "updated": updated, "reference": str(reference)},
        )
        return updated
