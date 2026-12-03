"""Logging estructurado en JSON que redacta tokens y datos personales innecesarios."""

import json
import logging
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)

_SENSITIVE_EXTRA_KEYS = frozenset(
    {
        "token",
        "bot_token",
        "secret",
        "webhook_secret",
        "password",
        "database_url",
        "authorization",
        "x-telegram-bot-api-secret-token",
        "username",
        "first_name",
        "last_name",
        "full_name",
        "phone",
        "email",
        "text",
        "message_text",
    }
)

_BOT_TOKEN_PATTERN = re.compile(r"(?:bot)?\d{6,}:[A-Za-z0-9_-]{10,}")
_DB_CRED_PATTERN = re.compile(r"(postgresql(?:\+\w+)?://[^:\s]+:)([^@\s]+)(@)")


class SensitiveDataFilter(logging.Filter):
    """Enmascara secretos y redacta atributos personales antes de serializar los logs."""

    def __init__(self, secrets: Sequence[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(s for s in secrets if s)

    def _scrub_text(self, text: str) -> str:
        scrubbed = _BOT_TOKEN_PATTERN.sub("[REDACTED_TOKEN]", text)
        scrubbed = _DB_CRED_PATTERN.sub(r"\1[REDACTED]\3", scrubbed)
        for secret in self._secrets:
            if secret in scrubbed:
                scrubbed = scrubbed.replace(secret, "[REDACTED]")
        return scrubbed

    def _scrub_args(self, args: Any) -> Any:
        if isinstance(args, tuple):
            return tuple(self._scrub_text(a) if isinstance(a, str) else a for a in args)
        if isinstance(args, dict):
            return {
                k: "[REDACTED]"
                if k.lower() in _SENSITIVE_EXTRA_KEYS
                else (self._scrub_text(v) if isinstance(v, str) else v)
                for k, v in args.items()
            }
        return args

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._scrub_text(record.msg)
        if record.args:
            record.args = self._scrub_args(record.args)

        for key in list(record.__dict__.keys()):
            if key in _STANDARD_RECORD_ATTRS or key.startswith("_"):
                continue
            if key.lower() in _SENSITIVE_EXTRA_KEYS:
                record.__dict__[key] = "[REDACTED]"
            elif isinstance(record.__dict__[key], str):
                record.__dict__[key] = self._scrub_text(record.__dict__[key])
        return True


class JsonLogFormatter(logging.Formatter):
    """Formateador JSON estructurado de una línea por evento."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key.startswith("_"):
                continue
            payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(log_level: str = "INFO", secrets: Sequence[str] = ()) -> None:
    """Configura el logger raíz en formato JSON con redacción de secretos y PII."""
    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    handler.addFilter(SensitiveDataFilter(secrets=secrets))

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level.upper())

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(logger_name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Obtiene un logger con el nombre del módulo."""
    return logging.getLogger(name)
