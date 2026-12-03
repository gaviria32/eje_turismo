"""Configuración centralizada por variables de entorno para multi-bot (pydantic-settings)."""

import re
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.enums import BotChannel

_VALID_LOG_LEVELS = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
_TELEGRAM_SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{1,256}$")


class Settings(BaseSettings):
    """Parámetros de arranque multi-bot; falla si falta alguno o hay duplicados."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    BOT_TOKEN_ADMIN: SecretStr = Field(..., description="Token del bot de administración.")
    BOT_TOKEN_PROVIDER: SecretStr = Field(..., description="Token del bot de prestadores.")
    BOT_TOKEN_VISITOR: SecretStr = Field(..., description="Token del bot de visitantes.")

    WEBHOOK_BASE_URL: str = Field(
        ...,
        min_length=1,
        description="URL pública HTTPS base (sin barra final).",
    )
    WEBHOOK_SECRET_ADMIN: SecretStr = Field(..., description="Secreto webhook canal admin.")
    WEBHOOK_SECRET_PROVIDER: SecretStr = Field(..., description="Secreto webhook canal provider.")
    WEBHOOK_SECRET_VISITOR: SecretStr = Field(..., description="Secreto webhook canal visitor.")

    DATABASE_URL: str = Field(..., min_length=1, description="URL async de PostgreSQL.")
    FIRST_ADMIN_TELEGRAM_ID: int = Field(
        ..., gt=0, description="Telegram ID del administrador inicial."
    )
    TIMEZONE: str = Field(
        default="America/Bogota",
        description="Zona horaria de referencia del sistema.",
    )
    LOG_LEVEL: str = Field(
        default="INFO",
        description="Nivel de logging estructurado.",
    )
    SCHEDULER_ENABLED: bool = Field(
        default=True,
        description="Activa el planificador (ocultamiento diario de eventos a las 00:00 Bogotá).",
    )
    AUTO_SET_WEBHOOK: bool = Field(
        default=False,
        description="Si es true, registra los 3 webhooks automáticamente al arrancar.",
    )

    # --- Asistente de IA (lenguaje natural) ---
    AI_ENABLED: bool = Field(
        default=True,
        description="Activa el asistente de IA (requiere GROQ_API_KEY).",
    )
    GROQ_API_KEY: SecretStr | None = Field(
        default=None, description="Clave de la API de Groq; sin ella el asistente queda apagado."
    )
    AI_MODEL: str = Field(default="openai/gpt-oss-20b", description="Modelo de Groq.")
    AI_REASONING_EFFORT: str = Field(
        default="low", description="Esfuerzo de razonamiento de gpt-oss: low, medium o high."
    )
    AI_MAX_HISTORY_MESSAGES: int = Field(
        default=12, ge=0, le=50, description="Mensajes previos que recuerda por conversación."
    )
    AI_RATE_LIMIT_PER_MINUTE: int = Field(
        default=8, ge=1, le=60, description="Mensajes al asistente por usuario y minuto."
    )

    @field_validator("BOT_TOKEN_ADMIN", "BOT_TOKEN_PROVIDER", "BOT_TOKEN_VISITOR")
    @classmethod
    def _validate_non_empty_token(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("El token del bot no puede estar vacío.")
        return value

    @field_validator("WEBHOOK_SECRET_ADMIN", "WEBHOOK_SECRET_PROVIDER", "WEBHOOK_SECRET_VISITOR")
    @classmethod
    def _validate_webhook_secret_format(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if not _TELEGRAM_SECRET_RE.fullmatch(raw):
            raise ValueError(
                "El secreto de webhook debe tener 1..256 caracteres en [A-Za-z0-9_-]."
            )
        return value

    @field_validator("WEBHOOK_BASE_URL")
    @classmethod
    def _validate_webhook_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith("https://"):
            raise ValueError("WEBHOOK_BASE_URL debe iniciar con https://")
        return cleaned

    @field_validator("DATABASE_URL")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL no puede estar vacío.")
        return cleaned

    @field_validator("TIMEZONE")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        cleaned = value.strip()
        try:
            ZoneInfo(cleaned)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Zona horaria inválida: {cleaned}") from exc
        return cleaned

    @field_validator("AI_REASONING_EFFORT")
    @classmethod
    def _validate_reasoning_effort(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"low", "medium", "high"}:
            raise ValueError("AI_REASONING_EFFORT debe ser low, medium o high.")
        return normalized

    @field_validator("GROQ_API_KEY")
    @classmethod
    def _empty_groq_key_is_none(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        return value

    @property
    def ai_active(self) -> bool:
        """El asistente funciona solo si está activado y hay clave de Groq."""
        return self.AI_ENABLED and self.GROQ_API_KEY is not None

    @field_validator("LOG_LEVEL")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in _VALID_LOG_LEVELS:
            raise ValueError(
                f"LOG_LEVEL inválido: {value}. Valores permitidos: {sorted(_VALID_LOG_LEVELS)}"
            )
        return normalized

    @model_validator(mode="after")
    def _validate_distinct_tokens_and_secrets(self) -> "Settings":
        tokens = [
            self.BOT_TOKEN_ADMIN.get_secret_value(),
            self.BOT_TOKEN_PROVIDER.get_secret_value(),
            self.BOT_TOKEN_VISITOR.get_secret_value(),
        ]
        if len(set(tokens)) != 3:
            raise ValueError("Los 3 BOT_TOKEN_* deben ser distintos entre sí.")

        secrets = [
            self.WEBHOOK_SECRET_ADMIN.get_secret_value(),
            self.WEBHOOK_SECRET_PROVIDER.get_secret_value(),
            self.WEBHOOK_SECRET_VISITOR.get_secret_value(),
        ]
        if len(set(secrets)) != 3:
            raise ValueError("Los 3 WEBHOOK_SECRET_* deben ser distintos entre sí.")

        # Error frecuente: copiar el id del bot (parte del token antes de ':') como admin.
        bot_ids = {token.split(":", 1)[0].strip() for token in tokens}
        if str(self.FIRST_ADMIN_TELEGRAM_ID) in bot_ids:
            raise ValueError(
                "FIRST_ADMIN_TELEGRAM_ID es el id de uno de los bots (la parte del token antes "
                "de ':'). Debe ser el id de TU cuenta de Telegram (consúltalo con @userinfobot)."
            )
        return self

    def bot_token_for(self, channel: BotChannel) -> str:
        """Retorna el token configurado para `channel`."""
        mapping = {
            BotChannel.ADMIN: self.BOT_TOKEN_ADMIN,
            BotChannel.PROVIDER: self.BOT_TOKEN_PROVIDER,
            BotChannel.VISITOR: self.BOT_TOKEN_VISITOR,
        }
        return mapping[channel].get_secret_value()

    def webhook_secret_for(self, channel: BotChannel) -> str:
        """Retorna el secreto de webhook configurado para `channel`."""
        mapping = {
            BotChannel.ADMIN: self.WEBHOOK_SECRET_ADMIN,
            BotChannel.PROVIDER: self.WEBHOOK_SECRET_PROVIDER,
            BotChannel.VISITOR: self.WEBHOOK_SECRET_VISITOR,
        }
        return mapping[channel].get_secret_value()

    def webhook_url_for(self, channel: BotChannel) -> str:
        """Construye la URL de webhook pública para `channel`."""
        return f"{self.WEBHOOK_BASE_URL}/webhook/telegram/{channel.value}"

    def all_secrets(self) -> tuple[str, ...]:
        """Retorna todos los tokens y secretos para enmascaramiento en logs."""
        secrets = [
            self.BOT_TOKEN_ADMIN.get_secret_value(),
            self.BOT_TOKEN_PROVIDER.get_secret_value(),
            self.BOT_TOKEN_VISITOR.get_secret_value(),
            self.WEBHOOK_SECRET_ADMIN.get_secret_value(),
            self.WEBHOOK_SECRET_PROVIDER.get_secret_value(),
            self.WEBHOOK_SECRET_VISITOR.get_secret_value(),
        ]
        if self.GROQ_API_KEY is not None:
            secrets.append(self.GROQ_API_KEY.get_secret_value())
        return tuple(secrets)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Carga y cachea la configuración validada desde variables de entorno."""
    return Settings()
