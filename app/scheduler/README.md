# Scheduler (`app/scheduler`)

## Responsabilidad
Ejecutar procesos automáticos programados con APScheduler en la zona horaria configurada (`America/Bogota`), principalmente el ocultamiento diario de eventos vencidos a las 00:00 (RF-009, BR-009). Se implementará en Fase 9; en Fase 1 solo define la interfaz pública.

## Interfaz pública
- `Scheduler` (`app/scheduler/interfaces.py`):
  - `start() -> None`
  - `shutdown() -> None`
  - `hide_expired_events() -> int`
