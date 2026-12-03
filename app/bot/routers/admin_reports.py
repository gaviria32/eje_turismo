"""Administrador: reportes de actividad y consulta de auditoría (Fase 9).

Trazabilidad: RF-004, RF-015, HU-08, HU-30, RNF-008, AC-009, AC-012.
"""

from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.audit.service import AuditService
from app.bot.render import clip
from app.bot.routers.helpers_ui import callback_message
from app.core.enums import UserRole
from app.core.i18n import t
from app.offers.reports import ActivityReport, ReportService
from app.users.auth import Actor, AuthorizationService

BOGOTA_TZ = ZoneInfo("America/Bogota")
AUDIT_LIMIT = 20


def format_report(report: ActivityReport, lang: str | None) -> str:
    """Texto del reporte de actividad (los números salen directamente de la base de datos)."""
    lines = [
        t("report.title", lang),
        "",
        t(
            "report.body",
            lang,
            total_offers=report.total_offers,
            approved_offers=report.approved_offers,
            pending_offers=report.pending_offers,
            pending_versions=report.pending_versions,
            active_providers=report.active_providers,
            active_events=report.active_events,
            total_requests=report.total_requests,
        ),
        "",
        t("report.by_municipality", lang),
    ]
    lines.extend(f"• {name}: {count}" for name, count in report.offers_by_municipality)
    lines.append("")
    lines.append(t("report.by_request_status", lang))
    lines.extend(
        f"• {t(f'status.{status}', lang)}: {count}"
        for status, count in report.requests_by_status.items()
    )
    return clip("\n".join(lines))


def format_audit_line(entry: AuditLog, lang: str | None) -> str:
    """Una línea de auditoría con fecha en hora de Bogotá."""
    created = entry.created_at
    when = created.astimezone(BOGOTA_TZ).strftime("%Y-%m-%d %H:%M") if created else "-"
    actor = entry.actor_type if entry.actor_id is None else f"{entry.actor_type}#{entry.actor_id}"
    line = t(
        "audit.line",
        lang,
        when=when,
        entity=entry.entity_type,
        entity_id=entry.entity_id,
        from_state=entry.from_state or "∅",
        to_state=entry.to_state,
        actor=actor,
    )
    if entry.reason:
        line = f"{line}\n{t('audit.reason', lang, reason=entry.reason)}"
    return line


def format_audit(entries: list[AuditLog], lang: str | None) -> str:
    """Texto completo de los últimos eventos de auditoría."""
    if not entries:
        return t("audit.empty", lang)
    header = t("audit.title", lang, count=len(entries))
    return clip("\n".join([header, "", *(format_audit_line(e, lang) for e in entries)]))


def create_admin_reports_router() -> Router:
    """Router de reportes y auditoría (solo admin)."""
    router = Router(name="admin_reports")

    async def _send_report(target: Message, actor: Actor, session: AsyncSession) -> None:
        AuthorizationService.require_role(actor, (UserRole.ADMIN,))
        report = await ReportService(session).activity_report(actor.role)
        await target.answer(format_report(report, actor.language))

    async def _send_audit(target: Message, actor: Actor, session: AsyncSession) -> None:
        AuthorizationService.require_role(actor, (UserRole.ADMIN,))
        entries = await AuditService(session).list_recent(AUDIT_LIMIT)
        await target.answer(format_audit(entries, actor.language))

    @router.message(Command("reportes"))
    async def cmd_reports(message: Message, actor: Actor, db_session: AsyncSession) -> None:
        await _send_report(message, actor, db_session)

    @router.message(Command("audit"))
    async def cmd_audit(message: Message, actor: Actor, db_session: AsyncSession) -> None:
        await _send_audit(message, actor, db_session)

    @router.callback_query(F.data == "menu:reports")
    async def cb_reports(
        callback: CallbackQuery, actor: Actor, db_session: AsyncSession
    ) -> None:
        AuthorizationService.require_role(actor, (UserRole.ADMIN,))
        target = callback_message(callback)
        if target is not None:
            await _send_report(target, actor, db_session)
        await callback.answer()

    @router.callback_query(F.data == "menu:audit")
    async def cb_audit(callback: CallbackQuery, actor: Actor, db_session: AsyncSession) -> None:
        AuthorizationService.require_role(actor, (UserRole.ADMIN,))
        target = callback_message(callback)
        if target is not None:
            await _send_audit(target, actor, db_session)
        await callback.answer()

    return router
