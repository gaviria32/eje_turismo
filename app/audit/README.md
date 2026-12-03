# AuditLog (`app/audit`)

## Responsabilidad
Registrar de forma inalterable (append-only, RNF-008) todo cambio de estado en prestadores, ofertas, eventos, municipios y categorías con fecha, responsable y motivo opcional (RF-015, BR-011), además de permitir consultar los registros recientes (`/audit`). En Fase 1 solo expone firmas/stubs.

## Interfaz pública
- `AuditLog` (`app/audit/interfaces.py`):
  - `record_transition(...) -> None`
  - `list_recent(limit: int = 20) -> list[dict[str, Any]]`
