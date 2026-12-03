# Fases del Proyecto

Seguimiento bajo Spec-Driven Development (`SPEC v1.0`, ver `docs/SPEC_v1.1_CHANGES.md`).

| Fase | Nombre | Estado | Alcance |
|---:|---|---|---|
| 1 | Cimientos | Completada | Estructura, config, logging JSON, BD async, Alembic, `/health`, Docker. |
| 2 | Dominio y auditoria | Completada | Tablas, maquinas de estado, reglas BR, semillas, `audit_log` append-only. |
| 3 | Identidad, roles e idioma | Completada | Identidad por `(canal, telegram_id)`, FSM en PostgreSQL, i18n es/en, permisos MSG-01..04. |
| 4 | Administracion base | Completada (codigo) | Municipios, categorias, prestadores, roles, notificaciones. |
| 4.5 | Multi-bot (ADR-005) | Completada (codigo) | 3 bots (admin/provider/visitor), webhook por canal, CLI `app.bot.webhooks`. |
| 5 | Prestador: registro y ofertas | Completada (codigo) | `/registrar`, `/crear_oferta`, fotos, duplicados. |
| 6 | Revision y versiones | Completada (codigo) | `/ofertas` admin, aprobar/rechazar/suspender, edicion con version pendiente. |
| 7 | Visitante: descubrimiento | Completada (codigo) | `/buscar`, `/eventos`, detalle con album y mapa. |
| 8 | Solicitudes | Completada (codigo) | Crear, compartir @usuario, notificar, responder, cerrar. |
| 9 | Procesos y reportes | Completada (codigo) | Scheduler 00:00 Bogota, `/reportes`, `/audit`. |
| 10 | Endurecimiento y entrega | Pendiente de ejecucion | Ejecutar `docs/PLAN_DE_PRUEBAS.md` en tu maquina y corregir lo que falle. |

"Completada (codigo)" = implementada y revisada estaticamente (ruff); las pruebas
de integracion aun no se han ejecutado contra PostgreSQL real.
