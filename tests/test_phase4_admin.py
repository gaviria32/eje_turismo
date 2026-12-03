"""Pruebas de Fase 4: administración base, notificaciones, concurrencia y roles."""

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any, cast

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
from aiogram.methods import SendMessage, SetMyCommands, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import BotCommandScopeChat, Update
from app.audit.models import AuditLog
from app.bot.callbacks import AdminNavCb, CatCb, MunCb, ProvCb, ReasonCb, RoleCb
from app.bot.dispatcher import create_dispatcher
from app.bot.middlewares import BotContextRegistry
from app.core.enums import (
    AuditEntityType,
    BotChannel,
    OfferStatus,
    OfferType,
    ProviderStatus,
    TaxonomyStatus,
    UserRole,
)
from app.core.exceptions import AlreadyProcessedError, TaxonomyInUseError
from app.core.i18n import CATALOG, t
from app.db.session import create_db_engine, create_session_factory
from app.notifications.service import NotificationService
from app.offers.service import OfferContentInput, OfferService
from app.offers.taxonomy.models import Category, Municipality
from app.offers.taxonomy.service import TaxonomyService
from app.users.models import ProviderProfile, User
from app.users.service import UserService
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from tests.conftest import FakeTelegramSession, build_bots

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/eje_turismo_test",
)


class FlakyTelegramSession(FakeTelegramSession):
    """Sesión falsa que simula bloqueos (TelegramForbiddenError) o errores transitorios."""

    def __init__(self, fail_for: dict[int, list[Exception]] | None = None) -> None:
        super().__init__()
        self.fail_for = fail_for or {}

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> TelegramType:
        if isinstance(method, SendMessage) and method.chat_id is not None:
            queue = self.fail_for.get(int(method.chat_id))
            if queue:
                exc = queue.pop(0)
                raise exc
        return await super().make_request(bot, method, timeout=timeout)


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_db_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE fsm_states, requests, offer_photos, offer_versions, offers, "
                "categories, municipalities, provider_profiles, users RESTART IDENTITY CASCADE"
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(db_engine)


def _msg(user_id: int, text_value: str, update_id: int = 1) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "date": 1700000000,
            "chat": {"id": user_id, "type": "private"},
            "from": {"id": user_id, "is_bot": False, "first_name": f"User{user_id}"},
            "text": text_value,
        },
    }
    if text_value.startswith("/"):
        payload["message"]["entities"] = [
            {"offset": 0, "length": len(text_value.split()[0]), "type": "bot_command"}
        ]
    return payload


def _cb(user_id: int, data: str, update_id: int = 2) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb_{update_id}_{user_id}",
            "from": {"id": user_id, "is_bot": False, "first_name": f"User{user_id}"},
            "chat_instance": "inst_1",
            "data": data,
            "message": {
                "message_id": update_id,
                "date": 1700000000,
                "chat": {"id": user_id, "type": "private"},
                "from": {"id": 999, "is_bot": True, "first_name": "Bot"},
                "text": "panel",
            },
        },
    }


async def _feed(dp: Dispatcher, bot: Bot, raw: dict[str, Any]) -> None:
    update = Update.model_validate(raw, context={"bot": bot})
    await dp.feed_update(bot=bot, update=update)


def _sent_to(fake: FakeTelegramSession, chat_id: int) -> list[str]:
    return [
        m.text
        for m in fake.sent_methods
        if isinstance(m, SendMessage) and m.chat_id is not None and int(m.chat_id) == chat_id
    ]


def _admin_stack(
    session_factory: async_sessionmaker[AsyncSession],
    fake: FakeTelegramSession,
) -> tuple[Dispatcher, Bot]:
    """Dispatcher del canal admin con registro de los 3 bots sobre una sesión falsa."""
    bots = build_bots(fake)
    dp = create_dispatcher(
        session_factory=session_factory,
        channel=BotChannel.ADMIN,
        registry=BotContextRegistry(bots),
    )
    return dp, bots[BotChannel.ADMIN]


async def _seed_admin(session_factory: async_sessionmaker[AsyncSession], tg_id: int = 1001) -> User:
    async with session_factory() as session:
        admin = User(
            channel=str(BotChannel.ADMIN),
            telegram_id=tg_id,
            role=UserRole.ADMIN,
            language="es",
            public_name=f"Admin {tg_id}",
        )
        session.add(admin)
        await session.commit()
        await session.refresh(admin)
        return admin


