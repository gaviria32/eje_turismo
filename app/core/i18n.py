"""Catálogo de internacionalización (es / en) con respaldo automático a español.

Trazabilidad: RF-010, BR-013, RNF-010, RNF-011, HU-16, AC-005, C4.
"""

from typing import Literal, Protocol

from app.core.i18n_extra import EXTRA

Language = Literal["es", "en"]
DEFAULT_LANGUAGE: Language = "es"
SUPPORTED_LANGUAGES: tuple[Language, ...] = ("es", "en")


class Translator(Protocol):
    """Contrato público para resolución de textos por clave e idioma."""

    def translate(self, key: str, language: Language = DEFAULT_LANGUAGE) -> str:
        """Devuelve el texto localizado para `key` en el idioma solicitado."""
        ...


CATALOG: dict[str, dict[Language, str]] = {
    # Selección de idioma
    "lang.prompt": {
        "es": "Seleccione idioma / Select language",
        "en": "Seleccione idioma / Select language",
    },
    "lang.btn.es": {
        "es": "Español",
        "en": "Español",
    },
    "lang.btn.en": {
        "es": "English",
        "en": "English",
    },
    "lang.set.es": {
        "es": "Idioma configurado: Español",
        "en": "Idioma configurado: Español",
    },
    "lang.set.en": {
        "es": "Language set: English",
        "en": "Language set: English",
    },
    # Mensajes de permiso canónicos (SPEC §9)
    "MSG-01": {
        "es": "No tiene permisos; su cuenta está pendiente de aprobación",
        "en": "Permission denied; your account is pending approval",
    },
    "MSG-02": {
        "es": "No tiene permisos; su registro fue rechazado",
        "en": "Permission denied; your registration was rejected",
    },
    "MSG-03": {
        "es": "No tiene permisos; su cuenta está suspendida",
        "en": "Permission denied; your account is suspended",
    },
    "MSG-04": {
        "es": "Acceso no autorizado",
        "en": "Unauthorized access",
    },
    "MSG-04.bilingual": {
        "es": "Acceso no autorizado / Unauthorized access",
        "en": "Acceso no autorizado / Unauthorized access",
    },
    # Bienvenida y menús por rol (/start)
    "welcome.visitante": {
        "es": (
            "¡Bienvenido al portal turístico de Manizales y el Eje Cafetero!\n"
            "Rol actual: Visitante. Elige una opción:"
        ),
        "en": (
            "Welcome to the Manizales & Coffee Region tourism portal!\n"
            "Current role: Visitor. Choose an option:"
        ),
    },
    "welcome.prestador": {
        "es": (
            "¡Bienvenido al portal de prestadores del Eje Cafetero!\n"
            "Rol actual: Prestador ({provider_status}). Elige una opción:"
        ),
        "en": (
            "Welcome to the Coffee Region provider portal!\n"
            "Current role: Provider ({provider_status}). Choose an option:"
        ),
    },
    "welcome.admin": {
        "es": (
            "¡Bienvenido al panel de administración del Eje Cafetero!\n"
            "Rol actual: Administrador. Elige una opción:"
        ),
        "en": (
            "Welcome to the Coffee Region admin panel!\n"
            "Current role: Administrator. Choose an option:"
        ),
    },
    # Botones de menú
    "menu.btn.search": {
        "es": "Buscar ofertas",
        "en": "Search offers",
    },
    "menu.btn.register": {
        "es": "Registrarme como prestador",
        "en": "Register as provider",
    },
    "menu.btn.create_offer": {
        "es": "Crear oferta",
        "en": "Create offer",
    },
    "menu.btn.edit_offer": {
        "es": "Editar oferta",
        "en": "Edit offer",
    },
    "menu.btn.reports": {
        "es": "Reportes",
        "en": "Reports",
    },
    "menu.btn.audit": {
        "es": "Auditoría",
        "en": "Audit log",
    },
    "menu.btn.language": {
        "es": "Cambiar idioma",
        "en": "Change language",
    },
    "menu.btn.help": {
        "es": "Ayuda",
        "en": "Help",
    },
    "menu.btn.cancel": {
        "es": "Cancelar",
        "en": "Cancel",
    },
    # Descripciones de comandos (set_my_commands y /ayuda)
    "cmd.desc.start": {
        "es": "Menú principal",
        "en": "Main menu",
    },
    "cmd.desc.buscar": {
        "es": "Buscar ofertas turísticas",
        "en": "Search tourist offers",
    },
    "cmd.desc.registrar": {
        "es": "Inscribirme como prestador",
        "en": "Register as provider",
    },
    "cmd.desc.crear_oferta": {
        "es": "Crear una nueva oferta",
        "en": "Create a new offer",
    },
    "cmd.desc.editar_oferta": {
        "es": "Editar una oferta existente",
        "en": "Edit an existing offer",
    },
    "cmd.desc.reportes": {
        "es": "Consultar reportes de actividad",
        "en": "View activity reports",
    },
    "cmd.desc.audit": {
        "es": "Consultar registro de auditoría",
        "en": "View audit log",
    },
    "cmd.desc.idioma": {
        "es": "Cambiar idioma",
        "en": "Change language",
    },
    "cmd.desc.ayuda": {
        "es": "Ver ayuda según tu rol",
        "en": "View role-based help",
    },
    "cmd.desc.cancelar": {
        "es": "Cancelar operación actual",
        "en": "Cancel current operation",
    },
    # /ayuda
    "help.header": {
        "es": "Comandos disponibles para tu rol:",
        "en": "Commands available for your role:",
    },
    "help.provider_status_pendiente": {
        "es": "Estado de tu cuenta de prestador: Pendiente de aprobación.",
        "en": "Your provider account status: Pending approval.",
    },
    "help.provider_status_rechazado": {
        "es": "Estado de tu cuenta de prestador: Rechazada.",
        "en": "Your provider account status: Rejected.",
    },
    "help.provider_status_suspendido": {
        "es": "Estado de tu cuenta de prestador: Suspendida.",
        "en": "Your provider account status: Suspended.",
    },
    # Estados y avisos de fase 3
    "common.coming_soon": {
        "es": "Disponible próximamente.",
        "en": "Coming soon.",
    },
    "register.already_has_role": {
        "es": "Ya tiene un rol asignado.",
        "en": "You already have an assigned role.",
    },
    "cancel.done": {
        "es": "Operación cancelada",
        "en": "Operation cancelled",
    },
    "cancel.nothing": {
        "es": "No hay ninguna operación activa para cancelar.",
        "en": "There is no active operation to cancel.",
    },
    "form.invalid_input": {
        "es": "Entrada inválida: {reason}. Inténtalo nuevamente o pulsa Cancelar.",
        "en": "Invalid input: {reason}. Please try again or press Cancel.",
    },
    "error.internal": {
        "es": "Error interno, intente más tarde",
        "en": "Internal error, please try again later",
    },
    "error.domain_generic": {
        "es": "No se pudo completar la operación: {detail}",
        "en": "Could not complete the operation: {detail}",
    },
    # Roles y tipos de oferta
    "role.name.visitante": {"es": "Visitante", "en": "Visitor"},
    "role.name.prestador": {"es": "Prestador", "en": "Provider"},
    "role.name.admin": {"es": "Administrador", "en": "Administrator"},
    "offer_type.atractivo": {"es": "Atractivo", "en": "Attraction"},
    "offer_type.alojamiento": {"es": "Alojamiento", "en": "Accommodation"},
    "offer_type.restaurante": {"es": "Restaurante", "en": "Restaurant"},
    "offer_type.ruta": {"es": "Ruta", "en": "Route"},
    "offer_type.evento": {"es": "Evento", "en": "Event"},
    "status.activo": {"es": "Activo", "en": "Active"},
    "status.inactivo": {"es": "Inactivo", "en": "Inactive"},
    "status.pendiente": {"es": "Pendiente", "en": "Pending"},
    "status.aprobado": {"es": "Aprobado", "en": "Approved"},
    "status.rechazado": {"es": "Rechazado", "en": "Rejected"},
    "status.suspendido": {"es": "Suspendido", "en": "Suspended"},
    # Menú admin (Decisión 2)
    "admin.menu.title": {
        "es": "Panel de administración. Selecciona una sección:",
        "en": "Administration panel. Select a section:",
    },
    "admin.btn.municipalities": {"es": "Municipios", "en": "Municipalities"},
    "admin.btn.categories": {"es": "Categorías", "en": "Categories"},
    "admin.btn.providers": {"es": "Prestadores", "en": "Providers"},
    "admin.btn.users_roles": {"es": "Usuarios y roles", "en": "Users & roles"},
    "admin.btn.back_admin": {"es": "Volver al panel", "en": "Back to panel"},
    "admin.btn.back_list": {"es": "Volver al listado", "en": "Back to list"},
    "admin.btn.prev": {"es": "Anterior", "en": "Previous"},
    "admin.btn.next": {"es": "Siguiente", "en": "Next"},
    "admin.btn.create": {"es": "Crear", "en": "Create"},
    "admin.btn.edit": {"es": "Editar", "en": "Edit"},
    "admin.btn.activate": {"es": "Activar", "en": "Activate"},
    "admin.btn.deactivate": {"es": "Desactivar", "en": "Deactivate"},
    "admin.btn.delete": {"es": "Eliminar", "en": "Delete"},
    "admin.btn.confirm": {"es": "Confirmar", "en": "Confirm"},
    "admin.btn.skip": {"es": "Omitir", "en": "Skip"},
    "admin.btn.view": {"es": "Ver", "en": "View"},
    "admin.btn.approve": {"es": "Aprobar", "en": "Approve"},
    "admin.btn.reject": {"es": "Rechazar", "en": "Reject"},
    "admin.btn.suspend": {"es": "Suspender", "en": "Suspend"},
    "admin.btn.reactivate": {"es": "Reactivar", "en": "Reactivate"},
    "admin.btn.all": {"es": "Todos", "en": "All"},
    # Municipios
    "admin.mun.list_title": {
        "es": "Gestión de municipios (página {page}/{total_pages}):",
        "en": "Municipalities management (page {page}/{total_pages}):",
    },
    "admin.mun.empty": {
        "es": "No hay municipios registrados.",
        "en": "No municipalities registered.",
    },
    "admin.mun.detail": {
        "es": "Municipio: {name}\nEstado: {status}\nDescripción: {description}",
        "en": "Municipality: {name}\nStatus: {status}\nDescription: {description}",
    },
    "admin.mun.ask_name": {
        "es": "Escribe el nombre del municipio:",
        "en": "Enter the municipality name:",
    },
    "admin.mun.ask_desc": {
        "es": "Escribe la descripción del municipio (o pulsa Omitir):",
        "en": "Enter the municipality description (or press Skip):",
    },
    "admin.mun.created": {
        "es": "Municipio '{name}' creado y activo.",
        "en": "Municipality '{name}' created and active.",
    },
    "admin.mun.updated": {
        "es": "Municipio '{name}' actualizado.",
        "en": "Municipality '{name}' updated.",
    },
    "admin.mun.confirm_deactivate": {
        "es": (
            "¿Confirmas desactivar el municipio '{name}'? "
            "Quedarán ocultas {offers_count} ofertas asociadas."
        ),
        "en": (
            "Confirm deactivating municipality '{name}'? "
            "{offers_count} associated offers will be hidden."
        ),
    },
    "admin.mun.confirm_delete": {
        "es": "¿Confirmas eliminar el municipio '{name}'?",
        "en": "Confirm deleting municipality '{name}'?",
    },
    "admin.mun.status_changed": {
        "es": "Municipio '{name}' pasó a {status}.",
        "en": "Municipality '{name}' is now {status}.",
    },
    "admin.mun.deleted": {
        "es": "Municipio '{name}' eliminado.",
        "en": "Municipality '{name}' deleted.",
    },
    # Categorías
    "admin.cat.list_title": {
        "es": "Gestión de categorías (página {page}/{total_pages}):",
        "en": "Categories management (page {page}/{total_pages}):",
    },
    "admin.cat.empty": {"es": "No hay categorías registradas.", "en": "No categories registered."},
    "admin.cat.detail": {
        "es": "Categoría: {name}\nTipo: {offer_type}\nEstado: {status}\nDescripción: {description}",
        "en": "Category: {name}\nType: {offer_type}\nStatus: {status}\nDescription: {description}",
    },
    "admin.cat.ask_type": {
        "es": "Selecciona el tipo de oferta para la categoría:",
        "en": "Select the offer type for the category:",
    },
    "admin.cat.ask_name": {
        "es": "Escribe el nombre de la categoría:",
        "en": "Enter the category name:",
    },
    "admin.cat.ask_desc": {
        "es": "Escribe la descripción de la categoría (o pulsa Omitir):",
        "en": "Enter the category description (or press Skip):",
    },
    "admin.cat.created": {
        "es": "Categoría '{name}' ({offer_type}) creada y activa.",
        "en": "Category '{name}' ({offer_type}) created and active.",
    },
    "admin.cat.updated": {
        "es": "Categoría '{name}' actualizada.",
        "en": "Category '{name}' updated.",
    },
    "admin.cat.confirm_deactivate": {
        "es": (
            "¿Confirmas desactivar la categoría '{name}'? "
            "Quedarán ocultas {offers_count} ofertas asociadas."
        ),
        "en": (
            "Confirm deactivating category '{name}'? "
            "{offers_count} associated offers will be hidden."
        ),
    },
    "admin.cat.confirm_delete": {
        "es": "¿Confirmas eliminar la categoría '{name}'?",
        "en": "Confirm deleting category '{name}'?",
    },
    "admin.cat.status_changed": {
        "es": "Categoría '{name}' pasó a {status}.",
        "en": "Category '{name}' is now {status}.",
    },
    "admin.cat.deleted": {
        "es": "Categoría '{name}' eliminada.",
        "en": "Category '{name}' deleted.",
    },
    # Prestadores
    "admin.prov.list_title": {
        "es": "Gestión de prestadores (página {page}/{total_pages}):",
        "en": "Providers management (page {page}/{total_pages}):",
    },
    "admin.prov.empty": {
        "es": "No hay prestadores en este filtro.",
        "en": "No providers in this filter.",
    },
    "admin.prov.detail": {
        "es": (
            "Prestador: {company_name}\n"
            "Tipo: {offer_type}\n"
            "Teléfono: {phone}\n"
            "Correo: {email}\n"
            "Estado: {status}\n"
            "Fecha de registro: {created_at}"
        ),
        "en": (
            "Provider: {company_name}\n"
            "Type: {offer_type}\n"
            "Phone: {phone}\n"
            "Email: {email}\n"
            "Status: {status}\n"
            "Registered at: {created_at}"
        ),
    },
    "admin.prov.confirm_approve": {
        "es": "¿Confirmas aprobar al prestador '{company_name}'?",
        "en": "Confirm approving provider '{company_name}'?",
    },
    "admin.prov.confirm_reactivate": {
        "es": "¿Confirmas reactivar al prestador '{company_name}'?",
        "en": "Confirm reactivating provider '{company_name}'?",
    },
    "admin.prov.status_updated": {
        "es": "Prestador '{company_name}' actualizado a {status}.",
        "en": "Provider '{company_name}' updated to {status}.",
    },
    "admin.prov.already_processed": {
        "es": (
            "Este prestador ya fue procesado por otro administrador "
            "(estado actual: {status})."
        ),
        "en": (
            "This provider was already processed by another administrator "
            "(current status: {status})."
        ),
    },
    # Motivo opcional (Decisión 8)
    "admin.reason.prompt": {
        "es": "Escriba el motivo o pulse Omitir (máx. 300 caracteres).",
        "en": "Enter the reason or press Skip (max. 300 characters).",
    },
    "admin.reason.prompt_recommended": {
        "es": (
            "Escriba el motivo o pulse Omitir "
            "(recomendado en rechazos/suspensiones, máx. 300 caracteres)."
        ),
        "en": (
            "Enter the reason or press Skip "
            "(recommended for rejections/suspensions, max. 300 characters)."
        ),
    },
    "admin.reason.too_long": {
        "es": "El motivo no puede superar los 300 caracteres",
        "en": "Reason cannot exceed 300 characters",
    },
    # Usuarios y roles (HU-27)
    "admin.roles.ask_telegram_id": {
        "es": "Ingresa el telegram_id numérico del usuario:",
        "en": "Enter the user's numeric telegram_id:",
    },
    "admin.roles.invalid_telegram_id": {
        "es": "El telegram_id debe ser un número entero positivo",
        "en": "telegram_id must be a positive integer",
    },
    "admin.roles.user_not_found": {
        "es": "El usuario debe iniciar el bot primero.",
        "en": "The user must start the bot first.",
    },
    "admin.roles.user_summary": {
        "es": (
            "Usuario: {public_name}\ntelegram_id: {telegram_id}\n"
            "Rol actual: {role}\nSelecciona la acción:"
        ),
        "en": (
            "User: {public_name}\ntelegram_id: {telegram_id}\n"
            "Current role: {role}\nSelect action:"
        ),
    },
    "admin.roles.user_not_started_admin": {
        "es": "El usuario debe iniciar el bot de administración primero.",
        "en": "The user must start the administration bot first.",
    },
    "admin.roles.user_not_started_provider": {
        "es": "El usuario debe iniciar el bot de prestadores primero.",
        "en": "The user must start the provider bot first.",
    },
    "admin.roles.channels_summary": {
        "es": (
            "telegram_id: {telegram_id}\n"
            "Canal admin: {admin_status}\n"
            "Canal prestadores: {provider_status}\n"
            "Selecciona la acción:"
        ),
        "en": (
            "telegram_id: {telegram_id}\n"
            "Admin channel: {admin_status}\n"
            "Provider channel: {provider_status}\n"
            "Select action:"
        ),
    },
    "admin.roles.not_started": {"es": "Sin iniciar", "en": "Not started"},
    "admin.roles.btn_assign_provider": {"es": "Asignar prestador", "en": "Assign provider"},
    "admin.roles.btn_assign_admin": {"es": "Asignar admin", "en": "Assign admin"},
    "admin.roles.btn_revoke_provider": {"es": "Revocar prestador", "en": "Revoke provider"},
    "admin.roles.btn_revoke_admin": {"es": "Revocar admin", "en": "Revoke admin"},
    "visitor.register_redirect": {
        "es": "El registro de prestadores se realiza en el bot de prestadores: @{username}",
        "en": "Provider registration is done in the provider bot: @{username}",
    },
    "visitor.register_redirect_no_user": {
        "es": "El registro de prestadores se realiza en el bot de prestadores.",
        "en": "Provider registration is done in the provider bot.",
    },
    "admin.roles.confirm_change": {
        "es": "¿Confirmas cambiar el rol de {public_name} ({telegram_id}) a {role}?",
        "en": "Confirm changing role of {public_name} ({telegram_id}) to {role}?",
    },
    "admin.roles.same_role": {
        "es": "El usuario ya tiene asignado ese rol. No se realizaron cambios.",
        "en": "The user already has that role assigned. No changes were made.",
    },
    "admin.roles.last_admin": {
        "es": "No se puede revocar al último administrador activo.",
        "en": "Cannot revoke the last active administrator.",
    },
    "admin.roles.updated": {
        "es": "Rol actualizado a {role} para {public_name}.",
        "en": "Role updated to {role} for {public_name}.",
    },
    # Notificaciones y avisos transversales
    "admin.action_unavailable": {
        "es": "Esta acción ya no está disponible.",
        "en": "This action is no longer available.",
    },
    "admin.notif_delivery_failed": {
        "es": "Cambio guardado, pero la notificación no pudo entregarse al usuario.",
        "en": "Change saved, but the notification could not be delivered to the user.",
    },
    "notif.admin.new_provider": {
        "es": "Nuevo prestador pendiente: «{company_name}» – Ver",
        "en": "New pending provider: «{company_name}» – View",
    },
    "notif.provider.approved": {
        "es": "Tu cuenta de prestador ha sido aprobada. Ya puedes gestionar tus ofertas.",
        "en": "Your provider account has been approved. You can now manage your offers.",
    },
    "notif.provider.rejected": {
        "es": "Tu registro de prestador fue rechazado.",
        "en": "Your provider registration was rejected.",
    },
    "notif.provider.rejected_reason": {
        "es": "Tu registro de prestador fue rechazado. Motivo: {reason}",
        "en": "Your provider registration was rejected. Reason: {reason}",
    },
    "notif.provider.suspended": {
        "es": "Tu cuenta de prestador ha sido suspendida.",
        "en": "Your provider account has been suspended.",
    },
    "notif.provider.suspended_reason": {
        "es": "Tu cuenta de prestador ha sido suspendida. Motivo: {reason}",
        "en": "Your provider account has been suspended. Reason: {reason}",
    },
    "notif.provider.reactivated": {
        "es": (
            "Tu cuenta de prestador ha sido reactivada. "
            "Tus permisos y ofertas aprobadas han sido restaurados."
        ),
        "en": (
            "Your provider account has been reactivated. "
            "Your permissions and approved offers are restored."
        ),
    },
    "notif.user.role_changed": {
        "es": "Tu rol en la plataforma ha sido actualizado a: {role}.",
        "en": "Your platform role has been updated to: {role}.",
    },
    "common.not_provided": {"es": "No registrado", "en": "Not provided"},
}


for _key, (_es, _en) in EXTRA.items():
    CATALOG[_key] = {"es": _es, "en": _en}


def resolve_language(language: str | None) -> Language:
    """Normaliza el código de idioma o usa español por defecto."""
    if language == "en":
        return "en"
    return DEFAULT_LANGUAGE


def t(key: str, language: str | None = DEFAULT_LANGUAGE, **kwargs: object) -> str:
    """Traduce `key` al idioma indicado con respaldo automático a español."""
    lang = resolve_language(language)
    entry = CATALOG.get(key)
    if entry is None:
        return key
    template = entry.get(lang) or entry.get(DEFAULT_LANGUAGE) or key
    if kwargs:
        return template.format(**kwargs)
    return template


class CatalogTranslator:
    """Implementación de `Translator` respaldada por `CATALOG`."""

    def translate(self, key: str, language: Language = DEFAULT_LANGUAGE) -> str:
        return t(key, language=language)
