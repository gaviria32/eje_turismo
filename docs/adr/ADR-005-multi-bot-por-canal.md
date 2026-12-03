# ADR-005: Un bot de Telegram por rol (canal)

**Estado:** Aceptado

## Contexto
Para probar admin, prestador y visitante desde una sola cuenta de Telegram se necesitan
conversaciones separadas. Un unico bot mezcla los tres roles en un mismo chat.

## Decision
- Tres bots (BotFather): `admin`, `provider`, `visitor` (enum `BotChannel`).
- Webhook `POST /webhook/telegram/{channel}` con secreto propio por canal
  (`hmac.compare_digest`; 403 secreto invalido, 404 canal desconocido).
- La identidad es `(channel, telegram_id)`: el mismo humano tiene una fila por bot, con
  su propio rol e idioma.
- Un `Dispatcher` por canal; FSM compartido en `PostgresFSMStorage` con `bot_id` en la clave.
- El bot admin responde MSG-04 a quien no tenga rol admin. Los comandos de otro rol en un
  bot equivocado se redirigen/guardan (AC-014).
- Notificaciones cross-bot: el servicio usa el bot del destinatario (admin->bot admin,
  prestador->bot prestador, visitante->bot visitante).

## Consecuencias
+ Pruebas por rol desde una cuenta; aislamiento de permisos mas claro.
- Hay que configurar 3 tokens/secretos y 3 webhooks (`make webhooks`).
- Un usuario debe iniciar cada bot (`/start`) antes de poder recibir mensajes de el.
