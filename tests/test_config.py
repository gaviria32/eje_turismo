"""Pruebas de validación de configuración al arranque."""

import pytest
from app.core.config import Settings
from pydantic import ValidationError

REQUIRED_ENV_VARS = {
    "BOT_TOKEN_ADMIN": "111111111:TEST_TOKEN_ADMIN_SECRET",
    "BOT_TOKEN_PROVIDER": "222222222:TEST_TOKEN_PROVIDER_SECRET",
    "BOT_TOKEN_VISITOR": "333333333:TEST_TOKEN_VISITOR_SECRET",
    "WEBHOOK_BASE_URL": "https://example.ngrok-free.app",
    "WEBHOOK_SECRET_ADMIN": "secret_admin_value",
    "WEBHOOK_SECRET_PROVIDER": "secret_provider_value",
    "WEBHOOK_SECRET_VISITOR": "secret_visitor_value",
    "DATABASE_URL": "postgresql+asyncpg://postgres:postgres@localhost:5432/eje_turismo",
    "FIRST_ADMIN_TELEGRAM_ID": "987654321",
}


def test_config_loads_defaults_when_required_vars_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida que los valores por defecto se asignan cuando están las obligatorias."""
    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("TIMEZONE", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)

    settings = Settings(_env_file=None)

    assert settings.TIMEZONE == "America/Bogota"
    assert settings.LOG_LEVEL == "INFO"
    assert settings.FIRST_ADMIN_TELEGRAM_ID == 987654321
    assert settings.SCHEDULER_ENABLED is True
    assert settings.AUTO_SET_WEBHOOK is False


@pytest.mark.parametrize("missing_var", list(REQUIRED_ENV_VARS.keys()))
def test_config_fails_when_required_var_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    missing_var: str,
) -> None:
    """Falla al instanciar Settings si falta cualquiera de las variables obligatorias."""
    for key, value in REQUIRED_ENV_VARS.items():
        if key == missing_var:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_config_fails_on_invalid_timezone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rechaza una zona horaria inexistente."""
    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("TIMEZONE", "Invalid/Zone")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_config_fails_on_invalid_log_level(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rechaza un nivel de logging no soportado."""
    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("LOG_LEVEL", "VERBOSE")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_config_rejects_duplicate_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los tres tokens deben ser distintos (un bot por canal)."""
    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("BOT_TOKEN_PROVIDER", REQUIRED_ENV_VARS["BOT_TOKEN_ADMIN"])

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_config_rejects_first_admin_equal_to_a_bot_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """El admin inicial debe ser una persona, no el id de un bot (prefijo del token)."""
    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("FIRST_ADMIN_TELEGRAM_ID", "111111111")

    with pytest.raises(ValidationError, match="FIRST_ADMIN_TELEGRAM_ID"):
        Settings(_env_file=None)


def test_config_rejects_duplicate_webhook_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los tres secretos de webhook deben ser distintos."""
    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("WEBHOOK_SECRET_VISITOR", REQUIRED_ENV_VARS["WEBHOOK_SECRET_ADMIN"])

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_config_rejects_non_https_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """WEBHOOK_BASE_URL debe ser HTTPS."""
    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("WEBHOOK_BASE_URL", "http://example.com")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_config_resolves_token_secret_and_url_per_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cada canal resuelve su propio token, secreto y URL de webhook."""
    from app.core.enums import BotChannel

    for key, value in REQUIRED_ENV_VARS.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=None)

    assert settings.bot_token_for(BotChannel.ADMIN) == REQUIRED_ENV_VARS["BOT_TOKEN_ADMIN"]
    assert settings.webhook_secret_for(BotChannel.VISITOR) == "secret_visitor_value"
    assert settings.webhook_url_for(BotChannel.PROVIDER) == (
        "https://example.ngrok-free.app/webhook/telegram/provider"
    )
