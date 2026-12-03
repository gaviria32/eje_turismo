# NotificationService (`app/notifications`)

## Responsabilidad
Orquestar el envío de notificaciones salientes mediante el bot de Telegram a administradores (nuevos prestadores, ofertas pendientes, posibles duplicados), prestadores (cambios de estado y nuevas solicitudes, RF-013) y visitantes (respuestas a solicitudes). En Fase 1 solo expone firmas/stubs.

## Interfaz pública
- `NotificationService` (`app/notifications/interfaces.py`):
  - `notify_admins(text: str) -> None`
  - `notify_user(telegram_id: int, text: str) -> None`
