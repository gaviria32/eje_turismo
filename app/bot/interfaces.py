from typing import Any, Protocol


class BotWebhookHandler(Protocol):
    """Contrato público del adaptador de webhook de Telegram (RF-018)."""

    async def process_update(self, payload: dict[str, Any], secret_token: str | None) -> None: ...
