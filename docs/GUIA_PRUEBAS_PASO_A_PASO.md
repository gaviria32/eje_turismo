# Guía de pruebas paso a paso (Windows + PowerShell)

Esta guía cubre todo el proceso, desde levantar el proyecto hasta probar a mano cada función de
los tres bots. Complementa `docs/PLAN_DE_PRUEBAS.md`, que relaciona cada criterio de aceptación
con su prueba automática.

> En Windows no hay `make`. Por eso cada comando aparece con su equivalente en PowerShell, que
> usa los ejecutables de `.venv\Scripts\`. Ejecuta todo desde la carpeta del proyecto.

---

## Forma rápida (recomendada)

Con Docker Desktop abierto, ejecuta en una sola terminal:

```powershell
.\pruebas.bat
```

Esperado: `TODO OK: ruff, mypy y pytest pasaron.`. Equivale a las secciones 1 y 2.

```powershell
.\iniciar.bat
```

Esperado: el recuadro verde «Eje Turismo en marcha». Equivale a la sección 3. La app queda en
`http://127.0.0.1:8010`, el túnel se abre solo y los webhooks se registran con su URL. Después
pasa directamente a la **sección 4**.

Las secciones 1 a 3 describen lo mismo paso a paso, por si necesitas diagnosticar algo.

---

## 0. Requisitos

| Necesitas | Cómo comprobarlo |
|---|---|
| Docker Desktop en ejecución | `docker ps` |
| Entorno virtual con dependencias | `.venv\Scripts\python.exe --version` → 3.12 |
| Túnel HTTPS: ngrok **o** cloudflared | `ngrok version` o `cloudflared --version` |
| Los 3 bots creados en @BotFather y sus tokens en `.env` | README, sección 1 |
| Tu `telegram_id` en `FIRST_ADMIN_TELEGRAM_ID` | @userinfobot |
| Un `@usuario` configurado en tu Telegram | Ajustes → Nombre de usuario. Hace falta para la prueba de privacidad. |
| (Opcional) una segunda cuenta de Telegram | Para probar el acceso de alguien que no es admin y el duplicado entre prestadores distintos |

Si falta alguna dependencia:

```powershell
.venv\Scripts\python.exe -m pip install -e . httpx mypy pytest pytest-asyncio ruff
```

---

## 1. Base de datos

### 1.1 Levantar PostgreSQL del proyecto (puerto 5433)

```powershell
docker compose up -d db
```

### 1.2 Detener el contenedor `app` antiguo

El contenedor `app` que tenías corriendo tiene código viejo y usaba el puerto 8000. En esta guía
la aplicación corre localmente con `uvicorn`, así que detenlo:

```powershell
docker compose stop app
```

### 1.3 Migrar la base de desarrollo y cargar datos iniciales

`.env` ya apunta a `localhost:5433/eje_turismo`.

```powershell
.venv\Scripts\alembic.exe upgrade head
```

```powershell
.venv\Scripts\alembic.exe current
```

Debe mostrar `0009_multibot_user_channel (head)`.

```powershell
.venv\Scripts\python.exe -m app.db.seeds
```

Las semillas crean el admin inicial, 3 municipios (Manizales, Villamaría, Chinchiná) y 10
categorías. Se pueden ejecutar varias veces sin duplicar nada.

---

## 2. Pruebas automáticas (calidad)

### 2.1 Lint y tipos

```powershell
.venv\Scripts\ruff.exe check app tests
```

```powershell
.venv\Scripts\mypy.exe app tests
```

Esperado: `All checks passed!` y `Success: no issues found`.

### 2.2 Preparar la base de pruebas

