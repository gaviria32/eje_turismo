# Plan de pruebas — Eje Turismo (SPEC v1.0 + ADR-005)

> Las pruebas automatizadas **no se han ejecutado** en el entorno de desarrollo (sin
> PostgreSQL/aiogram). Este plan es para ejecutarlas en tu maquina. Solo se verifico
> `ruff` y las pruebas puras (i18n, formulario).

## 0. Preparacion
```bash
pip install -e ".[dev]"          # o uv sync
docker compose up -d db
alembic upgrade head
alembic downgrade base && alembic upgrade head    # reversibilidad de migraciones
ruff check app tests && ruff format --check app tests
mypy app tests
pytest -q                        # suite completa
pytest -q tests/test_phases_5_to_9.py -k "ac004"  # una prueba concreta
```
Criterio: ruff/mypy sin errores y pytest 100% verde. Cualquier fallo = defecto a corregir
(pegalo y se corrige).

## 1. Trazabilidad automatizada (criterios de aceptacion)
| AC | Cubierto por (tests/) |
|---|---|
| AC-001 municipio nuevo activo | test_phase4_admin::test_municipalities_and_categories_admin_flows |
| AC-002 prestador pendiente (MSG-01) | test_phase3_bot::test_offer_commands_enforce_msg_01_to_04; test_domain_rules::test_permission_messages_msg_01_to_04 |
| AC-003 10 fotos 2 MB, pendiente + aviso admin | test_phases_5_to_9::test_create_offer_end_to_end_notifies_admins_and_stays_pending; ::test_photo_limits_c1_c6_ac011_and_document_rejected |
| AC-004 edicion -> version pendiente | test_phases_5_to_9::test_edit_of_approved_offer_keeps_published_version_until_approved_ac004; ::test_rejecting_a_pending_edit_keeps_old_version_visible |
| AC-005 idioma ingles persistido | test_phase3_bot::test_new_user_gets_language_selector_and_persists_choice; ::test_guided_search_pagination_detail_and_language_fallback |
| AC-006 evento vencido se oculta | test_phases_5_to_9::test_events_ordered_by_start_and_expire_after_end_date_c2_ac006 |
| AC-007/008 @usuario autorizado / no | test_phases_5_to_9::test_request_flow_privacy_reply_and_close; ::test_request_without_telegram_username_skips_share_question |
| AC-009 aprobacion visible | test_phases_5_to_9::test_admin_approves_and_offer_becomes_visible_with_provider_notice |
| AC-010 respuesta -> respondida | test_phases_5_to_9::test_request_flow_privacy_reply_and_close |
| AC-011 foto 2,5 MB rechazada | test_phases_5_to_9::test_photo_limits_c1_c6_ac011_and_document_rejected; test_domain_rules::test_duplicates_photos_and_events |
| AC-012 municipio inactivo oculta ofertas | test_phases_5_to_9::test_deactivated_municipality_or_category_hides_offers_and_restores |
| AC-013 duplicado de otro prestador | test_phases_5_to_9::test_own_duplicate_blocked_early_and_cross_provider_duplicate_alerts_admin |
| AC-014 comando fuera de rol | test_phases_5_to_9::test_wrong_bot_commands_are_guarded_and_isolated_ac014; test_phase3_bot::test_admin_commands_and_forged_callbacks_blocked_for_non_admin; test_phase4_admin::test_non_admin_forged_callbacks_rejected_with_msg_04_and_i18n_fallback |
| AC-015 auditoria de cambios | test_audit_and_seeds (3 tests); test_phases_5_to_9::test_audit_log_is_append_only_for_new_flows; ::test_report_numbers_match_database_and_audit_lists_events |
| AC-016 duplicado propio | test_phases_5_to_9::test_own_duplicate_blocked_early_and_cross_provider_duplicate_alerts_admin; test_domain_rules::test_duplicates_photos_and_events |

## 2. Flujos alternativos y casos limite
| Caso | Cobertura automatica | Verificacion manual (seccion 4) |
|---|---|---|
| A1 pendiente crea oferta | test_offer_commands_enforce_msg_01_to_04 | M-02 |
| A2 foto grande/>10/archivo | test_photo_limits_c1_c6... | M-05 |
| A3 duplicados | test_own_duplicate_blocked_early... | M-06 |
| A4 sin @usuario | test_request_flow_privacy... | M-12 |
| A5 oferta no aprobada | test_request_to_hidden_offer_is_rejected_br007 | M-13 |
| A6 fechas invalidas | test_invalid_event_dates_and_location_keep_form_in_same_step_a6 | M-07 |
| A7 error de backend | test_unexpected_error_rolls_back_logs_without_pii_and_ignores_non_private | (inducir: parar BD y pulsar un boton) |
| A8 admin sin rol (MSG-04) | test_admin_commands_and_forged_callbacks_blocked_for_non_admin | M-01 |
| C1 10 fotos de 2 MB | test_photo_limits_c1_c6... | M-05 |
| C2 evento termina hoy | test_events_ordered_by_start_and_expire_after_end_date_c2_ac006 | SQL S-4 |
| C3 edicion invalida | test_invalid_event_dates... ; test_offer_form.py | M-10 |
| C4 cambio de idioma | test_new_user_gets_language_selector_and_persists_choice | M-03 |
| C5 municipio inactivo | test_deactivated_municipality_or_category_hides_offers_and_restores | M-15 |
| C6 foto 2,01 MB | test_photo_limits_c1_c6... | M-05 |
| C7 duplicado otro prestador | test_own_duplicate_blocked_early... | M-06 |
Reglas adicionales cubiertas: BR-005 (version publicada), BR-007 (solo aprobadas),
BR-008 (propiedad), MSG-01..04, concurrencia (`test_concurrent_*`), i18n completo
(`test_i18n_catalog.py`, 195 casos es/en), config y webhook (`test_config.py`,
`test_webhook.py`, `test_health.py`), logging sin PII (`test_logging.py`).

