"""Servicio de auditoría inalterable (append-only).

Trazabilidad: RF-015, RNF-008, BR-011, HU-07, AC-015.
"""

from typing import Protocol

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.core.enums import ActorType, AuditEntityType


class AuditLogProtocol(Protocol):
    """Contrato público para el registro append-only y consulta de auditoría."""

    async def record(
        self,
        entity_type: AuditEntityType | str,
        entity_id: int,
        from_state: str | None,
        to_state: str,
        actor_type: ActorType | str,
        actor_id: int | None = None,
        reason: str | None = None,
    ) -> AuditLog:
        """Inserta un registro inalterable dentro de la transacción activa."""
        ...

    async def list_recent(self, limit: int = 20) -> list[AuditLog]:
        """Retorna los últimos `limit` cambios registrados (HU-07)."""
        ...


class AuditService:
    """Implementación append-only de auditoría sobre PostgreSQL."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        entity_type: AuditEntityType | str,
        entity_id: int,
        from_state: str | None,
        to_state: str,
        actor_type: ActorType | str,
        actor_id: int | None = None,
        reason: str | None = None,
    ) -> AuditLog:
        """Inserta una fila en `audit_log` dentro de la misma transacción del cambio."""
        entry = AuditLog(
            entity_type=str(entity_type),
            entity_id=entity_id,
            from_state=from_state,
            to_state=to_state,
            actor_type=str(actor_type),
            actor_id=actor_id,
            reason=reason,
        )
        self._session.add(entry)
        await self._session.flush()
        return entry

    async def list_recent(self, limit: int = 20) -> list[AuditLog]:
        """Consulta los últimos `limit` registros de auditoría ordenados del más reciente."""
        stmt = (
            select(AuditLog)
            .order_by(desc(AuditLog.created_at), desc(AuditLog.id))
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
