"""Pruebas de Fase 3: identidad por telegram_id, idioma, roles, FSM en PostgreSQL y errores."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.methods import SendMessage, SetMyCommands
from aiogram.types import Message, Update
from app.bot.dispatcher import create_bot, create_dispatcher
from app.bot.fsm_storage import PostgresFSMStorage
from app.bot.helpers import handle_invalid_form_input
from app.core.config import Settings
from app.core.enums import BotChannel, OfferType, ProviderStatus, UserRole
from app.core.i18n import CATALOG, t
from app.core.logging import configure_logging
from app.db.seeds import seed_initial_data
from app.db.session import create_db_engine, create_session_factory
from app.users.models import ProviderProfile, User
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from tests.conftest import FakeTelegramSession, build_test_settings

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/eje_turismo_test",
)


class _DummyForm(StatesGroup):
    waiting_name = State()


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


@pytest.fixture
def bot_and_session() -> tuple[Bot, FakeTelegramSession]:
    settings: Settings = build_test_settings()
    fake_session = FakeTelegramSession()
    bot = create_bot(settings.BOT_TOKEN_VISITOR.get_secret_value(), session=fake_session)
    return bot, fake_session


def _msg_update(
    *,
    update_id: int,
    user_id: int,
    text_value: str,
    chat_type: str = "private",
    is_bot: bool = False,
    first_name: str = "Ana",
    last_name: str | None = "Pérez",
    username: str | None = "anaperez",
) -> dict[str, object]:
    from_user: dict[str, object] = {
        "id": user_id,
        "is_bot": is_bot,
        "first_name": first_name,
    }
    if last_name is not None:
        from_user["last_name"] = last_name
    if username is not None:
        from_user["username"] = username

    payload: dict[str, object] = {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "date": 1700000000,
            "chat": {"id": user_id, "type": chat_type},
            "from": from_user,
            "text": text_value,
        },
    }
    if text_value.startswith("/"):
        cmd_len = len(text_value.split()[0])
        msg = payload["message"]
        assert isinstance(msg, dict)
        msg["entities"] = [{"offset": 0, "length": cmd_len, "type": "bot_command"}]
    return payload


def _callback_update(
    *,
    update_id: int,
    user_id: int,
    data: str,
    first_name: str = "Ana",
    username: str | None = "anaperez",
) -> dict[str, object]:
    from_user: dict[str, object] = {
        "id": user_id,
        "is_bot": False,
        "first_name": first_name,
    }
    if username is not None:
        from_user["username"] = username

    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb_{update_id}",
            "from": from_user,
            "chat_instance": "inst_1",
            "data": data,
            "message": {
                "message_id": update_id,
                "date": 1700000000,
                "chat": {"id": user_id, "type": "private"},
                "from": {"id": 999, "is_bot": True, "first_name": "Bot"},
                "text": "menu",
            },
        },
    }


async def _feed(dp: Dispatcher, bot: Bot, raw: dict[str, object]) -> None:
    update = Update.model_validate(raw, context={"bot": bot})
    await dp.feed_update(bot=bot, update=update)


def _sent_texts(fake_session: FakeTelegramSession) -> list[str]:
    return [m.text for m in fake_session.sent_methods if isinstance(m, SendMessage)]


async def test_new_user_gets_language_selector_and_persists_choice(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
) -> None:
    bot, fake = bot_and_session
    dp = create_dispatcher(session_factory=session_factory)

    # Primer contacto: recibe selector bilingüe y NO ejecuta /buscar
    await _feed(dp, bot, _msg_update(update_id=1, user_id=10101, text_value="/buscar"))
    assert _sent_texts(fake) == ["Seleccione idioma / Select language"]

    # Elige inglés
    fake.sent_methods.clear()
    await _feed(dp, bot, _callback_update(update_id=2, user_id=10101, data="lang:en"))
    texts = _sent_texts(fake)
    assert "Language set: English" in texts[0]
    assert "Current role: Visitor" in texts[1]

    # Segundo contacto: no pregunta idioma de nuevo y responde en inglés (AC-005)
    fake.sent_methods.clear()
    await _feed(dp, bot, _msg_update(update_id=3, user_id=10101, text_value="/buscar"))
    assert _sent_texts(fake) == ["No municipalities are available yet."]

    # /idioma cambia a español inmediatamente (C4)
    fake.sent_methods.clear()
    await _feed(dp, bot, _msg_update(update_id=4, user_id=10101, text_value="/idioma"))
    assert _sent_texts(fake) == ["Seleccione idioma / Select language"]

    fake.sent_methods.clear()
    await _feed(dp, bot, _callback_update(update_id=5, user_id=10101, data="lang:es"))
    assert "Idioma configurado: Español" in _sent_texts(fake)[0]

    fake.sent_methods.clear()
    await _feed(dp, bot, _msg_update(update_id=6, user_id=10101, text_value="/buscar"))
    assert _sent_texts(fake) == ["Aún no hay municipios disponibles."]


async def test_concurrent_updates_do_not_duplicate_user(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
) -> None:
    bot, _ = bot_and_session
    dp = create_dispatcher(session_factory=session_factory)

    await asyncio.gather(
        _feed(dp, bot, _msg_update(update_id=10, user_id=20202, text_value="/start")),
        _feed(dp, bot, _msg_update(update_id=11, user_id=20202, text_value="/start")),
    )

    async with session_factory() as session:
        count = (
            await session.execute(select(func.count(User.id)).where(User.telegram_id == 20202))
        ).scalar_one()
        assert count == 1


async def test_seeded_admin_keeps_role_and_updates_name_and_username(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
) -> None:
    bot, fake = bot_and_session
    admin_tg = 987654321
    async with session_factory() as session:
        await seed_initial_data(session, admin_tg)
        await session.commit()

    dp = create_dispatcher(session_factory=session_factory, channel=BotChannel.ADMIN)
    await _feed(
        dp,
        bot,
        _msg_update(
            update_id=20,
            user_id=admin_tg,
            text_value="/reportes",
            first_name="Carlos",
            last_name="Gómez",
            username="carlos_admin",
        ),
    )
    assert _sent_texts(fake)[0].startswith("Reporte de actividad")

    # Cambia nombre y username en Telegram
    await _feed(
        dp,
        bot,
        _msg_update(
            update_id=21,
            user_id=admin_tg,
            text_value="/audit",
            first_name="Carlos A.",
            last_name="Gómez",
            username="carlos_v2",
        ),
    )

    async with session_factory() as session:
        user = (
            await session.execute(
                select(User).where(
                    User.telegram_id == admin_tg, User.channel == str(BotChannel.ADMIN)
                )
            )
        ).scalar_one()
        assert user.role == UserRole.ADMIN
        assert user.public_name == "Carlos A. Gómez"
        assert user.username == "carlos_v2"


@pytest.mark.parametrize(
    ("role", "provider_status", "lang", "expected_key"),
    [
        (UserRole.PRESTADOR, ProviderStatus.PENDIENTE, "es", "MSG-01"),
        (UserRole.PRESTADOR, ProviderStatus.PENDIENTE, "en", "MSG-01"),
        (UserRole.PRESTADOR, ProviderStatus.RECHAZADO, "es", "MSG-02"),
        (UserRole.PRESTADOR, ProviderStatus.RECHAZADO, "en", "MSG-02"),
        (UserRole.PRESTADOR, ProviderStatus.SUSPENDIDO, "es", "MSG-03"),
        (UserRole.PRESTADOR, ProviderStatus.SUSPENDIDO, "en", "MSG-03"),
        (UserRole.VISITANTE, None, "es", "MSG-04"),
        (UserRole.VISITANTE, None, "en", "MSG-04"),
        (UserRole.ADMIN, None, "es", "MSG-04"),
    ],
)
async def test_offer_commands_enforce_msg_01_to_04(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
    role: UserRole,
    provider_status: ProviderStatus | None,
    lang: str,
    expected_key: str,
) -> None:
    bot, fake = bot_and_session
    tg_id = 30303
    async with session_factory() as session:
        user = User(telegram_id=tg_id, role=str(role), language=lang, public_name="Test")
        session.add(user)
        await session.flush()
        if provider_status is not None:
            session.add(
                ProviderProfile(
                    user_id=user.id,
                    company_name="EcoTours",
                    offer_type=OfferType.RUTA,
                    phone="300",
                    email="eco@example.com",
                    status=str(provider_status),
                )
            )
        await session.commit()

    dp = create_dispatcher(session_factory=session_factory)
    for cmd in ("/crear_oferta", "/editar_oferta"):
        fake.sent_methods.clear()
        await _feed(dp, bot, _msg_update(update_id=30, user_id=tg_id, text_value=cmd))
        assert _sent_texts(fake) == [t(expected_key, lang)]


async def test_admin_commands_and_forged_callbacks_blocked_for_non_admin(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
) -> None:
    bot, fake = bot_and_session
    async with session_factory() as session:
        session.add(
            User(telegram_id=40401, role=UserRole.VISITANTE, language="es", public_name="V")
        )
        p_user = User(telegram_id=40402, role=UserRole.PRESTADOR, language="es", public_name="P")
        session.add(p_user)
        await session.flush()
        session.add(
            ProviderProfile(
                user_id=p_user.id,
                company_name="P",
                offer_type=OfferType.RUTA,
                phone="300",
                email="p@example.com",
                status=ProviderStatus.APROBADO,
            )
        )
        await session.commit()

    dp = create_dispatcher(session_factory=session_factory)

    for tg_id in (40401, 40402):
        for cmd in ("/reportes", "/audit"):
            fake.sent_methods.clear()
            await _feed(dp, bot, _msg_update(update_id=40, user_id=tg_id, text_value=cmd))
            assert _sent_texts(fake) == ["Acceso no autorizado"]

    # Callback forjado por visitante hacia acción admin y prestador
    for cb in ("menu:reports", "menu:audit", "menu:create_offer"):
        fake.sent_methods.clear()
        await _feed(dp, bot, _callback_update(update_id=41, user_id=40401, data=cb))
        assert _sent_texts(fake) == ["Acceso no autorizado"]


async def test_start_help_and_set_my_commands_vary_by_role_and_language(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
) -> None:
    bot, fake = bot_and_session
    async with session_factory() as session:
        session.add(
            User(telegram_id=50501, role=UserRole.VISITANTE, language="en", public_name="V")
        )
        p_user = User(
            channel=str(BotChannel.PROVIDER),
            telegram_id=50502,
            role=UserRole.PRESTADOR,
            language="es",
            public_name="P",
        )
        session.add(p_user)
        await session.flush()
        session.add(
            ProviderProfile(
                user_id=p_user.id,
                company_name="P",
                offer_type=OfferType.RUTA,
                phone="300",
                email="p@example.com",
                status=ProviderStatus.PENDIENTE,
            )
        )
        await session.commit()

    dp = create_dispatcher(session_factory=session_factory)

    # Visitante EN: /start registra comandos de visitante
    await _feed(dp, bot, _msg_update(update_id=50, user_id=50501, text_value="/start"))
    cmd_calls = [m for m in fake.sent_methods if isinstance(m, SetMyCommands)]
    assert len(cmd_calls) == 1
    assert [c.command for c in cmd_calls[0].commands] == [
        "start",
        "buscar",
        "eventos",
        "municipios",
        "idioma",
        "ayuda",
        "cancelar",
    ]
    assert "Current role: Visitor" in _sent_texts(fake)[0]

    # Prestador pendiente ES (bot de prestadores): /ayuda muestra estado y NO crear_oferta
    fake.sent_methods.clear()
    dp_provider = create_dispatcher(session_factory=session_factory, channel=BotChannel.PROVIDER)
    await _feed(dp_provider, bot, _msg_update(update_id=51, user_id=50502, text_value="/ayuda"))
    help_text = _sent_texts(fake)[0]
    assert "/crear_oferta" not in help_text
    assert "Pendiente de aprobación" in help_text


async def test_cancel_and_form_helper_and_fsm_persistence_and_ttl(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
) -> None:
    bot, fake = bot_and_session
    tg_id = 60601
    async with session_factory() as session:
        session.add(
            User(telegram_id=tg_id, role=UserRole.VISITANTE, language="es", public_name="F")
        )
        await session.commit()

    storage = PostgresFSMStorage(session_factory=session_factory)
    dp1 = create_dispatcher(session_factory=session_factory, storage=storage)

    @dp1.message(Command("test_form"))
    async def start_form(message: Message, state: FSMContext) -> None:
        await state.set_state(_DummyForm.waiting_name)
        await state.update_data(partial="dato_temporal")
        await message.answer("Envía el nombre")

    @dp1.message(_DummyForm.waiting_name)
    async def invalid_input(message: Message) -> None:
        await handle_invalid_form_input(message, "es", "nombre muy corto")

    await _feed(dp1, bot, _msg_update(update_id=60, user_id=tg_id, text_value="/test_form"))
    # Entrada inválida: explica, ofrece cancelar y mantiene estado FSM
    fake.sent_methods.clear()
    await _feed(dp1, bot, _msg_update(update_id=61, user_id=tg_id, text_value="x"))
    assert "Entrada inválida: nombre muy corto" in _sent_texts(fake)[0]

    # Simula reinicio recreando el Dispatcher conectado a PostgreSQL
    dp2 = create_dispatcher(
        session_factory=session_factory,
        storage=PostgresFSMStorage(session_factory=session_factory),
    )
    key = StorageKey(bot_id=bot.id, chat_id=tg_id, user_id=tg_id)
    assert await dp2.storage.get_state(key) == _DummyForm.waiting_name.state
    assert await dp2.storage.get_data(key) == {"partial": "dato_temporal"}

    # /cancelar limpia el estado y confirma
    fake.sent_methods.clear()
    await _feed(dp2, bot, _msg_update(update_id=62, user_id=tg_id, text_value="/cancelar"))
    assert _sent_texts(fake)[0] == "Operación cancelada"
    assert await dp2.storage.get_state(key) is None
    assert await dp2.storage.get_data(key) == {}

    # /cancelar sin operación activa
    fake.sent_methods.clear()
    await _feed(dp2, bot, _msg_update(update_id=63, user_id=tg_id, text_value="/cancelar"))
    assert _sent_texts(fake) == ["No hay ninguna operación activa para cancelar."]

    # Expiración tras 24 horas
    await dp2.storage.set_state(key, _DummyForm.waiting_name)
    await dp2.storage.set_data(key, {"temp": 1})
    async with session_factory() as session:
        await session.execute(
            text("UPDATE fsm_states SET updated_at = :old"),
            {"old": datetime.now(UTC) - timedelta(hours=25)},
        )
        await session.commit()
    assert await dp2.storage.get_state(key) is None
    assert await dp2.storage.get_data(key) == {}


async def test_unexpected_error_rolls_back_logs_without_pii_and_ignores_non_private(
    session_factory: async_sessionmaker[AsyncSession],
    bot_and_session: tuple[Bot, FakeTelegramSession],
    capsys: pytest.CaptureFixture[str],
) -> None:
    bot, fake = bot_and_session
    configure_logging(log_level="INFO", secrets=("secret_tok",))
    async with session_factory() as session:
        session.add(
            User(telegram_id=70701, role=UserRole.VISITANTE, language="es", public_name="E")
        )
        await session.commit()

    dp = create_dispatcher(session_factory=session_factory)

    @dp.message(Command("boom"))
    async def boom_handler(message: Message, db_session: AsyncSession) -> None:
        db_session.add(
            User(telegram_id=70799, role=UserRole.VISITANTE, language="es", public_name="Rollback")
        )
        await db_session.flush()
        raise RuntimeError("fallo inesperado")

    # Grupos, canales y mensajes de bots se ignoran
    await _feed(
        dp,
        bot,
        _msg_update(update_id=70, user_id=70701, text_value="/start", chat_type="group"),
    )
    await _feed(
        dp,
        bot,
        _msg_update(update_id=71, user_id=70701, text_value="/start", chat_type="channel"),
    )
    await _feed(
        dp,
        bot,
        _msg_update(update_id=72, user_id=70701, text_value="/start", is_bot=True),
    )
    assert fake.sent_methods == []

    # Error inesperado: responde mensaje genérico, hace rollback y loguea sin PII
    await _feed(
        dp,
        bot,
        _msg_update(
            update_id=73,
            user_id=70701,
            text_value="/boom",
            first_name="NombrePII",
            username="usuario_pii",
        ),
    )
    assert _sent_texts(fake) == ["Error interno, intente más tarde"]

    async with session_factory() as session:
        rolled_back = (
            await session.execute(select(User).where(User.telegram_id == 70799))
        ).scalar_one_or_none()
        assert rolled_back is None

    out_lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    error_logs = [json.loads(line) for line in out_lines if "unhandled_bot_error" in line]
    assert len(error_logs) == 1
    assert error_logs[0]["telegram_id"] == 70701
    assert "NombrePII" not in json.dumps(error_logs[0])
    assert "usuario_pii" not in json.dumps(error_logs[0])
    assert "/boom" not in json.dumps(error_logs[0])


def test_i18n_falls_back_to_spanish_when_english_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(CATALOG, "test.only_es", {"es": "Solo en español"})
    assert t("test.only_es", "en") == "Solo en español"
    assert F is not None
