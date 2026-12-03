"""Cliente del modelo de lenguaje (Groq) detrás de una interfaz mínima y sustituible en pruebas."""

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from groq import AsyncGroq

from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ToolCall:
    """Una llamada a herramienta pedida por el modelo."""

    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str


@dataclass(frozen=True, slots=True)
class LLMReply:
    """Respuesta del modelo: texto final y/o llamadas a herramientas."""

    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMClient(Protocol):
    """Contrato del modelo de lenguaje usado por el agente."""

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        allow_tools: bool = True,
    ) -> LLMReply:
        """Genera la siguiente respuesta; con `allow_tools=False` debe responder solo texto."""
        ...


def parse_arguments(raw: str | None) -> dict[str, Any]:
    """Convierte los argumentos (texto JSON) en dict; ante JSON inválido devuelve `{}`."""
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


class GroqLLMClient:
    """Implementación con la API de Groq (compatible con llamadas a funciones)."""

    def __init__(
        self,
        api_key: str,
        model: str,
        reasoning_effort: str = "low",
        timeout_seconds: float = 30.0,
        max_completion_tokens: int = 2048,
    ) -> None:
        self._client = AsyncGroq(api_key=api_key, timeout=timeout_seconds, max_retries=1)
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._max_completion_tokens = max_completion_tokens

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        allow_tools: bool = True,
    ) -> LLMReply:
        kwargs: dict[str, Any] = {}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto" if allow_tools else "none"
        # Los mensajes y herramientas se construyen como dicts JSON; los TypedDict del SDK
        # describen exactamente esa forma, así que se llama sin la sobrecarga tipada.
        completions: Any = self._client.chat.completions
        response = await completions.create(
            model=self._model,
            messages=messages,
            temperature=0.2,
            max_completion_tokens=self._max_completion_tokens,
            reasoning_effort=self._reasoning_effort,
            include_reasoning=False,
            **kwargs,
        )
        message = response.choices[0].message
        calls = [
            ToolCall(
                id=call.id,
                name=call.function.name,
                arguments=parse_arguments(call.function.arguments),
                raw_arguments=call.function.arguments or "{}",
            )
            for call in (message.tool_calls or [])
        ]
        return LLMReply(content=message.content, tool_calls=calls)

    async def close(self) -> None:
        await self._client.close()