Hazlo en una **terminal aparte**: las variables `DATABASE_URL` y `TEST_DATABASE_URL` tienen
prioridad sobre `.env`, y no deben quedar definidas en la terminal donde corres la app.
Reemplaza `USUARIO` y `CLAVE` por `POSTGRES_USER` y `POSTGRES_PASSWORD` de tu `.env`.

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://USUARIO:CLAVE@localhost:5433/eje_turismo_test"
```

```powershell
$env:DATABASE_URL = $env:TEST_DATABASE_URL; .venv\Scripts\alembic.exe upgrade head; Remove-Item env:DATABASE_URL
```

Si la base `eje_turismo_test` no existe, créala antes:

```powershell
docker exec eje_turismo-db-1 sh -c 'createdb -U "$POSTGRES_USER" eje_turismo_test'
```

### 2.3 Ejecutar la suite completa

```powershell
.venv\Scripts\pytest.exe -q
```

Esperado: **332 passed**. Las pruebas vacían la base `eje_turismo_test` en cada ejecución; nunca
apuntes `TEST_DATABASE_URL` a la base de desarrollo.

Para correr una sola prueba:

```powershell
.venv\Scripts\pytest.exe -q tests/test_phases_5_to_9.py -k album
```

---

## 3. Levantar la aplicación y conectar los bots

### 3.1 Terminal 1: la aplicación

```powershell
.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8010 --reload
```

En otra terminal, comprueba que responde:

```powershell
curl.exe http://localhost:8010/health
```

Esperado: `{"status":"ok","database":"up"}`.

### 3.2 Terminal 2: el túnel HTTPS (elige uno)

```powershell
ngrok http 127.0.0.1:8010
```

```powershell
cloudflared tunnel --url http://127.0.0.1:8010
```

Copia la URL `https://…` que aparece, ponla en `WEBHOOK_BASE_URL` del `.env` (sin barra final)
y reinicia la terminal 1 (Ctrl+C y vuelve a lanzar `uvicorn`). La URL cambia cada vez que
reinicias el túnel; cuando pase, repite este paso y el siguiente.

### 3.3 Registrar los 3 webhooks

```powershell
.venv\Scripts\python.exe -m app.bot.webhooks set
```

```powershell
.venv\Scripts\python.exe -m app.bot.webhooks info
```

Esperado: 3 URLs terminadas en `/webhook/telegram/admin`, `/provider` y `/visitor`, con
`last_error_message` vacío.

### 3.4 Seguridad del webhook

Una petición sin el secreto debe ser rechazada:

```powershell
curl.exe -s -o NUL -w "%{http_code}" -X POST http://localhost:8010/webhook/telegram/admin -H "Content-Type: application/json" -d "{}"
```

Esperado: `403`. Si cambias `admin` por `otro`, esperado: `404`.

---

## 4. Pruebas manuales en Telegram

El recorrido sigue el orden natural de uso. Anota **OK** o **FALLA** en la columna Res. de la
tabla final. Notación: **[A]** bot Admin, **[P]** bot Prestador, **[V]** bot Visitante.

### Bloque 1: Arranque, idioma y ayuda

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 1.1 | [A] | `/start` | Te pide idioma. Eliges Español y aparece el panel: Municipios, Categorías, Prestadores, Usuarios y roles, Ofertas, Reportes, Auditoría. |
| 1.2 | [P] | `/start` y eliges idioma | Menú de visitante con «Registrarme» |
| 1.3 | [V] | `/start` y eliges **English** | Menú en inglés (Search, Events…) |
| 1.4 | [V] | `/idioma` → Español | Vuelve a español. Al reiniciar la app (Ctrl+C y `.\iniciar.bat`) y enviar `/start`, se mantiene. |
| 1.5 | los 3 | `/ayuda` | Ayuda distinta según el bot y el rol |
| 1.6 | [A] | Desde una **segunda cuenta**: `/start` | «Acceso no autorizado» (MSG-04) |

### Bloque 2: Administración de municipios y categorías

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 2.1 | [A] | Municipios → Crear → «Neira» | Se crea activo y aparece en el listado |
| 2.2 | [A] | Crear otra vez «neira» (en minúsculas) | Rechazado como duplicado |
| 2.3 | [A] | Editar «Neira» y luego Desactivar / Activar | El estado cambia en cada paso |
| 2.4 | [A] | Categorías → Crear «Glamping» para Alojamiento | Creada; aparece al filtrar por Alojamiento |
| 2.5 | [A] | Eliminar «Glamping» (sin ofertas) | Se elimina. Una categoría con ofertas no se puede eliminar. |

