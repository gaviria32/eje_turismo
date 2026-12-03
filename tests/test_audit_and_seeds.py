"""Pruebas de auditoría inmutable (trigger PostgreSQL), atomicidad y semillas idempotentes."""

import os
from collections.abc import AsyncIterator

import pytest
from app.audit.models import AuditLog
from app.audit.service import AuditService
from app.core.enums import (
    ActorType,
    AuditEntityType,
    BotChannel,
    ProviderStatus,
    UserRole,
)
from app.db.seeds import INITIAL_CATEGORIES, INITIAL_MUNICIPALITIES, seed_initial_data
from app.db.session import create_db_engine, create_session_factory
from app.offers.taxonomy.models import Category, Municipality
from app.users.models import User
from app.users.service import UserService
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/eje_turismo_test",
)


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_db_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE requests, offer_photos, offer_versions, offers, "
                "categories, municipalities, provider_profiles, users RESTART IDENTITY CASCADE"
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
async def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(db_engine)


async def test_audit_log_records_transition_and_blocks_update_delete(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        audit = AuditService(session)
        entry = await audit.record(
            entity_type=AuditEntityType.PROVIDER,
            entity_id=999,
            from_state=ProviderStatus.PENDIENTE,
            to_state=ProviderStatus.APROBADO,
            actor_type=ActorType.ADMIN,
            actor_id=1,
            reason="Verificado",
        )
        await session.commit()
        entry_id = entry.id

        recent = await audit.list_recent(limit=20)
        assert any(row.id == entry_id and row.reason == "Verificado" for row in recent)

    async with session_factory() as session:
        with pytest.raises(DBAPIError):
            await session.execute(
                text("UPDATE audit_log SET reason = 'alterado' WHERE id = :id"),
                {"id": entry_id},
            )
        await session.rollback()

    async with session_factory() as session:
        with pytest.raises(DBAPIError):
            await session.execute(
                text("DELETE FROM audit_log WHERE id = :id"),
                {"id": entry_id},
            )
        await session.rollback()


async def test_audit_and_state_change_are_atomic(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        admin = User(
            telegram_id=888001,
            role=UserRole.ADMIN,
            language="es",
            public_name="Admin Atom",
        )
        session.add(admin)
        await session.flush()

        users = UserService(session)
        profile = await users.register_provider(
            telegram_id=888002,
            public_name="Prestador Atom",
            username=None,
            company_name="Atom Tours",
            offer_type="ruta",  # type: ignore[arg-type]
            phone="300",
            email="atom@example.com",
        )
        await session.commit()
        profile_id = profile.id
        admin_id = admin.id

    async with session_factory() as session:
        before_count = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.entity_type == AuditEntityType.PROVIDER,
                    AuditLog.entity_id == profile_id,
                )
            )
        ).scalar_one()

        class FailingAudit(AuditService):
            async def record(self, *args: object, **kwargs: object) -> AuditLog:
                raise RuntimeError("Fallo simulado de auditoría")

        users = UserService(session, audit=FailingAudit(session))
        with pytest.raises(RuntimeError):
            await users.change_provider_status(
                provider_id=profile_id,
                target_status=ProviderStatus.APROBADO,
                actor_id=admin_id,
                actor_role=UserRole.ADMIN,
            )
        await session.rollback()

    async with session_factory() as session:
        refreshed = await session.get(
            type(profile), profile_id
        )
        assert refreshed is not None
        assert refreshed.status == ProviderStatus.PENDIENTE
        after_count = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.entity_type == AuditEntityType.PROVIDER,
                    AuditLog.entity_id == profile_id,
                )
            )
        ).scalar_one()
        assert after_count == before_count


async def test_seeds_are_idempotent_and_list_active_admins(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    first_admin_tg = 999000111
    async with session_factory() as session:
        await seed_initial_data(session, first_admin_tg)
        await session.commit()

    async with session_factory() as session:
        await seed_initial_data(session, first_admin_tg)
        await session.commit()

        mun_count = (await session.execute(select(func.count(Municipality.id)))).scalar_one()
        cat_count = (await session.execute(select(func.count(Category.id)))).scalar_one()
        admins = await UserService(session).list_active_admins()

        assert mun_count == len(INITIAL_MUNICIPALITIES)
        assert cat_count == len(INITIAL_CATEGORIES)
        assert len(admins) == 1
        assert admins[0].telegram_id == first_admin_tg
        assert admins[0].role == UserRole.ADMIN


async def test_seeds_promote_first_admin_row_created_as_visitor(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Si la persona escribió al bot admin antes de configurarse, su fila se asciende."""
    first_admin_tg = 999000222
    async with session_factory() as session:
        await UserService(session).upsert_telegram_user(
            telegram_id=first_admin_tg, public_name="Yo", channel=BotChannel.ADMIN
        )
        await session.commit()

    async with session_factory() as session:
        await seed_initial_data(session, first_admin_tg)
        await session.commit()

    async with session_factory() as session:
        admins = await UserService(session).list_active_admins()
        assert [a.telegram_id for a in admins] == [first_admin_tg]
        rows = (
            await session.execute(select(User).where(User.telegram_id == first_admin_tg))
        ).scalars().all()
        assert len(rows) == 1
        audit = (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "user", AuditLog.entity_id == rows[0].id)
                .order_by(AuditLog.id.desc())
                .limit(1)
            )
        ).scalar_one()
        assert (audit.from_state, audit.to_state) == ("visitante", "admin")
