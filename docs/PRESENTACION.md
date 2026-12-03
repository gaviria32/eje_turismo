# Guion de pruebas para la presentación

Son 13 capturas, cada una ligada a un punto del enunciado. Hazlas en este orden: cada paso
deja listos los datos del siguiente.

## Antes de empezar (sin capturas)

1. Ejecuta `.\iniciar.bat` y espera el recuadro verde «Eje Turismo en marcha».
2. **Bot Admin** → Municipios → Manizales → Editar. En la descripción escribe, por ejemplo:
   «Capital de Caldas, corazón del Paisaje Cultural Cafetero. Zonas: Centro histórico, Chipre,
   El Cable, Termales.»
3. Comprueba que tienes al menos una oferta aprobada **con fotos** (por ejemplo Hotel Aurora)
   y un **evento** vigente.
4. Configura un `@usuario` en tu Telegram: hace falta para mostrar el permiso de compartirlo.

---

## Capturas

| # | Bot | Qué hacer | Qué capturar | Punto del enunciado |
|---|---|---|---|---|
| 1 | Admin | `/start` | El panel: Municipios, Categorías, Prestadores, Usuarios y roles, Ofertas, Reportes, Auditoría | Administrador: gestiona municipios, categorías, publicaciones y usuarios |
| 2 | Prestador | `/crear_oferta` → **Atractivo** → Manizales → categoría **Histórico y patrimonial** → nombre, descripción, contacto → **comparte la ubicación** con el clip 📎 → horario → 2 fotos → «Terminar fotos» | El **resumen** antes de enviar (tipo, municipio, categoría, horario, ubicación, fotos) | Prestador registra su información · atractivos patrimoniales · galería y georreferenciación |
| 3 | Admin | Llega «Oferta pendiente» → **Aprobar** | El aviso con los botones Aprobar / Rechazar / Ver | Información **sujeta a validación** |
| 4 | Visitante | `/start` | El menú: Buscar, Eventos, Municipios, 📊 Panel | El visitante consulta mediante Telegram |
| 5 | Visitante | **Municipios** → Manizales | La ficha: descripción con zonas y botones «Alojamiento (n)», «Atractivo (n)»… | Municipios y destinos |
| 6 | Visitante | Toca «Atractivo» → **Ver** la oferta del paso 2 | El **álbum**, el **pin de ubicación** y el detalle con horario, contacto y botones (Solicitar información · Quiero reservar · Ver mapa) | Fichas de atractivos · fotos, ubicación, horarios y contacto |
| 7 | Visitante | `/eventos` | La agenda de eventos vigentes | Eventos |
| 8 | Visitante | `/buscar` → Manizales → Alojamiento → Omitir palabra | La lista de resultados con botones | Organización por municipio, categoría y tipo |
| 9 | Visitante | En un alojamiento → **Quiero reservar** → fecha → personas → mensaje → compartir @usuario | La **confirmación** «Interés en reservar» con fecha, personas y mensaje | Manifestar interés en una reserva |
| 10 | Prestador | Llega la notificación → Ver → **Responder** «Hay disponibilidad, te esperamos» → Confirmar | La notificación marcada «🗓 Interés en reservar» y la respuesta enviada | La reserva se remite al prestador para que la confirme |
| 11 | Visitante | — | El mensaje recibido con la respuesta del prestador | Contacto y solicitudes |
| 12 | Visitante | Escribe «quiero ver restaurantes en Manizales» | La lista ya filtrada y la frase del asistente | Consulta en lenguaje natural (extra) |
| 13 | Prestador y Admin | Menú → **📊 Panel** | El panel del prestador en Inicio (visitas, solicitudes, gráfica) y el panel de administración en Inicio | Reportes visuales (extra) |

## Si te preguntan

- **Reservas y pagos:** no hay motor de reservas ni pagos, como permite el alcance. El
  «Interés en reservar» le llega al prestador, que confirma por el chat.
- **Validación:** toda oferta nueva o editada queda pendiente hasta que el admin la aprueba.
  Mientras se revisa una edición, sigue visible la versión anterior.
- **Privacidad:** el `@usuario` del visitante solo se comparte si él lo autoriza.
- **Vigencia de eventos:** los eventos vencidos se ocultan solos.
