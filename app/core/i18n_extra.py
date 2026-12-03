"""Textos i18n (es, en) de las Fases 5 a 9: registro, ofertas, revisión, búsqueda y solicitudes.

Cada entrada es `clave: (español, inglés)`. Se fusiona en `CATALOG` desde `app.core.i18n`.
Trazabilidad: RF-005..RF-013, RF-016, RF-017, HU-09..HU-30, MSG-01..MSG-04, RNF-010.
"""

EXTRA: dict[str, tuple[str, str]] = {
    # ---------------------------------------------------------------- botones comunes
    "btn.back": ("Volver", "Back"),
    "btn.send": ("Enviar", "Send"),
    "btn.keep": ("Mantener actual", "Keep current"),
    "btn.finish_photos": ("Terminar fotos", "Finish photos"),
    "btn.more_filters": ("Cambiar filtros", "Change filters"),
    "btn.menu": ("Menú principal", "Main menu"),
    "menu.btn.my_offers": ("Mis ofertas", "My offers"),
    "menu.btn.requests": ("Solicitudes", "Requests"),
    "menu.btn.events": ("Eventos", "Events"),
    "admin.btn.offers": ("Ofertas", "Offers"),
    "cmd.desc.solicitudes": ("Solicitudes recibidas", "Received requests"),
    "cmd.desc.ofertas": ("Revisar ofertas", "Review offers"),
    "cmd.desc.eventos": ("Próximos eventos", "Upcoming events"),
    # ---------------------------------------------------------------- estados
    "status.aprobada": ("Aprobada", "Approved"),
    "status.rechazada": ("Rechazada", "Rejected"),
    "status.suspendida": ("Suspendida", "Suspended"),
    "status.desactivada": ("Desactivada", "Deactivated"),
    "status.nueva": ("Nueva", "New"),
    "status.respondida": ("Respondida", "Answered"),
    "status.cerrada": ("Cerrada", "Closed"),
    "status.in_review": ("En revisión", "Under review"),
    "status.event_inactive": ("Evento finalizado", "Event ended"),
    # ---------------------------------------------------------------- registro (Fase 5)
    "reg.intro": (
        "Registro de prestador. Le haré unas preguntas; puede cancelar cuando quiera.\n\n"
        "¿Cuál es el nombre de su empresa o negocio?",
        "Provider registration. I will ask a few questions; you can cancel at any time.\n\n"
        "What is the name of your company or business?",
    ),
    "reg.ask_type": (
        "¿Qué tipo de oferta principal ofrece?",
        "What main type of offer do you provide?",
    ),
    "reg.ask_phone": ("Indique su teléfono de contacto:", "Enter your contact phone number:"),
    "reg.ask_email": ("Indique su correo electrónico:", "Enter your email address:"),
    "reg.err.company": (
        "El nombre de la empresa es obligatorio y no puede superar 255 caracteres",
        "The company name is required and cannot exceed 255 characters",
    ),
    "reg.err.phone": (
        "Teléfono no válido (use entre 7 y 15 dígitos; puede incluir +, espacios y guiones)",
        "Invalid phone (use 7 to 15 digits; +, spaces and hyphens allowed)",
    ),
    "reg.err.email": ("Correo electrónico no válido", "Invalid email address"),
    "reg.confirm": (
        "Revise su registro:\n\nEmpresa: {company}\nTipo: {type}\nTeléfono: {phone}\n"
        "Correo: {email}\n\n¿Enviar el registro?",
        "Review your registration:\n\nCompany: {company}\nType: {type}\nPhone: {phone}\n"
        "Email: {email}\n\nSubmit the registration?",
    ),
    "reg.btn.submit": ("Enviar registro", "Submit registration"),
    "reg.submitted": (
        "Registro recibido, pendiente de aprobación. Le avisaremos cuando sea revisado.",
        "Registration received, pending approval. We will notify you once it is reviewed.",
    ),
    "reg.wrong_channel_admin": (
        "Este bot es solo para administración.",
        "This bot is for administration only.",
    ),
    "provider.not_approved_menu": (
        "Su cuenta aún no puede gestionar ofertas.",
        "Your account cannot manage offers yet.",
    ),
    "provider.use_provider_bot": (
        "Esta función está disponible en el bot de prestadores.",
        "This feature is available in the providers bot.",
    ),
    "visitor.use_visitor_bot": (
        "Esta función está disponible en el bot de visitantes.",
        "This feature is available in the visitors bot.",
    ),
    # ---------------------------------------------------------------- formulario de ofertas
    "offer.form.intro_create": (
        "Vamos a crear una oferta. Se enviará a revisión del administrador.",
        "Let's create an offer. It will be sent for administrator review.",
    ),
    "offer.form.intro_edit": (
        "Editando «{name}». Envíe el nuevo valor o pulse «Mantener actual».",
        "Editing «{name}». Send the new value or press «Keep current».",
    ),
    "offer.ask.type": ("¿Qué tipo de oferta desea crear?", "What type of offer do you want?"),
    "offer.ask.municipality": ("Seleccione el municipio:", "Select the municipality:"),
    "offer.ask.category": (
        "Seleccione la categoría (opcional):",
        "Select the category (optional):",
    ),
    "offer.ask.name": ("Nombre de la oferta:", "Offer name:"),
    "offer.ask.description": ("Descripción de la oferta:", "Offer description:"),
    "offer.ask.contact": (
        "Contacto (teléfono, correo o red social):",
        "Contact (phone, email or social network):",
    ),
    "offer.ask.location": (
        "Ubicación: comparta una ubicación de Telegram, escriba «latitud, longitud» "
        "(ej. 5.0703, -75.5138) o pegue un enlace de mapa (https://…).",
        "Location: share a Telegram location, type «latitude, longitude» "
        "(e.g. 5.0703, -75.5138) or paste a map link (https://…).",
    ),
    "offer.ask.start_date": (
        "Fecha de inicio del evento (AAAA-MM-DD o DD/MM/AAAA):",
        "Event start date (YYYY-MM-DD or DD/MM/YYYY):",
    ),
    "offer.ask.end_date": (
        "Fecha de fin del evento (AAAA-MM-DD o DD/MM/AAAA):",
        "Event end date (YYYY-MM-DD or DD/MM/YYYY):",
    ),
    "offer.ask.duration": ("Duración de la ruta (ej. 3 horas):", "Route duration (e.g. 3 hours):"),
    "offer.ask.meeting_point": ("Punto de encuentro:", "Meeting point:"),
    "offer.ask.schedule": (
        "Horario de atención (ej. Lunes a domingo 8:00-18:00):",
        "Opening hours (e.g. Mon-Sun 8:00-18:00):",
    ),
    "offer.ask.name_en": (
        "Nombre en inglés (opcional):",
        "Name in English (optional):",
    ),
    "offer.ask.description_en": (
        "Descripción en inglés (opcional):",
        "Description in English (optional):",
    ),
    "offer.ask.photos": (
        "Envíe las fotos una por una (máx. {max_photos}, ≤ 2 MB cada una, como foto y no como "
        "archivo). Fotos recibidas: {count}. Cuando termine pulse «Terminar fotos».",
        "Send photos one by one (max {max_photos}, ≤ 2 MB each, as a photo and not as a "
        "file). Photos received: {count}. Press «Finish photos» when done.",
    ),
    "offer.ask.photos_edit_note": (
        "\nSi envía una foto nueva se reemplazarán las fotos actuales; si no, se mantienen.",
        "\nIf you send a new photo, the current photos are replaced; otherwise they are kept.",
    ),
    "offer.photo.received": (
        "Foto {count}/{max_photos} recibida.",
        "Photo {count}/{max_photos} received.",
    ),
    "offer.photo.as_document": (
        "Envíe la imagen como foto, no como archivo.",
        "Send the image as a photo, not as a file.",
    ),
    "offer.err.empty": ("El campo no puede estar vacío", "The field cannot be empty"),
    "offer.err.too_long": (
        "Máximo {max_len} caracteres",
        "Maximum {max_len} characters",
    ),
    "offer.err.location": (
        "Ubicación no válida. Use «latitud, longitud», una ubicación de Telegram o un enlace "
        "https://",
        "Invalid location. Use «latitude, longitude», a Telegram location or an https:// link",
    ),
    "offer.err.date": (
        "Fecha no válida. Use AAAA-MM-DD o DD/MM/AAAA",
        "Invalid date. Use YYYY-MM-DD or DD/MM/YYYY",
    ),
    "offer.err.end_before_start": (
        "La fecha de fin no puede ser anterior a la de inicio",
        "The end date cannot be earlier than the start date",
    ),
    "offer.err.photo_max": (
        "Máximo {max_photos} fotos permitidas por oferta",
        "A maximum of {max_photos} photos is allowed per offer",
    ),
    "offer.err.photo_size": (
        "El tamaño máximo permitido es 2 MB",
        "The maximum allowed size is 2 MB",
    ),
    "offer.err.photo_unknown_size": (
        "No se pudo determinar el tamaño de la foto; envíela de nuevo",
        "Could not determine the photo size; please send it again",
    ),
    "offer.err.own_duplicate": (
        "Ya tiene una oferta igual (mismo tipo, municipio y nombre). No se puede duplicar.",
        "You already have an identical offer (same type, municipality and name).",
    ),
    "offer.err.no_taxonomy": (
        "No hay municipios activos disponibles. Contacte al administrador.",
        "No active municipalities available. Contact the administrator.",
    ),
    "offer.skip": ("Omitir", "Skip"),
    "offer.confirm": (
        "Revise su oferta:\n\n{summary}\n\n¿Enviar a revisión?",
        "Review your offer:\n\n{summary}\n\nSubmit for review?",
    ),
    "offer.confirm_edit": (
        "Revise los cambios:\n\n{summary}\n\n¿Enviar la edición a revisión?",
        "Review the changes:\n\n{summary}\n\nSubmit the edit for review?",
    ),
    "offer.btn.submit": ("Enviar a revisión", "Submit for review"),
    "offer.created": (
        "Oferta enviada. Estado: pendiente de revisión.",
        "Offer submitted. Status: pending review.",
    ),
    "offer.edited_pending": (
        "Edición enviada a revisión. La versión aprobada sigue visible mientras tanto.",
        "Edit submitted for review. The approved version stays visible meanwhile.",
    ),
    "offer.edited_resubmitted": (
        "Oferta corregida y reenviada a revisión.",
        "Offer corrected and resubmitted for review.",
    ),
    "offer.duplicate_warning": (
        "Aviso: existe una oferta similar en el mismo municipio (posible duplicado). "
        "Se enviará igualmente a revisión.",
        "Notice: a similar offer exists in the same municipality (possible duplicate). "
        "It will still be sent for review.",
    ),
    "offer.summary.type": ("Tipo", "Type"),
    "offer.summary.municipality": ("Municipio", "Municipality"),
    "offer.summary.category": ("Categoría", "Category"),
    "offer.summary.name": ("Nombre", "Name"),
    "offer.summary.description": ("Descripción", "Description"),
    "offer.summary.contact": ("Contacto", "Contact"),
    "offer.summary.location": ("Ubicación", "Location"),
    "offer.summary.start_date": ("Inicio", "Start"),
    "offer.summary.end_date": ("Fin", "End"),
    "offer.summary.duration": ("Duración", "Duration"),
    "offer.summary.meeting_point": ("Punto de encuentro", "Meeting point"),
    "offer.summary.schedule": ("Horario", "Hours"),
    "offer.summary.name_en": ("Nombre (EN)", "Name (EN)"),
    "offer.summary.description_en": ("Descripción (EN)", "Description (EN)"),
    "offer.summary.photos": ("Fotos", "Photos"),
    "offer.summary.status": ("Estado", "Status"),
    "offer.summary.provider": ("Prestador", "Provider"),
    "offer.summary.map": ("Mapa", "Map"),
    "offer.summary.none": ("—", "—"),
    "offer.summary.rejection": ("Motivo del rechazo", "Rejection reason"),
    # ---------------------------------------------------------------- mis ofertas (prestador)
    "myoffers.title": (
        "Sus ofertas (página {page}/{total_pages}):",
        "Your offers (page {page}/{total_pages}):",
    ),
    "myoffers.empty": (
        "Aún no tiene ofertas. Use «Crear oferta» para publicar la primera.",
        "You have no offers yet. Use «Create offer» to publish your first one.",
    ),
    "myoffers.btn.edit": ("Editar", "Edit"),
    "myoffers.btn.resubmit": ("Corregir y reenviar", "Correct and resubmit"),
    "myoffers.btn.deactivate": ("Desactivar", "Deactivate"),
    "myoffers.btn.activate": ("Activar", "Activate"),
    "myoffers.deactivated": ("Oferta desactivada.", "Offer deactivated."),
    "myoffers.activated": ("Oferta activada.", "Offer activated."),
    "myoffers.cannot_edit": (
        "Esta oferta no se puede editar en su estado actual.",
        "This offer cannot be edited in its current state.",
    ),
    "myoffers.not_found": ("Oferta no encontrada.", "Offer not found."),
    # ---------------------------------------------------------------- notificaciones
    "notif.admin.new_offer": (
        "Oferta pendiente: «{name}» ({company}). Revísela:",
        "Pending offer: «{name}» ({company}). Review it:",
    ),
    "notif.admin.new_version": (
        "Edición pendiente de la oferta «{name}» ({company}). Revísela:",
        "Pending edit for offer «{name}» ({company}). Review it:",
    ),
    "notif.admin.duplicate": (
        "Posible duplicado: {name} – {type} – {municipality}",
        "Possible duplicate: {name} – {type} – {municipality}",
    ),
    "notif.provider.offer_status": (
        "Su oferta «{name}» pasó a {status}.",
        "Your offer «{name}» is now {status}.",
    ),
    "notif.provider.offer_status_reason": (
        "Su oferta «{name}» pasó a {status}. Motivo: {reason}",
        "Your offer «{name}» is now {status}. Reason: {reason}",
    ),
    "notif.provider.version_approved": (
        "La edición de su oferta «{name}» fue aprobada y ya está publicada.",
        "The edit of your offer «{name}» was approved and is now published.",
    ),
    "notif.provider.version_rejected": (
        "La edición de su oferta «{name}» fue rechazada. Motivo: {reason}. "
        "La versión aprobada anterior sigue visible.",
        "The edit of your offer «{name}» was rejected. Reason: {reason}. "
        "The previously approved version stays visible.",
    ),
    "notif.provider.view_offer": ("Ver oferta", "View offer"),
    "notif.provider.new_request": (
        "Nueva solicitud sobre «{offer}» de {visitor}:\n\n{message}{username_line}",
        "New request about «{offer}» from {visitor}:\n\n{message}{username_line}",
    ),
    "notif.provider.username_line": (
        "\n\nUsuario de Telegram: @{username}",
        "\n\nTelegram username: @{username}",
    ),
    "notif.provider.view_requests": ("Ver solicitudes", "View requests"),
    "notif.visitor.response": (
        "Respuesta de «{company}» sobre «{offer}»:\n\n{response}",
        "Reply from «{company}» about «{offer}»:\n\n{response}",
    ),
    # ---------------------------------------------------------------- revisión admin (Fase 6)
    "aof.menu_title": (
        "Ofertas ({filter}) – página {page}/{total_pages}:",
        "Offers ({filter}) – page {page}/{total_pages}:",
    ),
    "aof.empty": ("No hay ofertas en este filtro.", "No offers in this filter."),
    "aof.filter.pending": ("Pendientes", "Pending"),
    "aof.filter.approved": ("Aprobadas", "Approved"),
    "aof.filter.rejected": ("Rechazadas", "Rejected"),
    "aof.filter.suspended": ("Suspendidas", "Suspended"),
    "aof.filter.all": ("Todas", "All"),
    "aof.btn.photos": ("Ver fotos", "View photos"),
    "aof.btn.approve_version": ("Aprobar edición", "Approve edit"),
    "aof.btn.reject_version": ("Rechazar edición", "Reject edit"),
    "aof.btn.suspend": ("Suspender", "Suspend"),
    "aof.btn.reactivate": ("Reactivar", "Reactivate"),
    "aof.pending_version_title": ("Edición pendiente", "Pending edit"),
    "aof.reason_prompt": (
        "Escriba el motivo (obligatorio, máx. 300 caracteres):",
        "Write the reason (required, max. 300 characters):",
    ),
    "aof.reason_empty": ("El motivo es obligatorio.", "The reason is required."),
    "aof.confirm_reject": (
        "¿Confirma rechazar «{name}»?\nMotivo: {reason}",
        "Confirm rejecting «{name}»?\nReason: {reason}",
    ),
    "aof.confirm_suspend": (
        "¿Confirma suspender «{name}»?\nMotivo: {reason}",
        "Confirm suspending «{name}»?\nReason: {reason}",
    ),
    "aof.confirm_reject_version": (
        "¿Confirma rechazar la edición de «{name}»?\nMotivo: {reason}",
        "Confirm rejecting the edit of «{name}»?\nReason: {reason}",
    ),
    "aof.done_approved": ("Oferta «{name}» aprobada.", "Offer «{name}» approved."),
    "aof.done_version_approved": (
        "Edición de «{name}» aprobada.",
        "Edit of «{name}» approved.",
    ),
    "aof.done_rejected": ("Oferta «{name}» rechazada.", "Offer «{name}» rejected."),
    "aof.done_version_rejected": (
        "Edición de «{name}» rechazada.",
        "Edit of «{name}» rejected.",
    ),
    "aof.done_suspended": ("Oferta «{name}» suspendida.", "Offer «{name}» suspended."),
    "aof.done_reactivated": ("Oferta «{name}» reactivada.", "Offer «{name}» reactivated."),
    "aof.already_processed": (
        "Esta oferta ya fue procesada por otro administrador (estado actual: {state}).",
        "This offer was already processed by another administrator (current state: {state}).",
    ),
    "aof.possible_duplicate": ("⚠ Posible duplicado", "⚠ Possible duplicate"),
    "aof.not_found": ("Oferta no encontrada.", "Offer not found."),
    # ---------------------------------------------------------------- búsqueda (Fase 7)
    "search.ask_municipality": (
        "¿En qué municipio desea buscar?",
        "Which municipality do you want to search in?",
    ),
    "search.any_municipality": ("Todos los municipios", "All municipalities"),
    "search.ask_type": ("¿Qué tipo de oferta busca?", "What type of offer are you looking for?"),
    "search.any_type": ("Todos los tipos", "All types"),
    "search.ask_category": ("¿Qué categoría?", "Which category?"),
    "search.any_category": ("Todas las categorías", "All categories"),
    "search.ask_keyword": (
        "Escriba una palabra clave o pulse «Omitir».",
        "Type a keyword or press «Skip».",
    ),
    "search.results_title": (
        "Resultados ({total}) – página {page}/{total_pages}:",
        "Results ({total}) – page {page}/{total_pages}:",
    ),
    "search.events_title": (
        "Eventos próximos ({total}) – página {page}/{total_pages}:",
        "Upcoming events ({total}) – page {page}/{total_pages}:",
    ),
    "search.empty": (
        "No se encontraron resultados para su búsqueda.",
        "No results found for your search.",
    ),
    "search.no_municipalities": (
        "Aún no hay municipios disponibles.",
        "No municipalities are available yet.",
    ),
    "menu.btn.municipalities": ("Municipios", "Towns"),
    "cmd.desc.municipios": (
        "Conocer los municipios y sus destinos",
        "Discover the towns and their destinations",
    ),
    "town.list_title": (
        "Municipios del Eje Cafetero. Elige uno para conocerlo:",
        "Towns of the Coffee Region. Choose one to learn about it:",
    ),
    "town.detail": (
        "📍 {name}\n\n{description}\n\nOfertas disponibles: {total}",
        "📍 {name}\n\n{description}\n\nAvailable offers: {total}",
    ),
    "town.no_description": (
        "Aún no hay una descripción de este municipio.",
        "There is no description of this town yet.",
    ),
    "town.btn.type": ("{type} ({count})", "{type} ({count})"),
    "town.btn.all": ("Ver todas las ofertas ({count})", "See all offers ({count})"),
    "town.btn.back": ("Volver a municipios", "Back to towns"),
    "town.unavailable": (
        "Este municipio ya no está disponible.",
        "This town is no longer available.",
    ),
    "menu.btn.panel": ("📊 Panel", "📊 Dashboard"),
    "cmd.desc.panel": ("Abrir tu panel con reportes y gráficas", "Open your dashboard with charts"),
    "panel.open": (
        "Abre tu panel con reportes y gráficas:",
        "Open your dashboard with reports and charts:",
    ),
    "panel.unavailable": (
        "El panel no está disponible en este momento.",
        "The dashboard is not available right now.",
    ),
    "panel.not_allowed": (
        "El panel está disponible cuando tu registro de prestador esté aprobado.",
        "The dashboard is available once your provider registration is approved.",
    ),
    "ai.in_form": (
        "Estás completando un formulario. Usa los botones o responde lo que se te pide; "
        "escribe /cancelar para salir.",
        "You are filling in a form. Use the buttons or answer what is asked; "
        "type /cancel to exit.",
    ),
    "ai.unavailable": (
        "Por ahora solo puedo ayudarte con los botones y comandos. Elige una opción:",
        "For now I can only help you with the buttons and commands. Choose an option:",
    ),
    "ai.rate_limited": (
        "Estás enviando mensajes muy rápido. Espera un momento y vuelve a intentarlo.",
        "You are sending messages too quickly. Please wait a moment and try again.",
    ),
    "ai.error": (
        "No pude entender o procesar tu mensaje en este momento. Puedes usar el menú:",
        "I could not understand or process your message right now. You can use the menu:",
    ),
    "offer.photos_unavailable": (
        "(No se pudieron mostrar las fotos de esta oferta.)",
        "(The photos of this offer could not be displayed.)",
    ),
    "search.detail_unavailable": (
        "Esta oferta ya no está disponible.",
        "This offer is no longer available.",
    ),
    "search.btn.request": ("Solicitar información", "Request information"),
    "search.btn.photos": ("Ver fotos", "View photos"),
    "search.btn.map": ("Ver mapa", "View map"),
    "search.btn.new": ("Nueva búsqueda", "New search"),
    "search.btn.back_results": ("Volver a resultados", "Back to results"),
    # ---------------------------------------------------------------- solicitudes (Fase 8)
    "search.btn.reserve": ("Quiero reservar", "I want to book"),
    "req.ask_date": (
        "Interés en reservar «{offer}».\nEscriba la fecha deseada (AAAA-MM-DD o DD/MM/AAAA) "
        "o pulse Omitir:",
        "Booking interest for «{offer}».\nWrite the desired date (YYYY-MM-DD or DD/MM/YYYY) "
        "or tap Skip:",
    ),
    "req.ask_party": (
        "¿Para cuántas personas? Escriba un número (1-100) o pulse Omitir:",
        "For how many people? Write a number (1-100) or tap Skip:",
    ),
    "req.ask_message_reserve": (
        "Escriba un mensaje para el prestador (ej. tipo de habitación, preguntas). Máx. 500 "
        "caracteres:",
        "Write a message for the provider (e.g. room type, questions). Max. 500 characters:",
    ),
    "req.err.date_range": (
        "La fecha debe ser hoy o una fecha futura (máximo 2 años)",
        "The date must be today or a future date (2 years at most)",
    ),
    "req.err.party": (
        "Escriba un número de personas entre 1 y 100",
        "Write a number of people between 1 and 100",
    ),
    "req.btn.skip": ("Omitir", "Skip"),
    "req.confirm_reserve": (
        "Interés en reservar «{offer}»\n{details}\n\n{message}\n\nCompartir @usuario: "
        "{share}\n\nEl prestador le confirmará disponibilidad por este chat. ¿Enviar?",
        "Booking interest for «{offer}»\n{details}\n\n{message}\n\nShare @username: "
        "{share}\n\nThe provider will confirm availability in this chat. Send?",
    ),
    "req.kind.reserva": ("🗓 Interés en reservar", "🗓 Booking interest"),
    "req.kind.date": ("Fecha: {date}", "Date: {date}"),
    "req.kind.party": ("Personas: {count}", "People: {count}"),
    "req.kind.unspecified": ("Sin fecha ni número de personas", "No date or party size"),
    "req.ask_message": (
        "Escriba su mensaje para «{offer}» (máx. 500 caracteres):",
        "Write your message for «{offer}» (max. 500 characters):",
    ),
    "req.err.empty": ("El mensaje no puede estar vacío", "The message cannot be empty"),
    "req.err.too_long": (
        "El mensaje no puede superar los 500 caracteres",
        "The message cannot exceed 500 characters",
    ),
    "req.ask_share": (
        "¿Autoriza compartir su @usuario de Telegram con el prestador?",
        "Do you allow sharing your Telegram @username with the provider?",
    ),
    "req.btn.share_yes": ("Sí, compartir", "Yes, share"),
    "req.btn.share_no": ("No compartir", "Do not share"),
    "req.confirm": (
        "Su solicitud para «{offer}»:\n\n{message}\n\nCompartir @usuario: {share}\n\n¿Enviar?",
        "Your request for «{offer}»:\n\n{message}\n\nShare @username: {share}\n\nSend?",
    ),
    "req.yes": ("Sí", "Yes"),
    "req.no": ("No", "No"),
    "req.sent": (
        "Solicitud enviada. El prestador le responderá por este chat.",
        "Request sent. The provider will reply to you in this chat.",
    ),
    "req.list_title": (
        "Solicitudes ({filter}) – página {page}/{total_pages}:",
        "Requests ({filter}) – page {page}/{total_pages}:",
    ),
    "req.list_empty": ("No hay solicitudes.", "There are no requests."),
    "req.filter.all": ("Todas", "All"),
    "req.detail": (
        "Solicitud #{id} – {status}\nOferta: {offer}\nVisitante: {visitor}{username_line}\n"
        "Fecha: {date}\n\nMensaje:\n{message}{response_block}",
        "Request #{id} – {status}\nOffer: {offer}\nVisitor: {visitor}{username_line}\n"
        "Date: {date}\n\nMessage:\n{message}{response_block}",
    ),
    "req.detail_response": ("\n\nRespuesta:\n{response}", "\n\nReply:\n{response}"),
    "req.detail_username": ("\nUsuario: @{username}", "\nUsername: @{username}"),
    "req.btn.reply": ("Responder", "Reply"),
    "req.btn.close": ("Cerrar", "Close"),
    "req.ask_reply": (
        "Escriba su respuesta para el visitante:",
        "Write your reply to the visitor:",
    ),
    "req.reply_confirm": (
        "Respuesta a enviar:\n\n{text}\n\n¿Enviar?",
        "Reply to send:\n\n{text}\n\nSend?",
    ),
    "req.reply_sent": ("Respuesta enviada.", "Reply sent."),
    "req.reply_not_delivered": (
        "Respuesta guardada, pero no se pudo entregar al visitante.",
        "Reply saved, but it could not be delivered to the visitor.",
    ),
    "req.closed": ("Solicitud cerrada.", "Request closed."),
    "req.not_found": ("Solicitud no encontrada.", "Request not found."),
    "req.not_available": (
        "Esta oferta ya no admite solicitudes.",
        "This offer no longer accepts requests.",
    ),
    # ---------------------------------------------------------------- reportes y auditoría
    "report.title": ("Reporte de actividad", "Activity report"),
    "report.body": (
        "Ofertas totales: {total_offers}\nOfertas aprobadas: {approved_offers}\n"
        "Ofertas pendientes: {pending_offers}\nEdiciones pendientes: {pending_versions}\n"
        "Prestadores activos: {active_providers}\nEventos activos: {active_events}\n"
        "Solicitudes totales: {total_requests}",
        "Total offers: {total_offers}\nApproved offers: {approved_offers}\n"
        "Pending offers: {pending_offers}\nPending edits: {pending_versions}\n"
        "Active providers: {active_providers}\nActive events: {active_events}\n"
        "Total requests: {total_requests}",
    ),
    "report.by_municipality": ("Ofertas por municipio:", "Offers by municipality:"),
    "report.by_request_status": ("Solicitudes por estado:", "Requests by status:"),
    "audit.title": (
        "Últimos {count} eventos de auditoría (hora de Bogotá):",
        "Last {count} audit events (Bogotá time):",
    ),
    "audit.empty": ("No hay eventos de auditoría.", "There are no audit events."),
    "audit.line": (
        "{when} · {entity} #{entity_id}: {from_state} → {to_state} ({actor})",
        "{when} · {entity} #{entity_id}: {from_state} → {to_state} ({actor})",
    ),
    "audit.reason": ("   Motivo: {reason}", "   Reason: {reason}"),
}
