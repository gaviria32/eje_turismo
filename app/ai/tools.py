"""Herramientas del asistente: cada una ejecuta un comando o botón real del sistema.

El asistente no tiene atajos propios hacia la base de datos para *cambiar* nada: cuando el
usuario pide algo, la herramienta envía al bot el mismo comando (`/buscar`, `/ofertas`...) o
pulsa el mismo botón que usaría la persona. Así se reutilizan las pantallas, la paginación, las
confirmaciones y, sobre todo, las comprobaciones de permisos de cada canal y rol (AC-014).

Las únicas lecturas directas son de catálogo (municipios, categorías, ofertas visibles), que el
modelo necesita para traducir "hoteles en Villamaría" en filtros concretos.
"""

import itertools
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, Update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdminNavCb, OfferAdminCb, RequestCb, SearchCb
from app.bot.states.visitor import SearchForm
from app.core.enums import BotChannel, OfferType, ProviderStatus, UserRole
from app.core.text import normalize_name
from app.offers.queries import ADMIN_OFFER_FILTERS, OfferQueryService
from app.offers.taxonomy.service import TaxonomyService
from app.users.auth import Actor

# Ids de update sintéticos: muy por encima de los de Telegram y distintos en cada llamada.
_SYNTHETIC_IDS = itertools.count(int(time.time()) * 1000)

ToolHandler = Callable[["ToolContext", dict[str, Any]], Awaitable[str]]