## 3. No funcionales
| RNF | Verificacion |
|---|---|
| Seguridad webhook | test_webhook.py (403/404, secreto por canal) |
| Secretos fuera de logs | test_logging.py; `grep -ri "BOT_TOKEN" logs` vacio |
| Auditoria inmutable | S-5 (UPDATE/DELETE sobre audit_log falla) |
| Zona horaria Bogota | S-4 y `/audit` muestra hora local |
| Salud | `curl localhost:8000/health` -> ok con BD |

## 4. Pruebas manuales (1 cuenta, 3 bots)
Prerrequisito: README secciones 1-3; `make webhooks-info` con 3 URLs sin error.
Anota Resultado: OK / FALLA.

| ID | Pasos | Esperado |
|---|---|---|
| M-01 | Bot Admin `/start` con tu cuenta; luego, si tienes otra cuenta, envia `/start` desde ella | Tu cuenta: menu admin. Otra: "Acceso no autorizado" |
| M-02 | Bot Prestador `/start`, `/registrar` (empresa, tipo, telefono, email). Sin aprobar, `/crear_oferta` | Registro enviado; admin recibe aviso; `/crear_oferta` -> MSG-01 |
| M-03 | Bot Visitante `/start` elegir Espanol; cambiar a English desde el menu; `/buscar` | Mensajes en ingles; reinicia y persiste |
| M-04 | Bot Admin: Prestadores -> aprobar el registro | Prestador recibe aviso; `/crear_oferta` ya funciona |
| M-05 | `/crear_oferta` hasta fotos: enviar foto normal, un archivo (documento), una >2 MiB, y hasta 10 fotos | Documento y grande rechazadas (2 MB); 10 validas aceptadas; la 11 rechazada |
| M-06 | Crear misma oferta (nombre+tipo+municipio) dos veces con el mismo prestador; luego con otro prestador (otro numero/cuenta) | Propia: no se guarda, aviso. Otra: pendiente con alerta de duplicado al admin |
| M-07 | Oferta tipo evento con fecha fin < inicio y fecha mal escrita | Rechaza y vuelve a pedir el dato |
| M-08 | Admin `/ofertas` -> abrir pendiente -> Aprobar | Prestador notificado; aparece en `/buscar` del visitante |
| M-09 | Admin rechaza otra con motivo (obligatorio) + confirmar | Prestador ve el motivo; puede editar y reenviar |
| M-10 | Prestador edita oferta aprobada (probar dato invalido primero) | Dato invalido pedido de nuevo; version pendiente, la publicada sigue visible; admin aprueba -> cambia |
| M-11 | Visitante `/buscar` (municipio->tipo->categoria->palabra), paginar, abrir detalle | Max 5 por pagina, album de fotos, enlace de mapa |
| M-12 | Visitante solicita info: con y sin autorizar @usuario | Prestador ve @usuario solo si autorizo |
| M-13 | Suspender la oferta (admin) e intentar solicitar desde un detalle antiguo | "Solo ofertas aprobadas pueden recibir solicitudes" |
| M-14 | Prestador `/solicitudes` -> responder -> cerrar | Visitante recibe respuesta; estados respondida/cerrada |
| M-15 | Admin desactiva municipio con ofertas; buscar; reactivar | Ofertas desaparecen y reaparecen |
| M-16 | Admin `/reportes` y `/audit` | Totales coinciden con SQL S-1; ultimos 20 eventos con hora Bogota |
| M-17 | En bots Prestador/Visitante enviar `/reportes`, `/audit`, `/ofertas` | Rechazo / redireccion al bot correcto |
| M-18 | `/cancelar` a mitad de un formulario | Se cancela y vuelve al menu |

## 5. SQL de verificacion
```sql
-- S-1 conteos para comparar con /reportes
SELECT status, count(*) FROM offers GROUP BY status;
SELECT status, count(*) FROM provider_profiles GROUP BY status;
-- S-2 una sola version pendiente por oferta (debe dar 0 filas)
SELECT offer_id FROM offer_versions WHERE review_status='pendiente' GROUP BY offer_id HAVING count(*)>1;
-- S-3 identidad por canal
SELECT * FROM users ORDER BY id;
-- S-4 eventos: un evento con fecha fin = ayer debe estar inactivo tras las 00:00 Bogota
SELECT id, event_validity FROM offers WHERE event_validity IS NOT NULL;
-- S-5 auditoria inmutable (ambos deben FALLAR)
UPDATE audit_log SET reason='x' WHERE id=(SELECT min(id) FROM audit_log);
DELETE FROM audit_log WHERE id=(SELECT min(id) FROM audit_log);
```
(Ajusta nombres de tabla/columna a tu esquema si difieren; mira `\d` en psql.)

## 6. Criterio de aceptacion final
Todos los AC-001..016 verdes (seccion 1) + M-01..M-18 en OK + ruff/mypy limpios +
`make webhooks-info` sin errores. Los fallos se reportan con el traceback o captura.
