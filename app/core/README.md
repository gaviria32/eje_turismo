# Módulo `core`

## Responsabilidad
Provee infraestructura transversal para todo el monolito:
- Carga y validación estricta de configuración por variables de entorno (`config.py`).
- Logging estructurado en JSON con redacción de secretos y sin PII innecesaria (`logging.py`).
- Interfaz base de internacionalización (`es` / `en`) para mensajes del bot (`i18n.py`, RF-010, BR-013).

## Interfaz pública
- `Settings`, `get_settings()`
- `configure_logging()`, `get_logger()`
- `Translator` (stub para Fase 3)
