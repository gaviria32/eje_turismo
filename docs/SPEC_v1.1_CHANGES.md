# Cambios respecto a SPEC v1.0 (propuesta v1.1)

1. **Multi-bot por rol** (ADR-005): la "identidad unica por telegram_id" se amplia a
   `(canal, telegram_id)`. Las preferencias de idioma se guardan por canal.
2. **Webhook**: `/webhook/telegram` pasa a `/webhook/telegram/{channel}`; variables de
   entorno `BOT_TOKEN_*`, `WEBHOOK_SECRET_*`, `WEBHOOK_BASE_URL`.
3. **Registro de prestador** solo en el bot de prestadores; en el bot de visitantes
   `/registrar` redirige.
4. **Notificaciones** se envian por el bot del rol del destinatario.
5. Limite de solicitud 500 caracteres, 5 resultados por pagina, reporte y `/audit`
   (ultimos 20 eventos, hora Bogota) como interpretacion de RF-014/RF-015.
