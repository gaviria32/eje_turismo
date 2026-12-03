/* Panel de Eje Turismo (Telegram Mini App). Solo lectura.
 * La identidad la prueba initData (firmado por Telegram) y la valida el servidor.
 * Todo texto que viene de la base de datos se inserta con textContent (nunca innerHTML). */
(function () {
  "use strict";

  var tg = window.Telegram && window.Telegram.WebApp;
  var root = document.getElementById("app");
  var channel = location.pathname.split("/").filter(Boolean)[1] || "visitor";
  var lang = (tg && tg.initDataUnsafe && tg.initDataUnsafe.user &&
    tg.initDataUnsafe.user.language_code === "en") ? "en" : "es";
  var charts = [];

  // ------------------------------------------------------------------ textos
  var T = {
    es: {
      loading: "Cargando…", error: "No se pudo cargar el panel",
      openFromTelegram: "Abre este panel desde el botón «Panel» del bot en Telegram.",
      needStart: "Primero abre el bot y envía /start.",
      retry: "Intenta cerrarlo y abrirlo de nuevo.",
      visitorTitle: "Mi actividad", visitorSub: "Tus solicitudes y lo que has explorado",
      providerTitle: "Mi panel", adminTitle: "Panel de administración",
      adminSub: "Resumen de todo el sistema",
      last30: "Últimos 30 días",
      kRequests: "Solicitudes enviadas", kAnswered: "Respondidas", kPending: "Esperando respuesta",
      kViewed: "Ofertas vistas",
      myRequests: "Mis solicitudes", recentlyViewed: "Vistas recientemente",
      catalog: "Ofertas disponibles por tipo", events: "Próximos eventos",
      noRequests: "Aún no has pedido información. Busca una oferta y pulsa «Solicitar información».",
      noViews: "Todavía no has abierto ninguna oferta.", noEvents: "No hay eventos próximos.",
      reply: "Respuesta", you: "Tú",
      kOffersPub: "Ofertas publicadas", kViews30: "Visitas (30 días)",
      kUnique: "Visitantes únicos", kReqTotal: "Solicitudes", kReqPending: "Sin responder",
      kRate: "Tasa de respuesta", kAvg: "Tiempo medio de respuesta",
      activity: "Actividad diaria", activityHint: "Visitas al detalle y solicitudes recibidas",
      views: "Visitas", requests: "Solicitudes", newOffers: "Ofertas nuevas",
      perOffer: "Visitas por oferta (30 días)", myOffers: "Mis ofertas",
      recentReq: "Últimos interesados", noOffers: "Aún no tienes ofertas. Crea una con /crear_oferta.",
      noRecent: "Todavía nadie ha pedido información.",
      colOffer: "Oferta", colStatus: "Estado", colViews: "Visitas", colReq: "Solic.",
      viaUsername: "compartió su usuario",
      unregistered: "Aún no estás registrado como prestador",
      unregisteredSub: "Regístrate con /registrar en este bot para tener tu panel.",
      notApproved: "Tu registro está en estado: ",
      notApprovedSub: "El panel se activa cuando un administrador apruebe tu registro.",
      aOffersPending: "Ofertas por revisar", aOffersPub: "Ofertas publicadas",
      aProvPending: "Prestadores por aprobar", aProvActive: "Prestadores activos",
      aReq: "Solicitudes", aViews: "Visitas (30 días)", aUnique: "Visitantes únicos (30 días)",
      aVisitors: "Usuarios visitantes",
      offersByType: "Ofertas por tipo", offersByStatus: "Ofertas por estado",
      offersByMun: "Ofertas publicadas por municipio", providersByStatus: "Prestadores por estado",
      requestsByStatus: "Solicitudes por estado", topOffers: "Ofertas más vistas (30 días)",
      audit: "Últimos cambios (auditoría)", noData: "Sin datos todavía.",
      hours: "h", updated: "Actualizado",
      tabHome: "Inicio", tabRequests: "Solicitudes", tabExplore: "Explorar",
      reserve: "Interés en reservar", people: "personas",
      tabOffers: "Ofertas", tabLeads: "Interesados", tabUsers: "Usuarios", tabAudit: "Auditoría",
      myRequestsSub: "Lo que has preguntado y lo que te respondieron",
      exploreSub: "Lo que has visto y lo que hay disponible",
      leadsSub: "Visitantes que pidieron información", publishedOf: "publicadas de",
      usersSub: "Prestadores, visitantes y solicitudes", auditSub: "Últimos 10 cambios registrados",
      types: { alojamiento: "Alojamiento", restaurante: "Restaurante", atractivo: "Atractivo",
        ruta: "Ruta", evento: "Evento" },
      statuses: { pendiente: "Pendiente", aprobada: "Aprobada", rechazada: "Rechazada",
        suspendida: "Suspendida", desactivada: "Desactivada", aprobado: "Aprobado",
        rechazado: "Rechazado", suspendido: "Suspendido", nueva: "Nueva",
        respondida: "Respondida", cerrada: "Cerrada", activa: "Activa", inactiva: "Inactiva",
        activo: "Activo", inactivo: "Inactivo", reemplazada: "Reemplazada" },
      actors: { admin: "Admin", prestador: "Prestador", visitante: "Visitante", sistema: "Sistema" },
      entities: { offer: "Oferta", offer_version: "Versión", provider: "Prestador",
        request: "Solicitud", municipality: "Municipio", category: "Categoría", user: "Usuario" }
    },
    en: {
      loading: "Loading…", error: "The panel could not be loaded",
      openFromTelegram: "Open this panel from the bot's «Panel» button in Telegram.",
      needStart: "First open the bot and send /start.",
      retry: "Try closing and opening it again.",
      visitorTitle: "My activity", visitorSub: "Your requests and what you have explored",
      providerTitle: "My dashboard", adminTitle: "Admin dashboard",
      adminSub: "Overview of the whole system",
      last30: "Last 30 days",
      kRequests: "Requests sent", kAnswered: "Answered", kPending: "Awaiting reply",
      kViewed: "Offers viewed",
      myRequests: "My requests", recentlyViewed: "Recently viewed",
      catalog: "Available offers by type", events: "Upcoming events",
      noRequests: "You have not asked for information yet. Find an offer and tap «Request info».",
      noViews: "You have not opened any offer yet.", noEvents: "No upcoming events.",
      reply: "Reply", you: "You",
      kOffersPub: "Published offers", kViews30: "Views (30 days)",
      kUnique: "Unique visitors", kReqTotal: "Requests", kReqPending: "Unanswered",
      kRate: "Response rate", kAvg: "Average response time",
      activity: "Daily activity", activityHint: "Detail views and requests received",
      views: "Views", requests: "Requests", newOffers: "New offers",
      perOffer: "Views per offer (30 days)", myOffers: "My offers",
      recentReq: "Latest interested visitors", noOffers: "You have no offers yet. Create one with /crear_oferta.",
      noRecent: "Nobody has asked for information yet.",
      colOffer: "Offer", colStatus: "Status", colViews: "Views", colReq: "Req.",
      viaUsername: "shared their username",
      unregistered: "You are not registered as a provider yet",
      unregisteredSub: "Register with /registrar in this bot to get your dashboard.",
      notApproved: "Your registration status is: ",
      notApprovedSub: "The dashboard is enabled once an administrator approves you.",
      aOffersPending: "Offers to review", aOffersPub: "Published offers",
      aProvPending: "Providers to approve", aProvActive: "Active providers",
      aReq: "Requests", aViews: "Views (30 days)", aUnique: "Unique visitors (30 days)",
      aVisitors: "Visitor users",
      offersByType: "Offers by type", offersByStatus: "Offers by status",
      offersByMun: "Published offers by municipality", providersByStatus: "Providers by status",
      requestsByStatus: "Requests by status", topOffers: "Most viewed offers (30 days)",
      audit: "Latest changes (audit)", noData: "No data yet.",
      hours: "h", updated: "Updated",
      tabHome: "Home", tabRequests: "Requests", tabExplore: "Explore",
      reserve: "Booking interest", people: "people",
      tabOffers: "Offers", tabLeads: "Leads", tabUsers: "Users", tabAudit: "Audit",
      myRequestsSub: "What you asked and the replies you got",
      exploreSub: "What you have seen and what is available",
      leadsSub: "Visitors who asked for information", publishedOf: "published of",
      usersSub: "Providers, visitors and requests", auditSub: "Last 10 recorded changes",
      types: { alojamiento: "Lodging", restaurante: "Restaurant", atractivo: "Attraction",
        ruta: "Route", evento: "Event" },
      statuses: { pendiente: "Pending", aprobada: "Approved", rechazada: "Rejected",
        suspendida: "Suspended", desactivada: "Deactivated", aprobado: "Approved",
        rechazado: "Rejected", suspendido: "Suspended", nueva: "New", respondida: "Answered",
        cerrada: "Closed", activa: "Active", inactiva: "Inactive", activo: "Active",
        inactivo: "Inactive", reemplazada: "Replaced" },
      actors: { admin: "Admin", prestador: "Provider", visitante: "Visitor", sistema: "System" },
      entities: { offer: "Offer", offer_version: "Version", provider: "Provider",
        request: "Request", municipality: "Municipality", category: "Category", user: "User" }
    }
  };
  function t(key) { return (T[lang] && T[lang][key]) || T.es[key] || key; }
  function typeName(v) { return t("types")[v] || v; }
  function statusName(v) { return t("statuses")[v] || v || "—"; }

  // ------------------------------------------------------------------ tema
  function applyTheme() {
    var dark = tg ? tg.colorScheme === "dark"
      : window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.classList.toggle("dark", !!dark);
  }
  function cssVar(name) {
    return getComputedStyle(root).getPropertyValue(name).trim();
  }

  // ------------------------------------------------------------------ DOM
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function section(title, hint) {
    var box = el("section", "section");
    if (title) box.appendChild(el("h2", null, title));
    if (hint) box.appendChild(el("p", "hint", hint));
    return box;
  }
  function empty(text) { return el("p", "empty", text); }
  function fmtDate(iso, withTime) {
    if (!iso) return "—";
    var d = new Date(iso.length <= 10 ? iso + "T12:00:00" : iso);
    var opts = withTime
      ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
      : { day: "numeric", month: "short" };
    return d.toLocaleString(lang === "en" ? "en-US" : "es-CO", opts);
  }
  function fmtNum(v) {
    return (v === null || v === undefined) ? "—"
      : Number(v).toLocaleString(lang === "en" ? "en-US" : "es-CO");
  }
  function badge(status) {
    var tone = {
      aprobada: "good", aprobado: "good", respondida: "good", activa: "good", activo: "good",
      pendiente: "warning", nueva: "warning",
      rechazada: "critical", rechazado: "critical", suspendida: "critical", suspendido: "critical"
    }[status] || "";
    return el("span", "badge " + tone, statusName(status));
  }
  function kpis(items) {
    var grid = el("div", "kpis");
    items.forEach(function (item) {
      var card = el("div", "kpi" + (item.highlight ? " highlight" : ""));
      card.appendChild(el("div", "value", item.value));
      card.appendChild(el("div", "label", item.label));
      grid.appendChild(card);
    });
    return grid;
  }
  function header(title, sub) {
    var head = el("header", "page-head");
    head.appendChild(el("h1", null, title));
    if (sub) head.appendChild(el("p", null, sub));
    return head;
  }
  function showState(title, text, spinner) {
    root.textContent = "";
    root.classList.remove("has-tabbar");
    var box = el("div", "state");
    if (spinner) box.appendChild(el("div", "spinner"));
    if (title) box.appendChild(el("h2", null, title));
    if (text) box.appendChild(el("p", null, text));
    root.appendChild(box);
  }

  // ------------------------------------------------------------------ gráficas
  function baseOptions(extra) {
    var text = cssVar("--text-secondary");
    var grid = cssVar("--grid");
    var opts = {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false, labels: { color: text, boxWidth: 12, boxHeight: 2, usePointStyle: false } },
        tooltip: { padding: 10, cornerRadius: 8, displayColors: true, boxPadding: 4 }
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: text, maxRotation: 0, autoSkip: true, maxTicksLimit: 6 }, border: { color: grid } },
        y: { beginAtZero: true, grid: { color: grid }, border: { display: false },
          ticks: { color: text, precision: 0, maxTicksLimit: 5 } }
      }
    };
    return Object.assign(opts, extra || {});
  }
  // Sin la librería de gráficas (CDN caído o sin red) se muestran los datos como lista.
  function fallbackList(parent, rows) {
    var list = el("ul", "list");
    rows.forEach(function (r) {
      var li = el("li");
      var row = el("div", "row");
      row.appendChild(el("span", "title", r[0]));
      row.appendChild(el("span", "meta", r[1]));
      li.appendChild(row);
      list.appendChild(li);
    });
    parent.appendChild(list);
  }
  function lineChart(parent, labels, series) {
    if (typeof Chart === "undefined") {
      fallbackList(parent, series.map(function (s) {
        var total = s.data.reduce(function (a, b) { return a + b; }, 0);
        return [s.label, fmtNum(total) + " · " + t("last30")];
      }));
      return;
    }
    var box = el("div", "chart-box");
    var canvas = el("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", series.map(function (s) { return s.label; }).join(", "));
    box.appendChild(canvas);
    parent.appendChild(box);
    var opts = baseOptions();
    opts.plugins.legend.display = series.length > 1;
    opts.plugins.legend.position = "top";
    opts.plugins.legend.align = "start";
    charts.push(new Chart(canvas, {
      type: "line",
      data: {
        labels: labels.map(function (d) { return fmtDate(d); }),
        datasets: series.map(function (s) {
          var color = cssVar(s.color);
          return {
            label: s.label, data: s.data, borderColor: color, backgroundColor: color,
            borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0
          };
        })
      },
      options: opts
    }));
  }
  function barChart(parent, entries, labelFn, short) {
    if (typeof Chart === "undefined") {
      fallbackList(parent, entries.map(function (e) { return [labelFn(e[0]), fmtNum(e[1])]; }));
      return;
    }
    var box = el("div", "chart-box" + (short ? " short" : ""));
    var height = Math.max(short ? 120 : 160, entries.length * 34 + 30);
    box.style.height = height + "px";
    var canvas = el("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", entries.map(function (e) {
      return labelFn(e[0]) + ": " + e[1];
    }).join(", "));
    box.appendChild(canvas);
    parent.appendChild(box);
    var opts = baseOptions({ indexAxis: "y" });
    opts.interaction = { mode: "nearest", axis: "y", intersect: false };
    opts.scales.x.grid = { color: cssVar("--grid") };
    opts.scales.x.ticks.precision = 0;
    opts.scales.y.grid = { display: false };
    opts.scales.y.beginAtZero = undefined;
    opts.scales.x.beginAtZero = true;
    var color = cssVar("--series-1");
    charts.push(new Chart(canvas, {
      type: "bar",
      data: {
        labels: entries.map(function (e) { return labelFn(e[0]); }),
        datasets: [{
          data: entries.map(function (e) { return e[1]; }), backgroundColor: color,
          borderRadius: 4, borderSkipped: "start", barPercentage: 0.7, categoryPercentage: 0.9,
          maxBarThickness: 22
        }]
      },
      options: opts
    }));
  }
  function sortedEntries(obj) {
    return Object.keys(obj || {}).map(function (k) { return [k, obj[k]]; })
      .filter(function (e) { return e[1] > 0; })
      .sort(function (a, b) { return b[1] - a[1]; });
  }
  function barSection(title, obj, labelFn) {
    var box = section(title);
    var entries = sortedEntries(obj);
    if (!entries.length) box.appendChild(empty(t("noData")));
    else barChart(box, entries, labelFn, true);
    return box;
  }

  // ------------------------------------------------------------------ iconos (trazos 24x24)
  var ICONS = {
    home: "M3 11 12 4l9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    chat: "M4 5h16v11H9l-5 4z",
    search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M20 20l-4.2-4.2",
    tag: "M3 12V4h8l10 10-8 8z M7.5 7.5h.01",
    users: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M2 21a7 7 0 0 1 14 0 M16 3.5a4 4 0 0 1 0 7.5 M22 21a6 6 0 0 0-4-5.6",
    clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 7v5l3 2"
  };
  function icon(name) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    var path = document.createElementNS(ns, "path");
    path.setAttribute("d", ICONS[name]);
    svg.appendChild(path);
    return svg;
  }

  // ------------------------------------------------------------------ bloques reutilizables
  function requestsList(items, emptyText, forProvider) {
    if (!items.length) return empty(emptyText);
    var list = el("ul", "list");
    items.forEach(function (r) {
      var li = el("li");
      var row = el("div", "row");
      var title = forProvider ? r.visitor + (r.username ? " · @" + r.username : "") : r.offer;
      row.appendChild(el("span", "title", title));
      row.appendChild(badge(r.status));
      li.appendChild(row);
      li.appendChild(el("div", "meta",
        (forProvider ? r.offer + " · " : "") + fmtDate(r.created_at, true)));
      if (r.request_type === "reserva") {
        var parts = [t("reserve")];
        if (r.reservation_date) parts.push(fmtDate(r.reservation_date));
        if (r.party_size) parts.push(r.party_size + " " + t("people"));
        li.appendChild(el("div", "reserve-line", "🗓 " + parts.join(" · ")));
      }
      li.appendChild(el("div", "quote", r.message));
      if (r.response) {
        li.appendChild(el("div", "quote reply", t("reply") + ": " + r.response));
      }
      list.appendChild(li);
    });
    return list;
  }
  function simpleTable(columns, rows) {
    var wrap = el("div", "table-wrap");
    var table = el("table");
    var head = el("tr");
    columns.forEach(function (c) { head.appendChild(el("th", c[1], c[0])); });
    var thead = el("thead"); thead.appendChild(head); table.appendChild(thead);
    var tbody = el("tbody");
    rows.forEach(function (cells) {
      var tr = el("tr");
      cells.forEach(function (cell, i) {
        var td = el("td", columns[i][1]);
        if (cell instanceof Node) td.appendChild(cell); else td.textContent = cell;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody); wrap.appendChild(table);
    return wrap;
  }
  function withChild(box, child) { box.appendChild(child); return box; }

  // ------------------------------------------------------------------ pestañas por rol
  function visitorTabs(d) {
    return [
      { id: "home", icon: "home", label: t("tabHome"), build: function (v) {
        v.appendChild(header(t("visitorTitle"), t("visitorSub")));
        v.appendChild(kpis([
          { value: fmtNum(d.kpis.requests_total), label: t("kRequests"), highlight: true },
          { value: fmtNum(d.kpis.requests_answered), label: t("kAnswered") },
          { value: fmtNum(d.kpis.requests_pending), label: t("kPending") },
          { value: fmtNum(d.kpis.offers_viewed), label: t("kViewed") }
        ]));
        var ev = section(t("events"));
        if (!d.upcoming_events.length) ev.appendChild(empty(t("noEvents")));
        else {
          var list = el("ul", "list");
          d.upcoming_events.forEach(function (e) {
            var li = el("li");
            li.appendChild(el("div", "title", e.offer));
            li.appendChild(el("div", "meta",
              fmtDate(e.start_date) + " – " + fmtDate(e.end_date) + " · " + (e.municipality || "")));
            list.appendChild(li);
          });
          ev.appendChild(list);
        }
        v.appendChild(ev);
      } },
      { id: "requests", icon: "chat", label: t("tabRequests"), build: function (v) {
        v.appendChild(header(t("myRequests"), t("myRequestsSub")));
        v.appendChild(withChild(section(null),
          requestsList(d.requests, t("noRequests"), false)));
      } },
      { id: "explore", icon: "search", label: t("tabExplore"), build: function (v) {
        v.appendChild(header(t("tabExplore"), t("exploreSub")));
        var viewBox = section(t("recentlyViewed"));
        if (!d.recently_viewed.length) viewBox.appendChild(empty(t("noViews")));
        else {
          var list = el("ul", "list");
          d.recently_viewed.forEach(function (item) {
            var li = el("li");
            var row = el("div", "row");
            row.appendChild(el("span", "title", item.offer));
            row.appendChild(el("span", "meta", fmtDate(item.viewed_at, true)));
            li.appendChild(row);
            list.appendChild(li);
          });
          viewBox.appendChild(list);
        }
        v.appendChild(viewBox);
        v.appendChild(barSection(t("catalog"), d.catalog_by_type, typeName));
      } }
    ];
  }

  function providerTabs(d) {
    var k = d.kpis;
    return [
      { id: "home", icon: "home", label: t("tabHome"), build: function (v) {
        v.appendChild(header(t("providerTitle"), d.company));
        v.appendChild(kpis([
          { value: fmtNum(k.views_30d), label: t("kViews30"), highlight: true },
          { value: fmtNum(k.unique_visitors_30d), label: t("kUnique") },
          { value: fmtNum(k.requests_total), label: t("kReqTotal") },
          { value: fmtNum(k.requests_pending), label: t("kReqPending") },
          { value: k.response_rate === null ? "—" : k.response_rate + "%", label: t("kRate") },
          { value: k.avg_response_hours === null ? "—" : k.avg_response_hours + " " + t("hours"), label: t("kAvg") }
        ]));
        var act = section(t("activity"), t("activityHint") + " · " + t("last30"));
        lineChart(act, d.daily.labels, [
          { label: t("views"), data: d.daily.views, color: "--series-1" },
          { label: t("requests"), data: d.daily.requests, color: "--series-2" }
        ]);
        v.appendChild(act);
      } },
      { id: "offers", icon: "tag", label: t("tabOffers"), build: function (v) {
        v.appendChild(header(t("myOffers"),
          fmtNum(k.offers_published) + " " + t("publishedOf") + " " + fmtNum(k.offers_total)));
        var perOffer = {};
        d.offers.forEach(function (o) { perOffer[o.name] = o.views_30d; });
        v.appendChild(barSection(t("perOffer"), perOffer, function (n) { return n; }));
        var box = section(t("myOffers"));
        if (!d.offers.length) box.appendChild(empty(t("noOffers")));
        else {
          box.appendChild(simpleTable(
            [[t("colOffer"), ""], [t("colStatus"), ""], [t("colViews"), "num"], [t("colReq"), "num"]],
            d.offers.map(function (o) {
              var name = el("div");
              name.appendChild(el("div", "title", o.name));
              name.appendChild(el("div", "meta", typeName(o.type)));
              return [name, badge(o.status), fmtNum(o.views_total), fmtNum(o.requests)];
            })));
        }
        v.appendChild(box);
      } },
      { id: "leads", icon: "chat", label: t("tabLeads"), badge: k.requests_pending, build: function (v) {
        v.appendChild(header(t("recentReq"), t("leadsSub")));
        v.appendChild(withChild(section(null),
          requestsList(d.recent_requests, t("noRecent"), true)));
      } }
    ];
  }

  function adminTabs(d) {
    var k = d.kpis;
    return [
      { id: "home", icon: "home", label: t("tabHome"), build: function (v) {
        v.appendChild(header(t("adminTitle"), t("adminSub")));
        v.appendChild(kpis([
          { value: fmtNum(k.offers_pending), label: t("aOffersPending"), highlight: true },
          { value: fmtNum(k.providers_pending), label: t("aProvPending"), highlight: true },
          { value: fmtNum(k.views_30d), label: t("aViews") },
          { value: fmtNum(k.requests_total), label: t("aReq") }
        ]));
        var act = section(t("activity"), t("last30"));
        lineChart(act, d.daily.labels, [
          { label: t("views"), data: d.daily.views, color: "--series-1" },
          { label: t("requests"), data: d.daily.requests, color: "--series-2" },
          { label: t("newOffers"), data: d.daily.offers, color: "--series-3" }
        ]);
        v.appendChild(act);
      } },
      { id: "offers", icon: "tag", label: t("tabOffers"), badge: k.offers_pending, build: function (v) {
        v.appendChild(header(t("tabOffers"),
          fmtNum(k.offers_published) + " " + t("aOffersPub").toLowerCase()));
        var top = section(t("topOffers"));
        if (!d.top_offers.length) top.appendChild(empty(t("noData")));
        else {
          top.appendChild(simpleTable(
            [[t("colOffer"), ""], [t("colViews"), "num"], [t("colReq"), "num"]],
            d.top_offers.map(function (o) {
              return [o.name, fmtNum(o.views), fmtNum(o.requests)];
            })));
        }
        v.appendChild(top);
        v.appendChild(barSection(t("offersByStatus"), d.offers_by_status, statusName));
        v.appendChild(barSection(t("offersByType"), d.offers_by_type, typeName));
        v.appendChild(barSection(t("offersByMun"), d.offers_by_municipality, function (n) { return n; }));
      } },
      { id: "users", icon: "users", label: t("tabUsers"), badge: k.providers_pending, build: function (v) {
        v.appendChild(header(t("tabUsers"), t("usersSub")));
        v.appendChild(kpis([
          { value: fmtNum(k.providers_active), label: t("aProvActive") },
          { value: fmtNum(k.providers_pending), label: t("aProvPending"), highlight: true },
          { value: fmtNum(k.visitors_total), label: t("aVisitors") },
          { value: fmtNum(k.unique_visitors_30d), label: t("aUnique") }
        ]));
        v.appendChild(barSection(t("providersByStatus"), d.providers_by_status, statusName));
        v.appendChild(barSection(t("requestsByStatus"), d.requests_by_status, statusName));
      } },
      { id: "audit", icon: "clock", label: t("tabAudit"), build: function (v) {
        v.appendChild(header(t("audit"), t("auditSub")));
        var box = section(null);
        if (!d.audit.length) box.appendChild(empty(t("noData")));
        else {
          var list = el("ul", "list");
          d.audit.forEach(function (a) {
            var li = el("li");
            var row = el("div", "row");
            row.appendChild(el("span", "title",
              (t("entities")[a.entity] || a.entity) + " #" + a.entity_id));
            row.appendChild(el("span", "meta", fmtDate(a.at, true)));
            li.appendChild(row);
            li.appendChild(el("div", "meta",
              (a.from ? statusName(a.from) + " → " : "") + statusName(a.to) + " · " +
              (t("actors")[a.actor] || a.actor)));
            list.appendChild(li);
          });
          box.appendChild(list);
        }
        v.appendChild(box);
      } }
    ];
  }

  // ------------------------------------------------------------------ navegación
  var app = { tabs: [], active: null, view: null, nav: null, updatedAt: null };
  var STORAGE_KEY = "ejeturismo.tab." + channel;

  function savedTab() {
    try { return window.sessionStorage.getItem(STORAGE_KEY); } catch (e) { return null; }
  }
  function saveTab(id) {
    try { window.sessionStorage.setItem(STORAGE_KEY, id); } catch (e) { /* sin almacenamiento */ }
  }

  function showTab(id, userInitiated) {
    var tab = app.tabs.filter(function (x) { return x.id === id; })[0] || app.tabs[0];
    if (userInitiated && app.active === tab.id) { window.scrollTo(0, 0); return; }
    charts.forEach(function (c) { c.destroy(); });
    charts = [];
    app.active = tab.id;
    app.view.textContent = "";
    tab.build(app.view);
    app.view.appendChild(el("p", "footer-note", t("updated") + " " + app.updatedAt));
    Array.prototype.forEach.call(app.nav.children, function (btn) {
      var on = btn.getAttribute("data-tab") === tab.id;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    window.scrollTo(0, 0);
    saveTab(tab.id);
    if (userInitiated && tg && tg.HapticFeedback) tg.HapticFeedback.selectionChanged();
  }

  function buildShell(tabs) {
    app.tabs = tabs;
    root.textContent = "";
    root.classList.add("has-tabbar");
    app.view = el("div", "view");
    app.view.setAttribute("role", "tabpanel");
    app.nav = el("nav", "tabbar");
    app.nav.setAttribute("role", "tablist");
    app.nav.style.gridTemplateColumns = "repeat(" + tabs.length + ", 1fr)";
    tabs.forEach(function (tab) {
      var btn = el("button", "tab");
      btn.type = "button";
      btn.setAttribute("role", "tab");
      btn.setAttribute("data-tab", tab.id);
      var ic = el("span", "tab-icon");
      ic.appendChild(icon(tab.icon));
      if (tab.badge) ic.appendChild(el("span", "tab-badge", tab.badge > 99 ? "99+" : tab.badge));
      btn.appendChild(ic);
      btn.appendChild(el("span", "tab-label", tab.label));
      btn.addEventListener("click", function () { showTab(tab.id, true); });
      app.nav.appendChild(btn);
    });
    root.appendChild(app.view);
    root.appendChild(app.nav);
  }

  // ------------------------------------------------------------------ carga
  function render(d) {
    if (d.language === "en" || d.language === "es") lang = d.language;
    charts.forEach(function (c) { c.destroy(); });
    charts = [];
    root.classList.remove("has-tabbar");
    var tabs = null;
    if (d.kind === "visitor") tabs = visitorTabs(d);
    else if (d.kind === "provider") tabs = providerTabs(d);
    else if (d.kind === "admin") tabs = adminTabs(d);
    else if (d.kind === "provider_not_approved") {
      showState(t("notApproved") + statusName(d.provider_status), t("notApprovedSub"));
      return;
    } else {
      showState(t("unregistered"), t("unregisteredSub"));
      return;
    }
    app.updatedAt = new Date().toLocaleTimeString(lang === "en" ? "en-US" : "es-CO",
      { hour: "2-digit", minute: "2-digit" });
    buildShell(tabs);
    showTab(app.active || savedTab() || tabs[0].id, false);
  }

  function load() {
    applyTheme();
    showState(null, t("loading"), true);
    if (!tg || !tg.initData) {
      showState(t("error"), t("openFromTelegram"));
      return;
    }
    fetch("/miniapp/api/" + encodeURIComponent(channel) + "/dashboard", {
      headers: { "X-Telegram-Init-Data": tg.initData, "ngrok-skip-browser-warning": "1" },
      cache: "no-store"
    }).then(function (res) {
      if (res.status === 403) throw new Error("start");
      if (!res.ok) throw new Error("http");
      return res.json();
    }).then(render).catch(function (err) {
      showState(t("error"), err.message === "start" ? t("needStart") : t("retry"));
    });
  }

  if (tg) {
    tg.ready();
    tg.expand();
    if (tg.onEvent) tg.onEvent("themeChanged", function () { applyTheme(); load(); });
  }
  load();
})();
