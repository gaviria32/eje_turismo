# Módulo `bot` (`BotWebhookHandler`)

## Responsabilidad
Adaptador de interfaz de Telegram (RF-018). Recibe actualizaciones mediante `POST /webhook/telegram`, valida el secreto del header `X-Telegram-Bot-Api-Secret-Token` y delega el procesamiento al `Dispatcher` de `aiogram 3.x`. No contiene lógica de negocio ni acceso directo a dominio.

En Fase 1 expone únicamente `/start` -> `"Bot activo"` en el router común y mantiene vacíos los routers por rol (`visitor`, `provider`, `admin`).

## Interfaz pública
- `create_bot(token: str, session: BaseSession | None = None) -> Bot`
- `create_dispatcher() -> Dispatcher`
- `verify_webhook_secret(header_secret: str | None, expected_secret: str) -> bool`
- `BotWebhookHandler`, `webhook_router` (`POST /webhook/telegram`)
- Routers: `common_router`, `visitor_router`, `provider_router`, `admin_router`
