"""Pruebas de logging estructurado JSON y redacción de secretos/PII."""

import json
import logging

import pytest
from app.core.logging import configure_logging


def test_structured_logging_outputs_json_and_masks_secrets_and_pii(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """El logger JSON nunca expone el BOT_TOKEN, WEBHOOK_SECRET ni atributos PII."""
    bot_token = "123456789:AABBCCDDEEFFGGHHIIJJKKLLMMNNOO"
    webhook_secret = "super_secret_webhook_token"
    configure_logging(log_level="INFO", secrets=(bot_token, webhook_secret))

    logger = logging.getLogger("test.security")
    logger.info(
        f"Llamada con token {bot_token} y secreto {webhook_secret}",
        extra={
            "event": "test_event",
            "username": "visitante_secreto",
            "phone": "3001234567",
            "update_id": 42,
        },
    )

    captured = capsys.readouterr().out.strip()
    parsed = json.loads(captured)

    assert parsed["level"] == "INFO"
    assert parsed["event"] == "test_event"
    assert parsed["update_id"] == 42
    assert bot_token not in captured
    assert webhook_secret not in captured
    assert "visitante_secreto" not in captured
    assert "3001234567" not in captured
