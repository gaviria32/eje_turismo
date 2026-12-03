# Eje Turismo Bot

Bots de Telegram para promover la oferta turistica de Manizales y el Eje Cafetero.
Stack: FastAPI, aiogram 3, SQLAlchemy 2 async, Alembic, PostgreSQL 16, APScheduler.

> Estado: fases 1-9 implementadas y con pruebas automáticas en verde; falta la prueba manual (`docs/GUIA_PRUEBAS_PASO_A_PASO.md`).

## Inicio rapido (Windows)
Con Docker Desktop abierto y el `.env` completo (seccion 1):

```powershell
.\iniciar.bat
```

Un solo comando levanta PostgreSQL, aplica migraciones, abre el tunel (ngrok o cloudflared),
arranca la app en el puerto **8010**, registra los 3 webhooks con la URL del tunel y deja los
logs en la misma ventana. `Ctrl+C` detiene todo. No hace falta editar `WEBHOOK_BASE_URL`.
Opciones: `.\iniciar.ps1 -Puerto 8020`, `-Tunel cloudflared`, `-Recargar` (recarga al editar codigo).

Pruebas automaticas (ruff + mypy + pytest sobre la base `eje_turismo_test`):

```powershell
.\pruebas.bat
```

> Se usa el puerto 8010 porque en Windows varios servidores pueden escuchar a la vez en el
> 8000 (p. ej. otro proyecto) y Telegram terminaria hablando con el servidor equivocado (404).

## Funciones para el visitante
- **Municipios** (`/municipios` o boton del menu): ficha de cada municipio con su descripcion
  (zonas y destinos) y sus ofertas por tipo.
- **Detalle de oferta**: album de fotos, pin de ubicacion de Telegram, horario, contacto y
  botones «Solicitar informacion» y «Quiero reservar» (fecha y personas opcionales; el
  prestador confirma por el chat, no hay motor de reservas ni pagos).
- Guion de la presentacion: `docs/PRESENTACION.md`.

## Asistente de IA (lenguaje natural)
Los tres bots entienden mensajes escritos con normalidad ("quiero ver el menu", "hoteles en
Villamaria", "muestrame las ofertas pendientes"). El asistente usa Groq (`openai/gpt-oss-20b`)
y abre las mismas pantallas y botones del sistema, con los mismos permisos por bot y rol.
Botones, comandos y formularios siguen funcionando igual y tienen prioridad.

1. Crea una clave en https://console.groq.com/keys y ponla en `GROQ_API_KEY` del `.env`.
2. Comprueba clave y modelo (no usa Telegram):
   ```powershell
   .venv\Scripts\python.exe -m app.ai.check
   ```
3. Reinicia la app (`.\iniciar.bat`).

Sin `GROQ_API_KEY` (o con `AI_ENABLED=false`) el bot responde al texto libre con el menu.
Ajustes: `AI_MODEL`, `AI_REASONING_EFFORT` (low/medium/high), `AI_MAX_HISTORY_MESSAGES`,
`AI_RATE_LIMIT_PER_MINUTE`. El texto que escriben los usuarios se envia a Groq.

## Panel visual (Telegram Mini App)
Cada bot tiene un boton "📊 Panel" en su menu (y el comando `/panel`) que abre una pagina
dentro de Telegram con reportes y graficas de solo lectura:
- **Visitante**: sus solicitudes y respuestas, ofertas vistas, proximos eventos y catalogo.
- **Prestador aprobado**: visitas a sus ofertas (30 dias), visitantes unicos, solicitudes,
  tasa y tiempo de respuesta, actividad diaria y ultimos interesados (`@usuario` solo si lo
  autorizaron).
- **Admin**: pendientes de revision, totales, actividad diaria, ofertas mas vistas,
  distribuciones por estado/tipo/municipio y ultimos cambios de auditoria.

La pagina se sirve en `/miniapp/{admin|provider|visitor}` y sus datos en
`/miniapp/api/{canal}/dashboard`, que exige la firma de Telegram (`initData`) del bot del mismo
canal. No hay que configurar nada: usa la URL del tunel que abre `iniciar.bat`.
Con ngrok gratuito, la primera vez Telegram puede mostrar el aviso de ngrok: pulsa "Visit Site".

## 1. Crear los 3 bots
En @BotFather: `/newbot` tres veces (p.ej. `EjeTurismoAdminBot`, `EjeTurismoPrestadorBot`,
`EjeTurismoVisitanteBot`). Copia cada token en `BOT_TOKEN_ADMIN`, `BOT_TOKEN_PROVIDER`,
`BOT_TOKEN_VISITOR`. Genera 3 secretos distintos (solo `A-Za-z0-9_-`), p.ej.
`python -c "import secrets;print(secrets.token_urlsafe(32))"`.
Tu id numerico (@userinfobot) va en `FIRST_ADMIN_TELEGRAM_ID`.

## 2. Arranque manual (alternativa a `iniciar.bat`)

### Base de datos y migraciones
```bash
docker compose up -d db          # PostgreSQL en el puerto 5433
make migrate                     # alembic upgrade head
make seed                        # admin inicial + datos base (idempotente)
```

### Exponer con ngrok y registrar webhooks
```bash
make run                         # terminal 1 (puerto 8000)
ngrok http 8000                  # terminal 2 -> copia https://xxxx.ngrok-free.app
# pon esa URL en WEBHOOK_BASE_URL (.env), reinicia `make run`
make webhooks                    # setWebhook de los 3 bots
make webhooks-info               # debe mostrar 3 URLs y last_error_message vacio
```
`make webhooks-delete` los quita. Si ngrok cambia de URL, repite `make webhooks`.

## 4. Probar con una sola cuenta de Telegram
Abre los tres bots y envia `/start` a cada uno:
- Bot **Admin**: tu `FIRST_ADMIN_TELEGRAM_ID` es admin; cualquier otro recibe "Acceso no autorizado".
- Bot **Prestador**: `/registrar`, luego (aprobado por admin) `/crear_oferta`, `/solicitudes`.
- Bot **Visitante**: `/buscar`, `/eventos`, solicitar informacion.
Guia completa paso a paso: `docs/PLAN_DE_PRUEBAS.md`.

## 5. Calidad
```bash
make lint      # ruff + mypy
make test      # pytest (requiere PostgreSQL de pruebas, ver conftest.py)
```

## Documentacion
- `docs/PHASES.md`, `docs/PLAN_DE_PRUEBAS.md`
- `docs/adr/ADR-005-multi-bot-por-canal.md`, `docs/SPEC_v1.1_CHANGES.md`
