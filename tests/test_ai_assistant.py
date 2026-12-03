"""Asistente de IA: lenguaje natural sobre las mismas pantallas, botones y permisos del bot.

Se usa un modelo simulado con guion (qué herramienta pide y qué responde) para comprobar el
comportamiento del sistema sin depender de Groq.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.ai.agent import ConversationAgent
from app.ai.llm import LLMReply, ToolCall
from app.ai.models import AIConversation
from app.bot.callbacks import SearchCb
from app.core.enums import OfferType
from app.core.i18n import t
from sqlalchemy import select

from tests.harness import Harness
from tests.test_phases_5_to_9 import (  # noqa: F401 - fixtures reutilizadas
    ADMIN,
    ADMIN_TG,
    PROV1_TG,
    PROVIDER,
    VISITOR,
    VISITOR_TG,
    World,
    _direct_approved_offer,
    db_engine,
    session_factory,
    world,
)

Step = Callable[[list[dict[str, Any]]], LLMReply]


def call(name: str, **arguments: Any) -> Step:
    """Paso del guion: el modelo pide ejecutar una herramienta."""

    def step(_messages: list[dict[str, Any]]) -> LLMReply:
        raw = json.dumps(arguments)
        return LLMReply(content=None, tool_calls=[ToolCall("c1", name, arguments, raw)])

    return step


def say(text: str) -> Step:
    """Paso del guion: el modelo responde con texto."""
    return lambda _messages: LLMReply(content=text)


@dataclass
class ScriptedLLM:
    """Modelo simulado: devuelve los pasos del guion en orden y registra cada petición."""

    script: list[Step] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    fail: bool = False

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        allow_tools: bool = True,
    ) -> LLMReply:
        if self.fail:
            raise RuntimeError("API de IA caída")
        self.requests.append(
            {
                "messages": [dict(m) for m in messages],
                "tools": [tool["function"]["name"] for tool in tools],
                "allow_tools": allow_tools,
            }
        )
        step = self.script.pop(0) if self.script else say("Listo.")
        return step(messages)

    def tool_results(self) -> list[dict[str, Any]]:
        last = self.requests[-1]["messages"]
        return [json.loads(m["content"]) for m in last if m["role"] == "tool"]


def _with_ai(w: World, llm: ScriptedLLM, rate_limit: int = 20) -> Harness:
    agent = ConversationAgent(llm, max_history=12, rate_limit_per_minute=rate_limit)
    return Harness(w.factory, ai_agent=agent)


async def test_natural_language_search_applies_filters_and_shows_real_results(
    world: World,  # noqa: F811
) -> None:
    hotel = await _direct_approved_offer(world, "Hotel Aurora")
    await _direct_approved_offer(world, "Restaurante Sabor", offer_type=OfferType.RESTAURANTE)
    llm = ScriptedLLM(
        [
            call("buscar_ofertas", municipio="manizales", tipo="alojamiento"),
            say("Aquí tienes los alojamientos en Manizales."),
        ]
    )
    h = _with_ai(world, llm)

    await h.say(VISITOR, VISITOR_TG, "quiero ver hoteles en manizales")

    texts = h.texts(VISITOR, VISITOR_TG)
    # Se muestra la lista real del sistema (1 alojamiento), con sus botones de detalle
    assert t("search.results_title", "es", total=1, page=1, total_pages=1) in texts
    assert SearchCb(action="detail", value=hotel).pack() in h.keyboards(VISITOR, VISITOR_TG)
    assert texts[-1] == "Aquí tienes los alojamientos en Manizales."
    # El modelo recibe el resultado de la herramienta para redactar la respuesta
    result = llm.tool_results()[0]
    assert result["ok"] is True
    assert result["filtros_aplicados"] == {"municipio": "Manizales", "tipo": "alojamiento"}
    assert [o["nombre"] for o in result["primeros"]] == ["Hotel Aurora"]
    # La paginación de botones sigue funcionando sobre esos filtros
    await h.press(VISITOR, VISITOR_TG, SearchCb(action="page", page=1).pack())
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t(
        "search.results_title", "es", total=1, page=1, total_pages=1
    )


async def test_unknown_municipality_is_reported_to_the_model(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM([call("buscar_ofertas", municipio="Bogotá"), say("No tengo Bogotá.")])
    h = _with_ai(world, llm)
    await h.say(VISITOR, VISITOR_TG, "hoteles en bogotá")
    result = llm.tool_results()[0]
    assert result["ok"] is False
    assert "Manizales" in result["municipios_disponibles"]
    assert h.texts(VISITOR, VISITOR_TG)[-1] == "No tengo Bogotá."


async def test_menu_request_shows_the_real_menu(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM([call("mostrar_menu"), say("Este es el menú.")])
    h = _with_ai(world, llm)
    await h.say(VISITOR, VISITOR_TG, "quiero ver el menú")
    texts = h.texts(VISITOR, VISITOR_TG)
    assert t("welcome.visitante", "es") in texts
    assert "menu:search" in h.keyboards(VISITOR, VISITOR_TG)


async def test_offer_detail_by_name_opens_real_detail(world: World) -> None:  # noqa: F811
    await _direct_approved_offer(world, "Hotel Aurora")
    llm = ScriptedLLM([call("ver_detalle_oferta", nombre="aurora"), say("Mira el detalle.")])
    h = _with_ai(world, llm)
    await h.say(VISITOR, VISITOR_TG, "muéstrame el hotel aurora")
    assert any("Hotel Aurora" in tx for tx in h.texts(VISITOR, VISITOR_TG)[:-1])
    assert llm.tool_results()[0]["ok"] is True


async def test_each_bot_only_offers_tools_of_its_channel_and_role(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM()
    h = _with_ai(world, llm)
    await h.say(VISITOR, VISITOR_TG, "hola")
    await h.say(ADMIN, ADMIN_TG, "hola")
    await h.say(PROVIDER, PROV1_TG, "hola")
    visitor_tools, admin_tools, provider_tools = (set(r["tools"]) for r in llm.requests)

    assert {"buscar_ofertas", "ver_eventos", "solicitar_informacion"} <= visitor_tools
    assert not visitor_tools & {"ver_reportes", "crear_oferta", "gestionar_prestadores"}
    assert {"ver_reportes", "ver_auditoria", "gestionar_prestadores"} <= admin_tools
    assert not admin_tools & {"buscar_ofertas", "crear_oferta"}
    assert {"crear_oferta", "ver_mis_ofertas", "ver_solicitudes"} <= provider_tools
    assert not provider_tools & {"ver_reportes", "buscar_ofertas"}


async def test_tool_outside_role_is_refused_and_runs_nothing(world: World) -> None:  # noqa: F811
    # Aunque el modelo pidiera una herramienta de admin desde el bot de visitantes...
    llm = ScriptedLLM([call("ver_reportes"), say("No puedo hacer eso aquí.")])
    h = _with_ai(world, llm)
    await h.say(VISITOR, VISITOR_TG, "dame los reportes")
    assert llm.tool_results()[0]["ok"] is False
    assert not any(t("report.title", "es") in tx for tx in h.texts(VISITOR, VISITOR_TG))


async def test_admin_can_ask_for_reports_in_natural_language(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM([call("ver_reportes"), say("Aquí están los reportes.")])
    h = _with_ai(world, llm)
    await h.say(ADMIN, ADMIN_TG, "muéstrame los reportes")
    assert any(t("report.title", "es") in tx for tx in h.texts(ADMIN, ADMIN_TG))


async def test_commands_buttons_and_forms_keep_priority_over_the_assistant(
    world: World,  # noqa: F811
) -> None:
    llm = ScriptedLLM()
    h = _with_ai(world, llm)
    await h.say(VISITOR, VISITOR_TG, "/eventos")
    await h.press(VISITOR, VISITOR_TG, "menu:help")
    # Formulario de búsqueda: el texto lo procesa el formulario, no la IA
    await h.say(VISITOR, VISITOR_TG, "/buscar")
    await h.say(VISITOR, VISITOR_TG, "cualquier texto")
    assert llm.requests == []


async def test_text_during_a_form_without_text_input_gets_a_hint(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM()
    h = _with_ai(world, llm)
    new_provider = 2999
    await h.press(PROVIDER, new_provider, "lang:es")
    await h.say(PROVIDER, new_provider, "/registrar")
    await h.say(PROVIDER, new_provider, "Mi Empresa")  # siguiente paso: tipo, solo con botones
    await h.say(PROVIDER, new_provider, "quiero ofrecer un hotel")
    assert llm.requests == []
    assert h.texts(PROVIDER, new_provider)[-1] == t("ai.in_form", "es")


async def test_without_ai_configured_the_bot_answers_with_the_menu(world: World) -> None:  # noqa: F811
    h = world.h  # Harness sin asistente
    await h.say(VISITOR, VISITOR_TG, "quiero ver hoteles")
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t("ai.unavailable", "es")
    assert "menu:search" in h.keyboards(VISITOR, VISITOR_TG)


async def test_ai_failure_falls_back_to_menu(world: World) -> None:  # noqa: F811
    h = _with_ai(world, ScriptedLLM(fail=True))
    await h.say(VISITOR, VISITOR_TG, "hola")
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t("ai.error", "es")
    assert "menu:search" in h.keyboards(VISITOR, VISITOR_TG)


async def test_rate_limit_per_user(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM()
    h = _with_ai(world, llm, rate_limit=1)
    await h.say(VISITOR, VISITOR_TG, "hola")
    await h.say(VISITOR, VISITOR_TG, "otra vez")
    assert len(llm.requests) == 1
    assert h.texts(VISITOR, VISITOR_TG)[-1] == t("ai.rate_limited", "es")


async def test_conversation_history_is_remembered_and_saved(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM([say("¡Hola! ¿Qué buscas?"), say("Perfecto.")])
    h = _with_ai(world, llm)
    await h.say(VISITOR, VISITOR_TG, "hola")
    await h.say(VISITOR, VISITOR_TG, "algo en villamaría")

    second = llm.requests[1]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "user"]
    assert second[2]["content"] == "¡Hola! ¿Qué buscas?"
    async with world.factory() as session:
        stored = (await session.execute(select(AIConversation))).scalars().all()
        assert len(stored) == 1
        assert [m["content"] for m in stored[0].messages] == [
            "hola",
            "¡Hola! ¿Qué buscas?",
            "algo en villamaría",
            "Perfecto.",
        ]


async def test_reply_language_follows_user_preference(world: World) -> None:  # noqa: F811
    llm = ScriptedLLM()
    h = _with_ai(world, llm)
    await h.press(VISITOR, VISITOR_TG, "lang:en")
    await h.say(VISITOR, VISITOR_TG, "show me hotels")
    assert "Responde SIEMPRE en inglés" in llm.requests[0]["messages"][0]["content"]