async def test_municipalities_and_categories_admin_flows(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin = await _seed_admin(session_factory, 1001)
    fake = FakeTelegramSession()
    dp, bot = _admin_stack(session_factory, fake)

    # Crear municipio desde bot
    await _feed(dp, bot, _cb(1001, MunCb(action="create").pack(), 1))
    await _feed(dp, bot, _msg(1001, "Salento", 2))
    await _feed(dp, bot, _cb(1001, ReasonCb(action="skip").pack(), 3))
    assert "Municipio 'Salento' creado y activo." in _sent_to(fake, 1001)[-1]

    # Nombre duplicado normalizado rechazado en formulario
    await _feed(dp, bot, _cb(1001, MunCb(action="create").pack(), 4))
    await _feed(dp, bot, _msg(1001, "  salénto  ", 5))
    await _feed(dp, bot, _msg(1001, "Desc", 6))
    assert "Entrada inválida" in _sent_to(fake, 1001)[-1]
    await _feed(dp, bot, _msg(1001, "/cancelar", 7))

    # Crear categoría desde bot
    await _feed(dp, bot, _cb(1001, CatCb(action="create").pack(), 8))
    await _feed(
        dp, bot, _cb(1001, CatCb(action="type", offer_type=OfferType.ALOJAMIENTO).pack(), 9)
    )
    await _feed(dp, bot, _msg(1001, "Glamping", 10))
    await _feed(dp, bot, _cb(1001, ReasonCb(action="skip").pack(), 11))
    assert "Categoría 'Glamping'" in _sent_to(fake, 1001)[-1]

    # Crear oferta aprobada bajo Salento + Glamping y probar conteo/ocultamiento/BR-010
    async with session_factory() as session:
        mun = (await session.execute(select(Municipality))).scalar_one()
        cat = (await session.execute(select(Category))).scalar_one()
        users = UserService(session)
        prov = await users.register_provider(
            telegram_id=2001,
            public_name="Host",
            username=None,
            company_name="Host Salento",
            offer_type=OfferType.ALOJAMIENTO,
            phone="300",
            email="h@test.com",
        )
        await users.change_provider_status(
            prov.id, ProviderStatus.APROBADO, admin.id, UserRole.ADMIN
        )
        p_user = await users.get_by_telegram_id(2001, channel=BotChannel.PROVIDER)
        assert p_user is not None
        created = await OfferService(session).create_offer(
            provider_user_id=p_user.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun.id,
            category_id=cat.id,
            content=OfferContentInput(
                name="Glamping Nube",
                description="Vista al valle",
                contact="300",
                map_url="https://maps.google.com",
                schedule="24h",
            ),
        )
        await OfferService(session).change_offer_status(
            offer_id=created.offer.id,
            target_status=OfferStatus.APROBADA,
            actor_id=admin.id,
            actor_role=UserRole.ADMIN,
        )
        await session.commit()
        mun_id, cat_id = mun.id, cat.id

    # Desactivar municipio desde bot muestra conteo = 1 y oculta oferta sin cambiar estado
    fake.sent_methods.clear()
    await _feed(dp, bot, _cb(1001, MunCb(action="toggle", id=mun_id).pack(), 12))
    await _feed(dp, bot, _msg(1001, "Mantenimiento", 13))
    assert "Quedarán ocultas 1 ofertas asociadas" in _sent_to(fake, 1001)[-1]
    await _feed(dp, bot, _cb(1001, MunCb(action="confirm_toggle", id=mun_id).pack(), 14))
    assert "pasó a Inactivo" in _sent_to(fake, 1001)[-1]

    async with session_factory() as session:
        assert len(await OfferService(session).list_visible_offers()) == 0
        # BR-010: eliminar con ofertas falla; cambiar tipo de categoría con ofertas falla
        with pytest.raises(TaxonomyInUseError):
            await TaxonomyService(session).update_category(
                cat_id, "Glamping", None, admin.id, UserRole.ADMIN, offer_type=OfferType.RUTA
            )

    # Intentar eliminar desde bot muestra error de dominio claro
    await _feed(dp, bot, _cb(1001, MunCb(action="del", id=mun_id).pack(), 15))
    await _feed(dp, bot, _cb(1001, MunCb(action="confirm_del", id=mun_id).pack(), 16))
    assert "debe desactivarse en lugar de eliminarse" in _sent_to(fake, 1001)[-1]

    # Reactivar municipio restaura visibilidad y genera auditoría
    await _feed(dp, bot, _cb(1001, MunCb(action="toggle", id=mun_id).pack(), 17))
    await _feed(dp, bot, _cb(1001, ReasonCb(action="skip").pack(), 18))
    async with session_factory() as session:
        assert len(await OfferService(session).list_visible_offers()) == 1
        audit_count = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.entity_type == AuditEntityType.MUNICIPALITY,
                    AuditLog.entity_id == mun_id,
                )
            )
        ).scalar_one()
        assert audit_count >= 3


