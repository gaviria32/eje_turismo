"""Agente conversacional: entiende lenguaje natural y actúa con las herramientas del bot."""

import json
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LLMClient
from app.ai.models import AIConversation
from app.ai.tools import ToolContext, ToolSpec, tools_for
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.core.logging import get_logger
from app.users.auth import Actor

logger = get_logger(__name__)

MAX_TOOL_ROUNDS = 4
MAX_USER_TEXT = 1000
MAX_REPLY_TEXT = 3500

_ROLE_CONTEXT = {
    BotChannel.VISITOR: (
        "Estás en el bot de VISITANTES. Ayudas a turistas a descubrir ofertas (alojamiento, "
        "restaurantes, atractivos, rutas y eventos), ver su detalle y pedir información."
    ),
    BotChannel.PROVIDER: (
        "Estás en el bot de PRESTADORES de servicios turísticos. Ayudas a registrarse, crear y "
        "gestionar ofertas y responder solicitudes de turistas."
    ),
    BotChannel.ADMIN: (
        "Estás en el bot de ADMINISTRACIÓN. Ayudas al administrador a revisar ofertas y "
        "prestadores, gestionar municipios, categorías y roles, y consultar reportes y auditoría."
    ),
}


def _status_line(actor: Actor) -> str:
    if actor.channel != BotChannel.PROVIDER:
        return ""
    if actor.role == UserRole.VISITANTE:
        return "El usuario aún no está registrado como prestador."
    status = actor.provider_status or ProviderStatus.PENDIENTE
    if status == ProviderStatus.APROBADO:
        return "El usuario es un prestador aprobado."
    return (
        f"El registro del prestador está '{status}': todavía no puede crear ofertas ni ver "
        "solicitudes. Explícaselo con amabilidad."
    )


def build_system_prompt(actor: Actor) -> str:
    """Instrucciones del asistente para el canal, rol e idioma del usuario."""
    language = "inglés" if actor.language == "en" else "español"
    parts = [
        "Eres el asistente de Eje Turismo, la plataforma de turismo de Manizales y el Eje "
        "Cafetero (Colombia) en Telegram.",
        _ROLE_CONTEXT[actor.channel],
        _status_line(actor),
        f"Responde SIEMPRE en {language}, en tono cercano y breve (1 a 3 frases).",
        "Cómo trabajar:",
        "- Para mostrar información o abrir una pantalla, usa SIEMPRE una herramienta: el "
        "usuario verá la pantalla real del bot con sus botones. No describas tú las pantallas.",
        "- Si el usuario menciona municipio, tipo, categoría o palabras concretas, aplica esos "
        "filtros directamente en buscar_ofertas, sin preguntar antes.",
        "- No inventes ofertas, precios, horarios ni contactos: solo existe lo que devuelven "
        "las herramientas.",
        "- Si una herramienta devuelve ok=false, explica el motivo y sugiere una alternativa.",
        "- Las acciones que cambian algo (aprobar, rechazar, enviar, suspender...) las confirma "
        "el usuario con los botones que aparecen; tú nunca digas que ya se hicieron.",
        "- Tras usar una herramienta, responde con una frase corta que acompañe lo mostrado.",
        "- Si piden algo que no tiene que ver con el turismo ni con el bot, dilo amablemente "
        "y ofrece el menú.",
    ]
    return "\n".join(p for p in parts if p)


class RateLimiter:
    """Límite simple de mensajes por usuario en una ventana de 60 s (en memoria)."""

    def __init__(self, per_minute: int) -> None:
        self._per_minute = per_minute
        self._hits: dict[tuple[str, int], deque[float]] = defaultdict(deque)

    def allow(self, key: tuple[str, int]) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= self._per_minute:
            return False
        hits.append(now)
        return True


@dataclass(frozen=True, slots=True)
class AgentReply:
    """Resultado de un turno del agente."""

    text: str | None
    actions: list[str]


class ConversationAgent:
    """Orquesta el diálogo: historial, modelo, herramientas y respuesta final."""

    def __init__(
        self,
        llm: LLMClient,
        *,
        max_history: int = 12,
        rate_limit_per_minute: int = 8,
    ) -> None:
        self._llm = llm
        self._max_history = max_history
        self.rate_limiter = RateLimiter(rate_limit_per_minute)

    async def _load_history(self, session: AsyncSession, user_id: int) -> list[dict[str, Any]]:
        row = await session.get(AIConversation, user_id)
        if row is None or self._max_history == 0:
            return []
        return [m for m in row.messages if m.get("role") in {"user", "assistant"}][
            -self._max_history :
        ]

    async def _save_history(
        self, session: AsyncSession, user_id: int, history: list[dict[str, Any]]
    ) -> None:
        trimmed = history[-self._max_history :] if self._max_history else []
        row = await session.get(AIConversation, user_id)
        if row is None:
            session.add(AIConversation(user_id=user_id, messages=trimmed))
        else:
            row.messages = trimmed
        await session.flush()

    async def _run_tool(self, ctx: ToolContext, tool: ToolSpec | None, args: dict[str, Any]) -> str:
        if tool is None:
            return json.dumps({"ok": False, "error": "Herramienta no disponible."})
        try:
            return await tool.handler(ctx, args)
        except Exception as exc:  # noqa: BLE001 - el modelo debe poder seguir la conversación
            logger.warning(
                "Fallo en herramienta del asistente",
                extra={
                    "event": "ai_tool_failed",
                    "tool": tool.name,
                    "error_type": type(exc).__name__,
                },
            )
            return json.dumps({"ok": False, "error": "No se pudo completar la acción."})

    async def reply(self, ctx: ToolContext, user_text: str) -> AgentReply:
        """Procesa un mensaje del usuario y devuelve el texto final a enviar."""
        started = time.perf_counter()
        actor = ctx.actor
        text = user_text.strip()[:MAX_USER_TEXT]
        available = {tool.name: tool for tool in tools_for(actor)}
        schemas = [tool.schema() for tool in available.values()]

        history = await self._load_history(ctx.session, actor.user_id)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(actor)},
            *history,
            {"role": "user", "content": text},
        ]

        final_text: str | None = None
        used: list[str] = []
        for round_number in range(MAX_TOOL_ROUNDS + 1):
            allow_tools = round_number < MAX_TOOL_ROUNDS
            reply = await self._llm.complete(messages, schemas, allow_tools=allow_tools)
            if not reply.tool_calls or not allow_tools:
                final_text = (reply.content or "").strip() or None
                break
            messages.append(
                {
                    "role": "assistant",
                    "content": reply.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {"name": call.name, "arguments": call.raw_arguments},
                        }
                        for call in reply.tool_calls
                    ],
                }
            )
            for call in reply.tool_calls:
                used.append(call.name)
                result = await self._run_tool(ctx, available.get(call.name), call.arguments)
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": result}
                )

        if final_text:
            final_text = final_text[:MAX_REPLY_TEXT]
        history += [{"role": "user", "content": text}]
        if final_text:
            history.append({"role": "assistant", "content": final_text})
        await self._save_history(ctx.session, actor.user_id, history)

        logger.info(
            "Respuesta del asistente",
            extra={
                "event": "ai_reply",
                "channel": actor.channel.value,
                "tools": used,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        return AgentReply(text=final_text, actions=list(ctx.actions))
