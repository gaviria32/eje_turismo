"""Almacenamiento FSM de aiogram 3.x respaldado en PostgreSQL con expiración de 24 h."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.models import FSMState

DEFAULT_FSM_TTL = timedelta(hours=24)


def build_storage_key(key: StorageKey) -> str:
    """Construye la clave única determinística para `fsm_states`."""
    parts = [
        str(key.bot_id),
        str(key.chat_id),
        str(key.user_id),
        key.destiny,
    ]
    if key.thread_id is not None:
        parts.append(f"t:{key.thread_id}")
    if key.business_connection_id is not None:
        parts.append(f"b:{key.business_connection_id}")
    return ":".join(parts)


class PostgresFSMStorage(BaseStorage):
    """Persiste estado y datos FSM en PostgreSQL para sobrevivir reinicios y réplicas."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ttl: timedelta = DEFAULT_FSM_TTL,
    ) -> None:
        self._session_factory = session_factory
        self._ttl = ttl

    async def _get_valid_record(
        self,
        session: AsyncSession,
        raw_key: str,
    ) -> FSMState | None:
        record = await session.get(FSMState, raw_key)
        if record is None:
            return None
        cutoff = datetime.now(UTC) - self._ttl
        if record.updated_at < cutoff:
            await session.execute(delete(FSMState).where(FSMState.key == raw_key))
            await session.commit()
            return None
        return record

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        raw_key = build_storage_key(key)
        resolved_state = state.state if isinstance(state, State) else state
        now = datetime.now(UTC)
        async with self._session_factory() as session:
            stmt = (
                pg_insert(FSMState)
                .values(key=raw_key, state=resolved_state, data={}, updated_at=now)
                .on_conflict_do_update(
                    index_elements=[FSMState.key],
                    set_={"state": resolved_state, "updated_at": now},
                )
            )
            await session.execute(stmt)
            await session.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        raw_key = build_storage_key(key)
        async with self._session_factory() as session:
            record = await self._get_valid_record(session, raw_key)
            return record.state if record is not None else None

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        raw_key = build_storage_key(key)
        payload = dict(data)
        now = datetime.now(UTC)
        async with self._session_factory() as session:
            stmt = (
                pg_insert(FSMState)
                .values(key=raw_key, state=None, data=payload, updated_at=now)
                .on_conflict_do_update(
                    index_elements=[FSMState.key],
                    set_={"data": payload, "updated_at": now},
                )
            )
            await session.execute(stmt)
            await session.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        raw_key = build_storage_key(key)
        async with self._session_factory() as session:
            record = await self._get_valid_record(session, raw_key)
            if record is None:
                return {}
            return dict(record.data)

    async def update_data_locked(
        self,
        key: StorageKey,
        updater: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> dict[str, Any]:
        """Lee, transforma y guarda los datos FSM bajo bloqueo de fila (`SELECT ... FOR UPDATE`).

        Serializa actualizaciones concurrentes del mismo usuario (p. ej. las fotos de un álbum,
        que Telegram entrega como updates paralelos). Si `updater` lanza, no se guarda nada.
        """
        raw_key = build_storage_key(key)
        now = datetime.now(UTC)
        async with self._session_factory() as session:
            await session.execute(
                pg_insert(FSMState)
                .values(key=raw_key, state=None, data={}, updated_at=now)
                .on_conflict_do_nothing(index_elements=[FSMState.key])
            )
            record = (
                await session.execute(
                    select(FSMState).where(FSMState.key == raw_key).with_for_update()
                )
            ).scalar_one()
            expired = record.updated_at < now - self._ttl
            current: dict[str, Any] = {} if expired else dict(record.data)
            new_data = updater(current)
            record.data = dict(new_data)
            record.updated_at = now
            await session.commit()
            return dict(new_data)

    async def cleanup_expired(self) -> int:
        """Elimina estados inactivos con antigüedad mayor al TTL configurado."""
        cutoff = datetime.now(UTC) - self._ttl
        async with self._session_factory() as session:
            result = await session.execute(
                delete(FSMState).where(FSMState.updated_at < cutoff).returning(FSMState.key)
            )
            deleted = len(result.scalars().all())
            await session.commit()
            return deleted

    async def list_keys(self) -> list[str]:
        """Lista claves activas (útil para diagnóstico y pruebas)."""
        async with self._session_factory() as session:
            result = await session.execute(select(FSMState.key))
            return list(result.scalars().all())

    async def close(self) -> None:
        return None


async def atomic_update_data(
    state: FSMContext,
    updater: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Actualiza los datos del FSM de forma atómica cuando el almacenamiento lo permite."""
    if isinstance(state.storage, PostgresFSMStorage):
        return await state.storage.update_data_locked(state.key, updater)
    new_data = updater(await state.get_data())
    await state.set_data(new_data)
    return new_data
