"""Punto de entrada FastAPI del monolito Eje Turismo Bot (3 bots: admin, provider, visitor)."""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from aiogram import Bot
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine

from app.ai.agent import ConversationAgent
from app.ai.llm import GroqLLMClient
from app.bot.dispatcher import create_bot, create_dispatcher
from app.bot.fsm_storage import PostgresFSMStorage
from app.bot.middlewares import BotContextRegistry
from app.bot.webhook import BotWebhookHandler, webhook_router
from app.bot.webhooks import set_webhooks
from app.core.config import Settings, get_settings
from app.core.enums import BotChannel
from app.core.logging import configure_logging, get_logger
from app.db.seeds import seed_initial_data
from app.db.session import check_db_connection, create_db_engine, create_session_factory
from app.miniapp.links import configure_miniapp
from app.miniapp.router import miniapp_router
from app.notifications.service import NotificationService
from app.scheduler.jobs import SchedulerService

logger = get_logger(__name__)


def _initialize_app_state(
    application: FastAPI,
    settings: Settings,
    bots: Mapping[BotChannel, Bot] | None = None,
) -> None:
    """Inicializa configuración, logging, BD y los 3 bots/dispatchers en `app.state`."""
    configure_logging(log_level=settings.LOG_LEVEL, secrets=settings.all_secrets())
    configure_miniapp(settings.WEBHOOK_BASE_URL)
    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)

    resolved_bots: dict[BotChannel, Bot] = (
        dict(bots)
        if bots is not None
        else {channel: create_bot(settings.bot_token_for(channel)) for channel in BotChannel}
    )
    registry = BotContextRegistry(bots=resolved_bots)
    storage = PostgresFSMStorage(session_factory=session_factory)

    llm_client: GroqLLMClient | None = None
    ai_agent: ConversationAgent | None = None
    if settings.ai_active and settings.GROQ_API_KEY is not None:
        llm_client = GroqLLMClient(
            api_key=settings.GROQ_API_KEY.get_secret_value(),
            model=settings.AI_MODEL,
            reasoning_effort=settings.AI_REASONING_EFFORT,
        )
        ai_agent = ConversationAgent(
            llm_client,
            max_history=settings.AI_MAX_HISTORY_MESSAGES,
            rate_limit_per_minute=settings.AI_RATE_LIMIT_PER_MINUTE,
        )
    logger.info(
        "Asistente de IA",
        extra={"event": "ai_config", "enabled": ai_agent is not None, "model": settings.AI_MODEL},
    )

    dispatchers = {
        channel: create_dispatcher(
            session_factory=session_factory,
            storage=storage,
            channel=channel,
            registry=registry,
            ai_agent=ai_agent,
        )
        for channel in BotChannel
    }
    webhook_handlers = {
        channel: BotWebhookHandler(
            bot=resolved_bots[channel],
            dispatcher=dispatchers[channel],
            webhook_secret=settings.webhook_secret_for(channel),
        )
        for channel in BotChannel
    }

    application.state.settings = settings
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.bots = resolved_bots
    application.state.registry = registry
    application.state.fsm_storage = storage
    application.state.dispatchers = dispatchers
    application.state.webhook_handlers = webhook_handlers
    application.state.notifications = NotificationService(resolved_bots)
    application.state.llm_client = llm_client


async def _resolve_provider_bot_username(application: FastAPI) -> None:
    """Cachea el @username del bot de prestadores para redirigir /registrar (decisión 12)."""
    registry: BotContextRegistry = application.state.registry
    try:
        me = await registry.bots[BotChannel.PROVIDER].me()
        registry.provider_bot_username = me.username
    except Exception as exc:  # noqa: BLE001 - arranque tolerante: sin red no se bloquea la app
        logger.warning(
            "No se pudo resolver el username del bot de prestadores",
            extra={"event": "provider_bot_username_unavailable", "error_type": type(exc).__name__},
        )


def create_app(
    settings: Settings | None = None,
    bots: Mapping[BotChannel, Bot] | None = None,
) -> FastAPI:
    """Construye la aplicación FastAPI con ciclo de vida gestionado."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if not hasattr(application.state, "settings"):
            resolved_settings = settings or get_settings()
            _initialize_app_state(application, resolved_settings, bots=bots)

        active_settings: Settings = application.state.settings
        try:
            async with application.state.session_factory() as session:
                await seed_initial_data(session, active_settings.FIRST_ADMIN_TELEGRAM_ID)
                await session.commit()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "No se pudieron ejecutar las semillas al arranque",
                extra={"event": "seed_skipped", "error_type": type(exc).__name__},
            )

        await _resolve_provider_bot_username(application)

        if active_settings.AUTO_SET_WEBHOOK:
            try:
                await set_webhooks(active_settings, application.state.bots)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "No se pudieron registrar los webhooks al arranque",
                    extra={"event": "auto_webhook_failed", "error_type": type(exc).__name__},
                )

        scheduler: SchedulerService | None = None
        if active_settings.SCHEDULER_ENABLED:
            scheduler = SchedulerService(
                session_factory=application.state.session_factory,
                timezone=active_settings.TIMEZONE,
                fsm_storage=application.state.fsm_storage,
            )
            scheduler.start()
            application.state.scheduler = scheduler

        logger.info("Aplicación iniciada", extra={"event": "app_startup"})
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown()
            llm_client: GroqLLMClient | None = getattr(application.state, "llm_client", None)
            if llm_client is not None:
                await llm_client.close()
            active_bots: Mapping[BotChannel, Bot] = application.state.bots
            for active_bot in active_bots.values():
                await active_bot.session.close()
            active_engine: AsyncEngine | None = getattr(application.state, "engine", None)
            if active_engine is not None:
                await active_engine.dispose()
            logger.info("Aplicación detenida", extra={"event": "app_shutdown"})

    application = FastAPI(
        title="Eje Turismo Bot",
        version="1.0.0",
        lifespan=lifespan,
    )

    if settings is not None:
        _initialize_app_state(application, settings, bots=bots)

    application.include_router(webhook_router)
    application.include_router(miniapp_router)

    @application.get("/health", tags=["health"])
    async def health(request: Request) -> JSONResponse:
        """Verifica la disponibilidad de la base de datos PostgreSQL."""
        engine: AsyncEngine = request.app.state.engine
        is_up = await check_db_connection(engine)
        if is_up:
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={"status": "ok", "database": "up"},
            )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "error", "database": "down"},
        )

    return application


app = create_app()