@dataclass
class ToolContext:
    """Todo lo que una herramienta necesita para actuar en nombre del usuario."""

    actor: Actor
    message: Message
    state: FSMContext
    session: AsyncSession
    dispatcher: Dispatcher
    bot: Bot
    actions: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ToolSpec:
    """Definición de una herramienta y en qué contexto está disponible."""

    name: str
    description: str
    handler: ToolHandler
    available: Callable[[Actor], bool]
    parameters: dict[str, Any] = field(
        default_factory=lambda: {"type": "object", "properties": {}, "additionalProperties": False}
    )

    def schema(self) -> dict[str, Any]:
        """Formato de herramienta de la API de chat (tipo `function`)."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


def _result(ok: bool, **data: Any) -> str:
    return json.dumps({"ok": ok, **data}, ensure_ascii=False, default=str)


# ---------------------------------------------------------------------- acciones sintéticas
def _sender(ctx: ToolContext) -> dict[str, Any]:
    user = ctx.message.from_user
    assert user is not None
    return user.model_dump(mode="json", exclude_none=True)


def _chat(ctx: ToolContext) -> dict[str, Any]:
    return {"id": ctx.message.chat.id, "type": "private"}


async def _feed(ctx: ToolContext, raw: dict[str, Any]) -> bool:
    update = Update.model_validate(raw, context={"bot": ctx.bot})
    result = await ctx.dispatcher.feed_update(bot=ctx.bot, update=update)
    return result is not UNHANDLED


async def run_command(ctx: ToolContext, command: str) -> bool:
    """Envía al bot un comando como si el usuario lo hubiera escrito."""
    uid = next(_SYNTHETIC_IDS)
    ctx.actions.append(command)
    return await _feed(
        ctx,
        {
            "update_id": uid,
            "message": {
                "message_id": ctx.message.message_id,
                "date": int(ctx.message.date.timestamp()),
                "chat": _chat(ctx),
                "from": _sender(ctx),
                "text": command,
                "entities": [
                    {"offset": 0, "length": len(command.split()[0]), "type": "bot_command"}
                ],
            },
        },
    )


async def press_button(ctx: ToolContext, data: str) -> bool:
    """Pulsa un botón inline (callback_data) como si el usuario lo hubiera tocado."""
    uid = next(_SYNTHETIC_IDS)
    ctx.actions.append(data)
    return await _feed(
        ctx,
        {
            "update_id": uid,
            "callback_query": {
                "id": f"ai{uid}",
                "from": _sender(ctx),
                "chat_instance": "assistant",
                "data": data,
                "message": {
                    "message_id": ctx.message.message_id,
                    "date": int(ctx.message.date.timestamp()),
                    "chat": _chat(ctx),
                    "text": ctx.message.text or "",
                },
            },
        },
    )


def _shown(ok: bool, what: str) -> str:
    if ok:
        return _result(True, mostrado=what)
    return _result(False, error="Esa opción no está disponible para este usuario.")


# ---------------------------------------------------------------------- disponibilidad
def _visitor(actor: Actor) -> bool:
    return actor.channel == BotChannel.VISITOR


def _admin(actor: Actor) -> bool:
    return actor.channel == BotChannel.ADMIN and actor.role == UserRole.ADMIN


def _provider_unregistered(actor: Actor) -> bool:
    return actor.channel == BotChannel.PROVIDER and actor.role == UserRole.VISITANTE


def _provider_approved(actor: Actor) -> bool:
    return (
        actor.channel == BotChannel.PROVIDER
        and actor.role == UserRole.PRESTADOR
        and actor.provider_status == ProviderStatus.APROBADO
    )


def _anyone(_actor: Actor) -> bool:
    return True


# ---------------------------------------------------------------------- comunes
def _command_tool(
    name: str, description: str, command: str, what: str, available: Callable[[Actor], bool]
) -> ToolSpec:
    async def handler(ctx: ToolContext, _args: dict[str, Any]) -> str:
        return _shown(await run_command(ctx, command), what)

    return ToolSpec(name=name, description=description, handler=handler, available=available)


def _button_tool(
    name: str, description: str, data: str, what: str, available: Callable[[Actor], bool]
) -> ToolSpec:
    async def handler(ctx: ToolContext, _args: dict[str, Any]) -> str:
        return _shown(await press_button(ctx, data), what)

    return ToolSpec(name=name, description=description, handler=handler, available=available)


# ---------------------------------------------------------------------- catálogo
def _best_match(query: str, options: list[tuple[int, str]]) -> tuple[int, str] | None:
    wanted = normalize_name(query)
    if not wanted:
        return None
    exact = [o for o in options if normalize_name(o[1]) == wanted]
    if exact:
        return exact[0]
    partial = [
        o for o in options if wanted in normalize_name(o[1]) or normalize_name(o[1]) in wanted
    ]
    return partial[0] if len(partial) == 1 else None


async def _list_municipalities(ctx: ToolContext, _args: dict[str, Any]) -> str:
    rows = await TaxonomyService(ctx.session).list_active_municipalities()
    return _result(True, municipios=[m.name for m in rows])


async def _list_categories(ctx: ToolContext, args: dict[str, Any]) -> str:
    service = TaxonomyService(ctx.session)
    types = [OfferType(args["tipo"])] if args.get("tipo") in set(OfferType) else list(OfferType)
    data = {str(ot): [c.name for c in await service.list_active_categories(ot)] for ot in types}
    return _result(True, categorias_por_tipo=data)


async def _search_offers(ctx: ToolContext, args: dict[str, Any]) -> str:
    """Muestra la lista de resultados filtrada, igual que la búsqueda guiada por botones."""
    taxonomy = TaxonomyService(ctx.session)
    filters: dict[str, Any] = {}
    applied: dict[str, str] = {}

    if args.get("municipio"):
        municipalities = await taxonomy.list_active_municipalities()
        match = _best_match(str(args["municipio"]), [(m.id, m.name) for m in municipalities])
        if match is None:
            return _result(
                False,
                error=f"No hay un municipio activo llamado '{args['municipio']}'.",
                municipios_disponibles=[m.name for m in municipalities],
            )
        filters["municipality_id"], applied["municipio"] = match

    offer_type: OfferType | None = None
    if args.get("tipo") in set(OfferType):
        offer_type = OfferType(args["tipo"])
        filters["offer_type"] = str(offer_type)
        applied["tipo"] = str(offer_type)

    if args.get("categoria"):
        types = [offer_type] if offer_type else list(OfferType)
        options: list[tuple[int, str]] = []
        for ot in types:
            options += [(c.id, c.name) for c in await taxonomy.list_active_categories(ot)]
        cat_match = _best_match(str(args["categoria"]), options)
        if cat_match is not None:
            filters["category_id"], applied["categoria"] = cat_match

    keyword = str(args.get("palabra_clave") or "").strip()[:100]
    if keyword:
        filters["keyword"] = keyword
        applied["palabra_clave"] = keyword

    items, total = await OfferQueryService(ctx.session).search_visible(
        municipality_id=filters.get("municipality_id"),
        category_id=filters.get("category_id"),
        offer_type=offer_type,
        keyword=filters.get("keyword"),
        page=1,
        page_size=5,
        language=ctx.actor.language or "es",
    )
    # Mismo estado que deja la búsqueda guiada: así funcionan «Siguiente», «Ver» y «Volver».
    await ctx.state.clear()
    await ctx.state.set_state(SearchForm.browsing)
    await ctx.state.update_data(filters=filters, step="results")
    await press_button(ctx, SearchCb(action="page", page=1).pack())
    return _result(
        True,
        mostrado="lista de resultados con botones",
        filtros_aplicados=applied,
        total=total,
        primeros=[{"id": i.offer.id, "nombre": i.name} for i in items],
    )


async def _offer_detail(ctx: ToolContext, args: dict[str, Any]) -> str:
    offer_id = args.get("oferta_id")
    if not isinstance(offer_id, int):
        name = str(args.get("nombre") or "").strip()
        if not name:
            return _result(False, error="Indica oferta_id o nombre.")
        items, _ = await OfferQueryService(ctx.session).search_visible(
            keyword=name, page_size=5, language=ctx.actor.language or "es"
        )
        if not items:
            return _result(False, error=f"No hay ofertas visibles que coincidan con '{name}'.")
        if len(items) > 1:
            return _result(
                False,
                error="Hay varias ofertas con ese nombre; pregunta cuál.",
                opciones=[{"id": i.offer.id, "nombre": i.name} for i in items],
            )
        offer_id = items[0].offer.id
    ok = await press_button(ctx, SearchCb(action="detail", value=offer_id).pack())
    return _shown(ok, "detalle de la oferta con fotos, mapa y botón de solicitar información")


async def _request_info(ctx: ToolContext, args: dict[str, Any]) -> str:
    offer_id = args.get("oferta_id")
    if not isinstance(offer_id, int):
        return _result(False, error="Necesito el id de la oferta (búscala primero).")
    reserve = args.get("tipo") == "reserva"
    action = "reserve" if reserve else "new"
    ok = await press_button(ctx, RequestCb(action=action, id=offer_id).pack())
    what = (
        "formulario de interés en reservar: fecha, personas y mensaje; confirma con botones"
        if reserve
        else "formulario de solicitud: el usuario escribe su mensaje y confirma con los botones"
    )
    return _shown(ok, what)


async def _admin_offers(ctx: ToolContext, args: dict[str, Any]) -> str:
    status = args.get("estado") if args.get("estado") in ADMIN_OFFER_FILTERS else "pending"
    ok = await press_button(ctx, OfferAdminCb(action="list", status=str(status)).pack())
    return _shown(ok, f"listado de ofertas ({status}) con botones para revisarlas")


_TYPE_ENUM = [str(t) for t in OfferType]

TOOLS: tuple[ToolSpec, ...] = (
    # ----- comunes
    _command_tool(
        "mostrar_menu",
        "Muestra el menú principal con botones (cuando pidan el menú, inicio u opciones).",
        "/start",
        "menú principal",
        _anyone,
    ),
    _command_tool(
        "mostrar_ayuda",
        "Muestra la ayuda con los comandos disponibles.",
        "/ayuda",
        "ayuda",
        _anyone,
    ),
    _command_tool(
        "cambiar_idioma",
        "Muestra el selector de idioma (español / inglés).",
        "/idioma",
        "selector de idioma",
        _anyone,
    ),
    _command_tool(
        "abrir_panel",
        "Envía el botón para abrir el panel visual (reportes, gráficas, actividad). Úsalo "
        "cuando pidan reportes visuales, gráficas, estadísticas, su panel o su actividad.",
        "/panel",
        "botón para abrir el panel",
        _anyone,
    ),
    _command_tool(
        "cancelar_operacion",
        "Cancela el formulario o búsqueda en curso.",
        "/cancelar",
        "cancelación",
        _anyone,
    ),
    # ----- visitante
    ToolSpec(
        name="listar_municipios",
        description="Devuelve los municipios activos (para saber cuáles existen).",
        handler=_list_municipalities,
        available=lambda a: _visitor(a) or _admin(a),
    ),
    ToolSpec(
        name="listar_categorias",
        description="Devuelve las categorías activas, opcionalmente de un tipo de oferta.",
        handler=_list_categories,
        available=lambda a: _visitor(a) or _admin(a),
        parameters={
            "type": "object",
            "properties": {"tipo": {"type": "string", "enum": _TYPE_ENUM}},
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="buscar_ofertas",
        description=(
            "Busca ofertas turísticas visibles y se las MUESTRA al usuario como lista con "
            "botones. Usa los filtros que el usuario mencione; todos son opcionales. "
            "Tipos: alojamiento (hoteles, fincas, hospedaje), restaurante (comida, cafés), "
            "atractivo (lugares, miradores, parques), ruta (recorridos, senderismo, tours), "
            "evento (festivales, ferias)."
        ),
        handler=_search_offers,
        available=_visitor,
        parameters={
            "type": "object",
            "properties": {
                "municipio": {"type": "string", "description": "Nombre del municipio."},
                "tipo": {"type": "string", "enum": _TYPE_ENUM},
                "categoria": {"type": "string", "description": "Nombre de la categoría."},
                "palabra_clave": {"type": "string", "description": "Texto a buscar."},
            },
            "additionalProperties": False,
        },
    ),
    _command_tool(
        "busqueda_guiada",
        "Inicia la búsqueda paso a paso con botones (municipio, tipo, categoría, palabra).",
        "/buscar",
        "búsqueda guiada",
        _visitor,
    ),
    _button_tool(
        "ver_municipios",
        "Muestra la guía de municipios: descripción, zonas y ofertas de cada uno.",
        "menu:municipalities",
        "lista de municipios",
        _visitor,
    ),
    _command_tool(
        "ver_eventos",
        "Muestra los eventos vigentes ordenados por fecha.",
        "/eventos",
        "lista de eventos",
        _visitor,
    ),
    ToolSpec(
        name="ver_detalle_oferta",
        description=(
            "Muestra el detalle completo de una oferta visible (fotos, mapa, contacto). "
            "Usa el id devuelto por buscar_ofertas o, si no lo tienes, el nombre."
        ),
        handler=_offer_detail,
        available=_visitor,
        parameters={
            "type": "object",
            "properties": {
                "oferta_id": {"type": "integer"},
                "nombre": {"type": "string"},
            },
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="solicitar_informacion",
        description=(
            "Abre el formulario para contactar al prestador de una oferta: tipo 'informacion' "
            "para preguntar, o 'reserva' si quiere reservar (pide fecha y personas). El usuario "
            "escribe el mensaje y lo confirma con botones; tú no lo envías."
        ),
        handler=_request_info,
        available=_visitor,
        parameters={
            "type": "object",
            "properties": {
                "oferta_id": {"type": "integer"},
                "tipo": {"type": "string", "enum": ["informacion", "reserva"]},
            },
            "required": ["oferta_id"],
            "additionalProperties": False,
        },
    ),
    # ----- prestador
    _command_tool(
        "registrarse_como_prestador",
        "Inicia el registro como prestador de servicios turísticos.",
        "/registrar",
        "formulario de registro",
        _provider_unregistered,
    ),
    _command_tool(
        "crear_oferta",
        "Inicia el formulario guiado para crear una nueva oferta.",
        "/crear_oferta",
        "formulario de nueva oferta",
        _provider_approved,
    ),
    _button_tool(
        "ver_mis_ofertas",
        "Muestra las ofertas del prestador, con botones para ver, editar o desactivar.",
        "menu:edit_offer",
        "mis ofertas",
        _provider_approved,
    ),
    _command_tool(
        "ver_solicitudes",
        "Muestra las solicitudes de información recibidas para responderlas o cerrarlas.",
        "/solicitudes",
        "solicitudes recibidas",
        _provider_approved,
    ),
    # ----- administrador
    ToolSpec(
        name="ver_ofertas_admin",
        description="Lista ofertas para revisar. Estado: pending, approved, rejected, "
        "suspended o all (por defecto pending).",
        handler=_admin_offers,
        available=_admin,
        parameters={
            "type": "object",
            "properties": {"estado": {"type": "string", "enum": list(ADMIN_OFFER_FILTERS)}},
            "additionalProperties": False,
        },
    ),
    _command_tool(
        "ver_reportes", "Muestra el reporte de totales.", "/reportes", "reportes", _admin
    ),
    _command_tool(
        "ver_auditoria",
        "Muestra los últimos 20 cambios registrados.",
        "/audit",
        "auditoría",
        _admin,
    ),
    _button_tool(
        "gestionar_municipios",
        "Abre la gestión de municipios (crear, editar, activar, desactivar).",
        AdminNavCb(section="mun").pack(),
        "gestión de municipios",
        _admin,
    ),
    _button_tool(
        "gestionar_categorias",
        "Abre la gestión de categorías.",
        AdminNavCb(section="cat").pack(),
        "gestión de categorías",
        _admin,
    ),
    _button_tool(
        "gestionar_prestadores",
        "Abre la gestión de prestadores (aprobar, rechazar, suspender, reactivar).",
        AdminNavCb(section="prov").pack(),
        "gestión de prestadores",
        _admin,
    ),
    _button_tool(
        "gestionar_usuarios_y_roles",
        "Abre la asignación y revocación de roles.",
        AdminNavCb(section="usr", action="start").pack(),
        "usuarios y roles",
        _admin,
    ),
)


def tools_for(actor: Actor) -> list[ToolSpec]:
    """Herramientas disponibles para el canal, rol y estado del actor."""
    return [tool for tool in TOOLS if tool.available(actor)]