### Bloque 3: Registro del prestador

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 3.1 | [V] | `/registrar` | Te redirige al bot Prestador (enlace) |
| 3.2 | [P] | `/registrar`: empresa, tipo (Alojamiento), teléfono, **email inválido** y luego uno válido, Confirmar | El email inválido se pide de nuevo. Al final: «Registro enviado». |
| 3.3 | [A] | — | Llega el aviso «nuevo prestador pendiente» |
| 3.4 | [P] | `/crear_oferta` | MSG-01: tu registro está pendiente |
| 3.5 | [A] | Prestadores → el pendiente → **Aprobar** | [P] recibe «aprobado». Su menú pasa a Crear oferta, Mis ofertas y Solicitudes. |

Para probar el **rechazo**, repite con la segunda cuenta: Rechazar exige un motivo y el
prestador lo recibe. Después puedes **Suspender** y **Reactivar** a un prestador aprobado. Si
está suspendido, `/crear_oferta` responde MSG-03.

### Bloque 4: Crear ofertas y fotos

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 4.1 | [P] | `/crear_oferta` → Alojamiento → Manizales → Hotel → nombre «Hotel Aurora» → descripción → contacto → ubicación `5.0703, -75.5138` → horario → omitir el nombre y la descripción en inglés | Cada paso pide el siguiente |
| 4.2 | [P] | Paso fotos: envía una imagen **como archivo** (documento) | Rechazada: se pide como foto |
| 4.3 | [P] | Envía una foto de más de 2 MB (sin comprimir no es posible en Telegram; ver la nota) | Rechazada por tamaño |
| 4.4 | [P] | Selecciona **10 fotos y envíalas juntas** (álbum) | Llegan las 10 confirmaciones y el contador llega a **10/10** |
| 4.5 | [P] | Envía una foto número 11 | Rechazada: máximo 10 |
| 4.6 | [P] | «Terminar fotos» → revisa el resumen → Enviar | «Oferta enviada a revisión» |
| 4.7 | [A] | — | Llega el aviso «Oferta pendiente: «Hotel Aurora»» con los botones Aprobar, Rechazar y Ver |
| 4.8 | [P] | `/crear_oferta` con el **mismo** nombre, tipo y municipio | Bloqueada al escribir el nombre: «Ya tiene una oferta…» |
| 4.9 | [P] | Crea un **Evento** «Festival de Prueba»: fecha mal escrita, luego fin anterior al inicio, luego fechas válidas (fin dentro de varios días) | Los errores se piden de nuevo; con fechas válidas se envía |
| 4.10 | [P] | Crea una **Ruta** (pide duración y punto de encuentro) | Se envía |

> Nota 4.3: Telegram comprime las fotos y casi nunca superan 2 MB. Por eso el límite exacto
> (2 MiB se acepta, 2 MiB + 1 byte se rechaza) se verifica en la prueba automática
> `test_photo_limits_c1_c6_ac011_and_document_rejected`.

Para el **duplicado entre prestadores** (opcional, segunda cuenta registrada y aprobada como
prestador): crea «Hotel Aurora» en Alojamiento y Manizales. Se envía, y el admin recibe la
alerta de posible duplicado.

### Bloque 5: Revisión de ofertas por el admin

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 5.1 | [A] | `/ofertas` → Hotel Aurora → Ver | Detalle con álbum y enlace de mapa |
| 5.2 | [A] | Aprobar | [P] recibe «aprobada» |
| 5.3 | [A] | Ruta → **Rechazar** sin escribir motivo | Exige el motivo |
| 5.4 | [A] | Escribe el motivo y Confirmar | [P] recibe el rechazo con el motivo |
| 5.5 | [P] | Mis ofertas → la ruta rechazada → Editar → corrige → Enviar | Vuelve a pendiente; [A] recibe el aviso |
| 5.6 | [A] | Aprueba la ruta y el evento | Las 3 ofertas quedan aprobadas |
| 5.7 | [A] | Pulsa otra vez Aprobar en un aviso antiguo | «Ya fue procesada», sin hacer cambios |