async def test_roles_providers_notifications_and_visibility_on_revoke(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin1 = await _seed_admin(session_factory, 1001)
    await _seed_admin(session_factory, 1002)
    async with session_factory() as session:
        target = User(
            channel=str(BotChannel.PROVIDER),
            telegram_id=3001,
            role=UserRole.VISITANTE,
            language="es",
            public_name="Café Sol",
        )
        mun = Municipality(
            name="Manizales",
            name_normalized="manizales",
            status=TaxonomyStatus.ACTIVO,
        )
        session.add_all([target, mun])
        await session.commit()
        mun_id = mun.id

    fake = FakeTelegramSession()
    bots = build_bots(fake)
    registry = BotContextRegistry(bots)
    dp_admin = create_dispatcher(
        session_factory=session_factory, channel=BotChannel.ADMIN, registry=registry
    )
    dp_provider = create_dispatcher(
        session_factory=session_factory, channel=BotChannel.PROVIDER, registry=registry
    )
    bot_admin = bots[BotChannel.ADMIN]
    bot_provider = bots[BotChannel.PROVIDER]
    prov_ch = str(BotChannel.PROVIDER)
    adm_ch = str(BotChannel.ADMIN)

    async def assign(tg_id: int, channel: str, role: UserRole, uid: int) -> None:
        start_cb = AdminNavCb(section="usr", action="start").pack()
        pick_cb = RoleCb(action="pick", user_id=tg_id, channel=channel, role=role).pack()
        await _feed(dp_admin, bot_admin, _cb(1001, start_cb, uid))
        await _feed(dp_admin, bot_admin, _msg(1001, str(tg_id), uid + 1))
        await _feed(dp_admin, bot_admin, _cb(1001, pick_cb, uid + 2))
        await _feed(dp_admin, bot_admin, _cb(1001, ReasonCb(action="skip").pack(), uid + 3))
        await _feed(
            dp_admin,
            bot_admin,
            _cb(
                1001,
                RoleCb(action="confirm", user_id=tg_id, channel=channel, role=role).pack(),
                uid + 4,
            ),
        )

    # Admin asigna rol prestador en el canal provider -> perfil pendiente y avisa a TODOS los admins
    await assign(3001, prov_ch, UserRole.PRESTADOR, 1)
    assert any("Nuevo prestador pendiente: «Café Sol»" in m for m in _sent_to(fake, 1001))
    assert any("Nuevo prestador pendiente: «Café Sol»" in m for m in _sent_to(fake, 1002))
    assert any("actualizado a: Prestador" in m for m in _sent_to(fake, 3001))
    assert any(
        isinstance(m, SetMyCommands)
        and isinstance(m.scope, BotCommandScopeChat)
        and int(m.scope.chat_id) == 3001
        for m in fake.sent_methods
    )

    async with session_factory() as session:
        prov = (await session.execute(select(ProviderProfile))).scalar_one()
        prov_id = prov.id

    # Aprobar prestador desde el bot admin
    fake.sent_methods.clear()
    await _feed(dp_admin, bot_admin, _cb(1001, ProvCb(action="approve", id=prov_id).pack(), 20))
    await _feed(dp_admin, bot_admin, _cb(1001, ProvCb(action="confirm", id=prov_id).pack(), 21))
    assert "ha sido aprobada" in _sent_to(fake, 3001)[0]

    # Callback viejo sobre prestador ya aprobado responde "ya fue procesado"
    fake.sent_methods.clear()
    await _feed(dp_admin, bot_admin, _cb(1002, ProvCb(action="approve", id=prov_id).pack(), 22))
    assert "ya fue procesado" in _sent_to(fake, 1002)[0]

    # Oferta aprobada para probar Suspender / Reactivar / Revocar
    async with session_factory() as session:
        u = (
            await session.execute(
                select(User).where(User.telegram_id == 3001, User.channel == prov_ch)
            )
        ).scalar_one()
        created = await OfferService(session).create_offer(
            provider_user_id=u.id,
            actor_role=UserRole.PRESTADOR,
            offer_type=OfferType.ALOJAMIENTO,
            municipality_id=mun_id,
            category_id=None,
            content=OfferContentInput(
                name="Finca Sol",
                description="Desc",
                contact="300",
                map_url="https://maps.google.com",
                schedule="08:00",
            ),
        )
        await OfferService(session).change_offer_status(
            offer_id=created.offer.id,
            target_status=OfferStatus.APROBADA,
            actor_id=admin1.id,
            actor_role=UserRole.ADMIN,
        )
        await session.commit()

    # Suspender prestador -> oculta oferta y /crear_oferta en el bot de prestadores da MSG-03
    fake.sent_methods.clear()
    await _feed(dp_admin, bot_admin, _cb(1001, ProvCb(action="suspend", id=prov_id).pack(), 23))
    await _feed(dp_admin, bot_admin, _msg(1001, "Datos desactualizados", 24))
    assert "Motivo: Datos desactualizados" in _sent_to(fake, 3001)[0]
    async with session_factory() as session:
        assert len(await OfferService(session).list_visible_offers()) == 0
    await _feed(dp_provider, bot_provider, _msg(3001, "/crear_oferta", 25))
    assert _sent_to(fake, 3001)[-1] == t("MSG-03", "es")

    # Reactivar prestador -> restaura oferta visible
    await _feed(dp_admin, bot_admin, _cb(1001, ProvCb(action="reactivate", id=prov_id).pack(), 26))
    await _feed(dp_admin, bot_admin, _cb(1001, ProvCb(action="confirm", id=prov_id).pack(), 27))
    async with session_factory() as session:
        assert len(await OfferService(session).list_visible_offers()) == 1

    # Revocar rol prestador -> vuelve a visitante y sus ofertas dejan de mostrarse
    await assign(3001, prov_ch, UserRole.VISITANTE, 30)
    async with session_factory() as session:
        assert len(await OfferService(session).list_visible_offers()) == 0

    # No se puede revocar al último admin: primero admin2 (canal admin), luego admin1
    await assign(1002, adm_ch, UserRole.VISITANTE, 40)
    fake.sent_methods.clear()
    await assign(1001, adm_ch, UserRole.VISITANTE, 50)
    assert "último administrador" in _sent_to(fake, 1001)[-1]


async def test_concurrent_provider_approval_and_notification_resilience(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin1 = await _seed_admin(session_factory, 1001)
    admin2 = await _seed_admin(session_factory, 1002)
    async with session_factory() as session:
        users = UserService(session)
        prov = await users.register_provider(
            telegram_id=5001,
            public_name="Eco",
            username=None,
            company_name="Eco Park",
            offer_type=OfferType.ATRACTIVO,
            phone="300",
            email="eco@test.com",
        )
        await session.commit()
        prov_id = prov.id

    async with session_factory() as session:
        before_audit = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.entity_type == AuditEntityType.PROVIDER,
                    AuditLog.entity_id == prov_id,
                    AuditLog.to_state == ProviderStatus.APROBADO,
                )
            )
        ).scalar_one()

    async def approve_tx(admin_id: int) -> str:
        async with session_factory() as session:
            try:
                await UserService(session).change_provider_status(
                    provider_id=prov_id,
                    target_status=ProviderStatus.APROBADO,
                    actor_id=admin_id,
                    actor_role=UserRole.ADMIN,
                    expected_from_status=ProviderStatus.PENDIENTE,
                )
                await session.commit()
                return "ok"
            except AlreadyProcessedError:
                await session.rollback()
                return "already_processed"

    results = await asyncio.gather(approve_tx(admin1.id), approve_tx(admin2.id))
    assert sorted(results) == ["already_processed", "ok"]

    async with session_factory() as session:
        after_audit = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.entity_type == AuditEntityType.PROVIDER,
                    AuditLog.entity_id == prov_id,
                    AuditLog.to_state == ProviderStatus.APROBADO,
                )
            )
        ).scalar_one()
        assert after_audit - before_audit == 1

    # Notificación con TelegramForbiddenError + error transitorio con reintento
    flaky = FlakyTelegramSession(
        fail_for={
            5001: [TelegramForbiddenError(method=cast(Any, None), message="Forbidden")],
            1001: [
                TelegramNetworkError(method=cast(Any, None), message="Timeout"),
            ],
        }
    )
    notif = NotificationService(build_bots(flaky))
    assert await notif.send_to_channel_chat(BotChannel.PROVIDER, 5001, "Hola") is False
    assert (
        await notif.send_to_channel_chat(BotChannel.ADMIN, 1001, "Reintento exitoso") is True
    )


async def test_non_admin_forged_callbacks_rejected_with_msg_04_and_i18n_fallback(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with session_factory() as session:
        session.add(
            User(
                channel=str(BotChannel.ADMIN),
                telegram_id=9001,
                role=UserRole.VISITANTE,
                language="es",
                public_name="V",
            )
        )
        await session.commit()

    fake = FakeTelegramSession()
    dp, bot = _admin_stack(session_factory, fake)

    for cb in (
        AdminNavCb(section="mun").pack(),
        AdminNavCb(section="prov").pack(),
        AdminNavCb(section="usr", action="start").pack(),
        MunCb(action="create").pack(),
        ProvCb(action="approve", id=1).pack(),
    ):
        fake.sent_methods.clear()
        await _feed(dp, bot, _cb(9001, cb, 1))
        assert _sent_to(fake, 9001) == ["Acceso no autorizado"]

    monkeypatch.setitem(CATALOG, "phase4.only_es", {"es": "Solo ES"})
    assert t("phase4.only_es", "en") == "Solo ES"
