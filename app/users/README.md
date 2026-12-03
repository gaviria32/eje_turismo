# UserManagement (`app/users`)

## Responsabilidad
Gestionar la identidad basada exclusivamente en `telegram_id` (RNF-001), la asignación y verificación de roles (`admin`, `prestador`, `visitante`, RNF-002), la preferencia de idioma (`es` / `en`, RF-010) y el registro/aprobación/suspensión de prestadores (RF-002, RF-005). En Fase 1 solo expone firmas/stubs.

## Interfaz pública
- `UserManagement` (`app/users/interfaces.py`):
  - `get_role_by_telegram_id(telegram_id: int) -> str`
  - `set_language(telegram_id: int, locale: Locale) -> None`
  - `register_provider(telegram_id: int, business_name: str, offer_type: str, phone: str, email: str) -> int`
  - `change_provider_status(provider_id: int, new_status: str, actor_telegram_id: int, reason: str | None = None) -> None`