### Bloque 6: Búsqueda del visitante

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 6.1 | [V] | `/buscar` → Manizales → Alojamiento → Hotel → palabra «aurora» | Aparece Hotel Aurora |
| 6.2 | [V] | `/buscar` omitiendo los filtros | Lista con todas las aprobadas, 5 por página. Con más de 5 aparece «Siguiente». |
| 6.3 | [V] | Abre el detalle | Álbum de 10 fotos, enlace de mapa, contacto y botón de solicitar información |
| 6.4 | [V] | `/eventos` | Solo eventos vigentes, ordenados por fecha de inicio |
| 6.5 | [V] | Cambia a English y abre el detalle | Textos en inglés. Como la oferta no tiene nombre en inglés, el nombre sale en español. |

### Bloque 7: Edición de una oferta aprobada (versión pendiente)

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 7.1 | [P] | Mis ofertas → Hotel Aurora → Editar → en la ubicación escribe `abc` | Se pide de nuevo |
| 7.2 | [P] | Cambia la descripción a «Versión 2» y Enviar | «Edición pendiente de revisión» |
| 7.3 | [V] | Abre el detalle | **Sigue la descripción anterior** |
| 7.4 | [A] | `/ofertas` → aprueba la edición | — |
| 7.5 | [V] | Abre el detalle | Ahora dice «Versión 2» |

### Bloque 8: Solicitudes de información

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 8.1 | [V] | Detalle de Hotel Aurora → Solicitar información → escribe más de 500 caracteres | Rechazado por longitud |
| 8.2 | [V] | Mensaje corto → **Sí** compartir @usuario | «Solicitud enviada» |
| 8.3 | [P] | Llega el aviso → `/solicitudes` | La solicitud aparece **con** tu @usuario |
| 8.4 | [V] | Otra solicitud → **No** compartir | — |
| 8.5 | [P] | `/solicitudes` | La segunda aparece **sin** @usuario |
| 8.6 | [P] | Abre una → Responder → texto → Confirmar | Queda «respondida»; [V] recibe la respuesta |
| 8.7 | [P] | Cerrar la solicitud | Queda «cerrada» |

### Bloque 9: Suspensión, desactivación y visibilidad

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 9.1 | [V] | Abre el detalle de Hotel Aurora y **déjalo abierto** | — |
| 9.2 | [A] | `/ofertas` → Hotel Aurora → Suspender con motivo | [P] recibe el aviso con el motivo |
| 9.3 | [V] | Pulsa «Solicitar información» en el detalle antiguo | Rechazado: la oferta no está disponible |
| 9.4 | [A] | Reactivar | Vuelve a aparecer en `/buscar` |
| 9.5 | [P] | Mis ofertas → Desactivar y luego Activar | Desaparece y reaparece, volviendo exactamente al estado anterior |
| 9.6 | [A] | Municipios → desactiva Manizales | [V] `/buscar`: las ofertas de Manizales desaparecen |
| 9.7 | [A] | Activa Manizales | Reaparecen |

### Bloque 10: Eventos vencidos

Abre `psql` en una terminal aparte (no necesitas escribir credenciales):

```powershell
docker exec -it eje_turismo-db-1 sh -c 'psql -U "$POSTGRES_USER" -d eje_turismo'
```

| # | Dónde | Acción | Esperado |
|---|---|---|---|
| 10.1 | psql | Ver el SQL de abajo (paso A): pon la fecha de fin del evento en **ayer** | `UPDATE 1` |
| 10.2 | [V] | `/eventos` | El evento **ya no aparece**, aunque la tarea de medianoche no se haya ejecutado |
| 10.3 | PowerShell | Ejecuta la tarea manualmente (comando de abajo) | Imprime `1` |
| 10.4 | psql | Paso B | `event_validity = inactiva` |
| 10.5 | [P] | Edita el evento con fechas futuras → Enviar; [A] aprueba | — |
| 10.6 | [V] | `/eventos` | **El evento vuelve a aparecer** y en psql `event_validity = activa` |

```sql
-- A) poner fecha de fin = ayer en la versión publicada del evento


-- B) revisar la vigencia
SELECT id, status, event_validity FROM offers WHERE offer_type = 'evento';
```

Tarea de medianoche ejecutada a mano (paso 10.3):

