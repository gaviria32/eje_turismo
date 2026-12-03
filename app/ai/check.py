"""Diagnóstico del asistente: `python -m app.ai.check`.

Comprueba la clave y el modelo de Groq y muestra qué herramienta elige la IA para unas frases
de ejemplo en cada bot. No envía nada a Telegram ni modifica la base de datos.
"""

import asyncio
import sys

from app.ai.agent import build_system_prompt
from app.ai.llm import GroqLLMClient
from app.ai.tools import tools_for
from app.core.config import get_settings
from app.core.enums import BotChannel, ProviderStatus, UserRole
from app.users.auth import Actor

SAMPLES: tuple[tuple[BotChannel, UserRole, str], ...] = (
    (BotChannel.VISITOR, UserRole.VISITANTE, "quiero ver el menú"),
    (BotChannel.VISITOR, UserRole.VISITANTE, "busco hoteles en Villamaría"),
    (BotChannel.VISITOR, UserRole.VISITANTE, "qué eventos hay"),
    (BotChannel.PROVIDER, UserRole.PRESTADOR, "quiero publicar una nueva oferta"),
    (BotChannel.ADMIN, UserRole.ADMIN, "muéstrame las ofertas pendientes de revisar"),
)


async def main() -> int:
    settings = get_settings()
    if settings.GROQ_API_KEY is None:
        print("Falta GROQ_API_KEY en .env: el asistente está apagado.")
        return 1
    if not settings.AI_ENABLED:
        print("AI_ENABLED=false en .env: el asistente está apagado.")
    client = GroqLLMClient(
        api_key=settings.GROQ_API_KEY.get_secret_value(),
        model=settings.AI_MODEL,
        reasoning_effort=settings.AI_REASONING_EFFORT,
    )
    print(f"Modelo: {settings.AI_MODEL}\n")
    failures = 0
    try:
        for channel, role, text in SAMPLES:
            actor = Actor(
                user_id=0,
                telegram_id=0,
                role=role,
                provider_status=ProviderStatus.APROBADO if role == UserRole.PRESTADOR else None,
                language="es",
                channel=channel,
            )
            tools = [tool.schema() for tool in tools_for(actor)]
            messages = [
                {"role": "system", "content": build_system_prompt(actor)},
                {"role": "user", "content": text},
            ]
            try:
                reply = await client.complete(messages, tools)
            except Exception as exc:  # noqa: BLE001 - diagnóstico: mostrar y seguir
                failures += 1
                print(f"[{channel.value}] «{text}» -> ERROR {type(exc).__name__}: {exc}")
                continue
            if reply.tool_calls:
                chosen = ", ".join(f"{c.name}({c.arguments})" for c in reply.tool_calls)
                print(f"[{channel.value}] «{text}» -> {chosen}")
            else:
                print(f"[{channel.value}] «{text}» -> (texto) {reply.content}")
    finally:
        await client.close()
    print("\nOK" if failures == 0 else f"\n{failures} frase(s) con error")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
