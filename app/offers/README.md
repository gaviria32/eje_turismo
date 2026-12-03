# OfferManagement (`app/offers`)

## Responsabilidad
Concentrar la lógica de negocio del catálogo turístico: taxonomía de municipios y categorías (RF-001), creación/edición con versionado de ofertas aprobadas (RF-006, RF-007, RF-008), validación de fotos y duplicados (RF-016, RF-017), búsqueda para visitantes (RF-011), solicitudes de información/reserva (RF-012, RF-014) y reportes agregados (RF-004). En Fase 1 solo expone firmas/stubs.

## Interfaz pública
- `OfferManagement` (`app/offers/interfaces.py`):
  - `search_offers(...) -> list[dict[str, Any]]`
  - `create_offer(provider_telegram_id: int, data: dict[str, Any]) -> int`
  - `create_offer_version(offer_id: int, provider_telegram_id: int, data: dict[str, Any]) -> int`
  - `change_offer_status(offer_id: int, new_status: str, actor_telegram_id: int, reason: str | None = None) -> None`
  - `create_inquiry(offer_id: int, visitor_telegram_id: int, message: str, share_username: bool) -> int`