```powershell
.venv\Scripts\python.exe -c "import asyncio; from app.core.config import get_settings; from app.db.session import create_db_engine, create_session_factory; from app.scheduler.jobs import SchedulerService; s = get_settings(); f = create_session_factory(create_db_engine(s.DATABASE_URL)); print(asyncio.run(SchedulerService(f).expire_past_events()))"
```

### Bloque 11: Reportes, auditoría y roles

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 11.1 | [A] | `/reportes` | Los totales coinciden con el SQL S-1 (sección 5) |
| 11.2 | [A] | `/audit` | Últimos 20 eventos, con hora de Bogotá |
| 11.3 | [A] | Usuarios y roles → escribe tu `telegram_id` | Resumen por canal: admin, prestador y visitante. **No te quites tu propio rol de admin.** |
| 11.4 | [A] | (Segunda cuenta) asignarle el rol de admin, comprobar que entra al bot Admin y luego revocarlo | Entra mientras tiene el rol; después recibe MSG-04 |

### Bloque 12: Permisos entre bots, cancelación y robustez

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 12.1 | [V] | `/reportes`, `/audit`, `/ofertas`, `/crear_oferta` | Rechazo o redirección al bot correcto |
| 12.2 | [P] | `/reportes`, `/buscar` | Rechazo o redirección |
| 12.3 | [P] | `/crear_oferta`, llena 3 pasos y envía `/cancelar` | «Cancelado» y vuelve al menú |
| 12.4 | [P] | Inicia `/crear_oferta`, llena 2 pasos, **reinicia la app** (Ctrl+C y `.\iniciar.bat`) y continúa | El formulario sigue donde iba (se guarda en PostgreSQL) |
| 12.5 | — | `docker compose stop db` y pulsa un botón en cualquier bot | Mensaje genérico de error, sin detalles técnicos. `curl.exe http://localhost:8010/health` → 503 |
| 12.6 | — | `docker compose start db` | Todo vuelve a funcionar; `/health` → ok |
| 12.7 | Terminal 1 | Revisa los logs de uvicorn | JSON, sin tokens, sin el texto de los mensajes y sin nombres de usuario |

### Bloque 13: Asistente de IA (lenguaje natural)

Requisito: `GROQ_API_KEY` en `.env` y `.venv\Scripts\python.exe -m app.ai.check` mostrando `OK`.

| # | Bot | Escribe (sin comandos) | Esperado |
|---|---|---|---|
| 13.1 | [V] | «quiero ver el menú» | Aparece el menú real con sus botones |
| 13.2 | [V] | «hoteles en Manizales» | Lista de resultados ya filtrada (municipio y tipo), con «Ver» y paginación |
| 13.3 | [V] | «muéstrame el Hotel Aurora» | Detalle con fotos, mapa y botón de solicitar información |
| 13.4 | [V] | «quiero pedir información de esa oferta» | Se abre el formulario de solicitud; se envía solo al confirmar con botones |
| 13.5 | [V] | «qué eventos hay» | Lista de eventos vigentes |
| 13.6 | [V] | «hoteles en Bogotá» | Explica que no existe ese municipio y sugiere los disponibles |
| 13.7 | [P] | «quiero publicar una nueva oferta» | Se abre `/crear_oferta` (si el prestador está aprobado) |
| 13.8 | [P] | «tengo mensajes de turistas?» | Se abren las solicitudes recibidas |
| 13.9 | [A] | «ofertas pendientes de revisar» | Listado de pendientes con sus botones |
| 13.10 | [A] | «dame los reportes» | Reporte de totales |
| 13.11 | [V] | «dame los reportes» | No muestra reportes (no es admin); responde amablemente |
| 13.12 | [P] | Durante `/registrar`, en el paso del tipo, escribe una frase | «Estás completando un formulario…» (la IA no interfiere) |
| 13.13 | [V] | Cambia a English y escribe «show me restaurants» | Respuesta en inglés |
| 13.14 | — | Quita `GROQ_API_KEY`, reinicia y escribe texto libre | Responde con el menú (los botones siguen funcionando) |

### Bloque 14: Panel visual (Mini App)

| # | Bot | Acción | Esperado |
|---|---|---|---|
| 14.1 | [V] | Abre 2 ofertas desde `/buscar` → «Ver», luego menú → «📊 Panel» | Barra inferior con Inicio · Solicitudes · Explorar; en Explorar aparecen las 2 ofertas vistas |
| 14.2 | [P] | Menú → «📊 Panel» (prestador aprobado) | «Mi panel»: visitas de 14.1, visitantes únicos, solicitudes, gráfica diaria, tabla de ofertas y últimos interesados |
| 14.3 | [P] | Revisa «Últimos interesados» | El `@usuario` aparece solo en solicitudes donde el visitante autorizó compartirlo |
| 14.4 | [A] | Menú → «📊 Panel» | Panel de administración con pendientes, actividad diaria, más vistas, distribuciones y auditoría |
| 14.5 | [P] | Prestador pendiente o sin registro: `/panel` | No hay botón; `/panel` explica que se activa al aprobarse |
| 14.6 | todos | Cambia Telegram a modo oscuro y abre el panel | Colores oscuros legibles |
| 14.7 | [V] | Escribe al asistente «quiero ver mis estadísticas» | Responde con el botón para abrir el panel |
| 14.8 | — | Abre `https://<tu-tunel>/miniapp/admin` en un navegador normal | «Abre este panel desde el botón Panel…» (sin firma de Telegram no muestra datos) |

---

## 5. Verificaciones SQL (en psql)

```sql
-- S-1 conteos para comparar con /reportes
SELECT status, count(*) FROM offers GROUP BY status;
SELECT status, count(*) FROM provider_profiles GROUP BY status;
SELECT count(*) FROM requests;
-- S-2 como máximo una versión pendiente por oferta (debe devolver 0 filas)
SELECT offer_id FROM offer_versions WHERE review_status = 'pendiente'
GROUP BY offer_id HAVING count(*) > 1;
-- S-3 identidad por canal: tu telegram_id aparece una vez por cada bot que usaste
SELECT id, channel, telegram_id, role, language FROM users ORDER BY telegram_id, channel;
-- S-4 fotos de Hotel Aurora (deben ser 10)
SELECT count(*) FROM offer_photos p JOIN offers o ON o.published_version_id = p.version_id
WHERE o.name_normalized = 'hotel aurora';
-- S-5 auditoría inmutable: las 3 sentencias deben FALLAR con "audit_log is append-only"
UPDATE audit_log SET reason = 'x' WHERE id = (SELECT min(id) FROM audit_log);
DELETE FROM audit_log WHERE id = (SELECT min(id) FROM audit_log);
TRUNCATE audit_log;
```

`\q` para salir de psql.

---

## 6. Cierre

```powershell
.venv\Scripts\python.exe -m app.bot.webhooks delete
```

Después detén uvicorn y el túnel con Ctrl+C. Para apagar la base:

```powershell
docker compose stop db
```

---

## 7. Registro de resultados

| Bloque | Qué valida | Res. |
|---|---|---|
| 2 | ruff, mypy y pytest (332) | |
| 3 | `/health`, webhooks registrados, 403/404 | |
| 1 | Arranque, idioma, ayuda, MSG-04 | |
| 2 (manual) | Municipios y categorías | |
| 3 (manual) | Registro y aprobación del prestador | |
| 4 | Creación de ofertas, fotos, duplicados, fechas | |
| 5 | Revisión: aprobar, rechazar, reenviar | |
| 6 | Búsqueda, paginación, detalle, `/eventos` | |
| 7 | Edición con versión pendiente | |
| 8 | Solicitudes y privacidad del @usuario | |
| 9 | Suspender, desactivar, municipio inactivo | |
| 10 | Eventos vencidos y reactivación | |
| 11 | Reportes, auditoría, roles | |
| 12 | Permisos, `/cancelar`, persistencia, errores, logs | |
| 13 | Asistente de IA en lenguaje natural | |
| 14 | Panel visual (Mini App) | |
| 5 (SQL) | S-1 a S-5 | |

Si algo falla, anota el número del paso, lo que viste (captura) y las últimas líneas del log de
la terminal 1.
