// Funciones compartidas por Arriendos y Autos (sin frameworks).
// - cargar(): descarga con reintentos y copia de respaldo en el navegador
// - Guardados: avisos guardados por la persona (en su navegador)
// - Busquedas: búsquedas guardadas y recientes, con "nuevos desde tu última visita"
// - medir(): métricas de uso opcionales y anónimas (apagadas si no se configura GoatCounter)
// Todo lo personal queda en el navegador de cada persona: no hay cuentas ni servidor.
"use strict";

window.Comun = (() => {
  // ---------------------------------------------------------------- secciones del sitio
  // Una sola lista para la pantalla inicial y el menú de cada sección. Para sumar una
  // sección nueva: agrégala aquí (estado "pronto" la muestra como Próximamente) y, cuando
  // tenga datos, cambia a "activa" con su carpeta y su meta.json.
  const RAIZ = new URL(".", document.currentScript?.src || location.href);
  const SECCIONES = [
    { id: "arriendos", titulo: "Arriendos Santiago", corto: "Arriendos", estado: "activa", href: "arriendos/",
      meta: "data/meta.json", unidad: ["aviso", "avisos"], icono: "casa",
      desc: "Departamentos en el Gran Santiago, con distancia al metro, gastos comunes y equipamiento." },
    { id: "autos", titulo: "Autos", corto: "Autos", estado: "activa", href: "autos/",
      meta: "autos/data/meta.json", unidad: ["aviso", "avisos"], icono: "auto",
      desc: "Nuevos, seminuevos y usados de portales y automotoras, con precio de referencia y costo de transferencia." },
    { id: "venta", titulo: "Venta de viviendas", corto: "Venta", estado: "pronto", href: "venta/", icono: "llave",
      desc: "Casas y departamentos en venta en la Región Metropolitana y la V Región, en UF y en pesos." },
    { id: "terrenos", titulo: "Terrenos", corto: "Terrenos", estado: "pronto", href: "terrenos/", icono: "terreno",
      desc: "Sitios, parcelas y lotes en venta en la Región Metropolitana y la V Región, con precio por m²." },
    { id: "arriendos_v", titulo: "Arriendos V Región", corto: "V Región", estado: "pronto", href: "arriendos-v/", icono: "ola",
      desc: "Piezas, departamentos y casas en Valparaíso, Viña del Mar, Quilpué, Villa Alemana y alrededores." },
    { id: "vacaciones", titulo: "Vacaciones", corto: "Vacaciones", estado: "pronto", href: "vacaciones/", icono: "sol",
      desc: "Cabañas, casas y departamentos por temporada en el litoral central: de Concón a Pichilemu." },
    { id: "bicicletas", titulo: "Bicicletas", corto: "Bicicletas", estado: "pronto", href: "bicicletas/", icono: "bici",
      desc: "Bicicletas nuevas y usadas (ruta, montaña, urbanas y eléctricas) en la Región Metropolitana y la V Región." },
  ];
  const ICONOS = {
    casa: '<path d="M8 23V14l8-6 8 6v9h-5v-6h-6v6z" fill="#fff"/>',
    auto: '<path d="M6 20v-4l3-5h12l4 5h1v4z" fill="#fff"/><circle cx="11" cy="21" r="3" fill="#E45B3B" stroke="#172A46" stroke-width="2"/><circle cx="21" cy="21" r="3" fill="#E45B3B" stroke="#172A46" stroke-width="2"/>',
    llave: '<path d="M7 24V13l9-6 9 6v11z" fill="#fff"/><path d="M13 24v-7h6v7" fill="#172A46"/>',
    terreno: '<path d="M5 23l7-9 5 6 3-4 7 7z" fill="#fff"/>',
    ola: '<path d="M5 17c3 0 3-2 5.5-2s2.5 2 5.5 2 3-2 5.5-2S24 17 27 17M5 23c3 0 3-2 5.5-2s2.5 2 5.5 2 3-2 5.5-2S24 23 27 23" stroke="#fff" stroke-width="2.4" fill="none"/><path d="M11 11a5 5 0 0 1 10 0z" fill="#fff"/>',
    bici: '<circle cx="9.5" cy="20" r="4.5" stroke="#fff" stroke-width="2.2" fill="none"/><circle cx="22.5" cy="20" r="4.5" stroke="#fff" stroke-width="2.2" fill="none"/><path d="M9.5 20l4-8h7l2 8M13.5 12l3 8h-7M12 10h4" stroke="#fff" stroke-width="2" fill="none" stroke-linejoin="round"/>',
    sol: '<path d="M6 24h20M9 24l7-12 7 12" stroke="#fff" stroke-width="2.4" fill="none"/><circle cx="23" cy="9" r="2.5" fill="#fff"/>',
  };
  const icono = (id, size = 30) => `<svg class="logo" viewBox="0 0 32 32" width="${size}" height="${size}" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#172A46"/>${ICONOS[id] || ""}</svg>`;
  const url = (rel) => new URL(rel, RAIZ).href;

  /** Rellena el menú .sections con Inicio y las secciones activas; recuerda la sección visitada. */
  function menuSecciones(actual) {
    const nav = document.querySelector(".sections");
    if (actual) store.set("ultima-seccion", actual);
    if (!nav) return;
    nav.innerHTML = `<a href="${url("./")}" class="home" title="Todas las secciones"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z"/></svg><span class="sr-only">Todas las secciones</span></a>`
      + SECCIONES.filter((s) => s.estado === "activa").map((s) => `<a href="${url(s.href)}"${s.id === actual ? ' aria-current="page"' : ""}>${s.corto}</a>`).join("");
  }

  // ---------------------------------------------------------------- almacenamiento seguro
  // localStorage puede no existir o fallar (modo privado, cuota llena): nunca debe romper la página
  const store = {
    get(k, def) { try { const v = localStorage.getItem(k); return v == null ? def : JSON.parse(v); } catch { return def; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } },
  };

  // ---------------------------------------------------------------- carga robusta
  const CACHE = "buscador-datos-v1";
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  /**
   * Descarga un JSON con reintentos (1 s, 3 s, 6 s). Si todo falla, usa la última copia
   * buena guardada en el navegador. Devuelve {data, desdeRespaldo, fechaRespaldo}.
   * onIntento(n, total) permite mostrar "Reintentando…".
   */
  async function cargar(url, { intentos = 4, onIntento } = {}) {
    let ultimoError;
    for (let i = 0; i < intentos; i++) {
      if (i) { onIntento?.(i + 1, intentos); await wait([0, 1000, 3000, 6000][i] || 6000); }
      try {
        const r = await fetch(url, { cache: "no-cache" });
        if (r.status === 404) { const e = new Error("no existe"); e.status = 404; throw e; }   // no tiene sentido reintentar
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const copia = r.clone();
        const data = await r.json();
        guardarRespaldo(url, copia);
        return { data, desdeRespaldo: false };
      } catch (e) { ultimoError = e; if (e.status === 404) throw e; }
    }
    try {   // respaldo: la última versión que sí cargó en este navegador
      const c = await caches.open(CACHE);
      const r = await c.match(url);
      if (r) return { data: await r.json(), desdeRespaldo: true, fechaRespaldo: r.headers.get("x-guardado") };
    } catch { /* sin Cache Storage */ }
    medir("error-carga", url);
    throw ultimoError || new Error("sin conexión");
  }

  async function guardarRespaldo(url, resp) {
    try {
      const body = await resp.blob();
      const c = await caches.open(CACHE);
      await c.put(url, new Response(body, { headers: { "content-type": "application/json", "x-guardado": new Date().toISOString() } }));
    } catch { /* el respaldo es opcional */ }
  }

  // ---------------------------------------------------------------- guardados
  /** Avisos guardados: {url: {t: título, p: precio, f: fecha}}. ns separa arriendos de autos. */
  function Guardados(ns) {
    const KEY = `fav:${ns}`;
    let favs = store.get(KEY, {});
    const listeners = [];
    return {
      has: (url) => url in favs,
      count: () => Object.keys(favs).length,
      urls: () => Object.keys(favs),
      info: (url) => favs[url],
      toggle(url, d) {
        if (url in favs) delete favs[url];
        else favs[url] = { t: d.title, p: d.price_clp, f: new Date().toISOString().slice(0, 10) };
        store.set(KEY, favs);
        medir(url in favs ? "guardar" : "quitar-guardado", ns);
        listeners.forEach((fn) => fn());
        return url in favs;
      },
      onChange: (fn) => listeners.push(fn),
    };
  }

  // ---------------------------------------------------------------- búsquedas
  /** Búsquedas guardadas (con nombre) y recientes (automáticas), guardadas como el hash de la URL. */
  function Busquedas(ns) {
    const KS = `busq:${ns}`, KR = `recientes:${ns}`;
    return {
      guardadas: () => store.get(KS, []),
      recientes: () => store.get(KR, []),
      guardar(nombre, hash, total) {
        const l = store.get(KS, []).filter((b) => b.hash !== hash);
        l.unshift({ nombre, hash, total, creada: hoy(), vista: hoy() });
        store.set(KS, l.slice(0, 20));
        medir("guardar-busqueda", ns);
      },
      quitar(hash) { store.set(KS, store.get(KS, []).filter((b) => b.hash !== hash)); },
      /** Marca la búsqueda como vista hoy y devuelve la fecha de la visita anterior. */
      visitar(hash) {
        const l = store.get(KS, []);
        const b = l.find((x) => x.hash === hash);
        if (!b) return null;
        const antes = b.vista;
        b.vista = hoy();
        store.set(KS, l);
        return antes;
      },
      reciente(hash, etiqueta, total) {
        if (!hash || !etiqueta) return;
        const l = store.get(KR, []).filter((b) => b.hash !== hash);
        l.unshift({ hash, etiqueta, total, fecha: hoy() });
        store.set(KR, l.slice(0, 8));
      },
    };
  }
  const hoy = () => new Date().toISOString().slice(0, 10);

  /** Fecha de la visita anterior a hoy (para "nuevos desde tu última visita"); null la primera vez. */
  function ultimaVisita(ns) {
    const ultima = store.get(`visita:${ns}`, null);
    if (ultima && ultima !== hoy()) store.set(`visita-previa:${ns}`, ultima);
    store.set(`visita:${ns}`, hoy());
    return store.get(`visita-previa:${ns}`, null);
  }

  // ---------------------------------------------------------------- filtros rápidos
  /**
   * Dibuja chips de acceso rápido. Cada uno: {id, label, activo(): bool, alternar(): void}.
   * Los chips solo cambian controles que ya existen en el panel de filtros.
   */
  function chipsRapidos(contenedor, chips, alCambiar) {
    contenedor.innerHTML = chips.map((c) =>
      `<button type="button" class="quick" data-q="${c.id}" aria-pressed="false">${c.label}</button>`).join("");
    contenedor.addEventListener("click", (e) => {
      const b = e.target.closest("[data-q]"); if (!b) return;
      const c = chips.find((x) => x.id === b.dataset.q);
      c.alternar();
      medir("chip-rapido", c.id);
      alCambiar();
    });
    return () => chips.forEach((c) => {
      const b = contenedor.querySelector(`[data-q="${c.id}"]`);
      if (b) b.setAttribute("aria-pressed", String(!!c.activo()));
    });
  }

  // ---------------------------------------------------------------- diálogo de búsquedas
  const escHtml = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const fecha = (iso) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString("es-CL", { day: "numeric", month: "short" }) : "");

  /**
   * Conecta el diálogo "Tus búsquedas". actual() -> {hash, etiqueta, total} de la búsqueda en pantalla.
   * Abrir una búsqueda solo cambia el hash de la URL: la página ya sabe restaurarla.
   */
  function dialogoBusquedas(busq, actual, alCambiar) {
    const dlg = document.getElementById("searches-dialog");
    const pinta = () => {
      const g = busq.guardadas(), r = busq.recientes();
      document.getElementById("saved-list").innerHTML = g.length ? g.map((b) => `<li>
          <a href="#${escHtml(b.hash.replace(/^#/, ""))}" data-go>${escHtml(b.nombre)}</a>
          <small>guardada el ${fecha(b.creada)} · vista el ${fecha(b.vista)}</small>
          <button type="button" class="link" data-del="${escHtml(b.hash)}" aria-label="Borrar ${escHtml(b.nombre)}">Borrar</button></li>`).join("")
        : '<li class="hint">Aún no guardas búsquedas.</li>';
      document.getElementById("recent-list").innerHTML = r.length ? r.map((b) => `<li>
          <a href="#${escHtml(b.hash.replace(/^#/, ""))}" data-go>${escHtml(b.etiqueta)}</a>
          <small>${fecha(b.fecha)}${b.total != null ? ` · ${new Intl.NumberFormat("es-CL").format(b.total)} resultados` : ""}</small></li>`).join("")
        : '<li class="hint">Aquí aparecen tus últimas búsquedas con filtros.</li>';
      const a = actual();
      const input = document.getElementById("search-name");
      input.value = a.etiqueta || "";
      document.querySelector("#save-search button").disabled = !a.hash;
      input.placeholder = a.hash ? "Nombre de la búsqueda" : "Primero elige algún filtro";
    };
    document.getElementById("save-search").addEventListener("submit", (e) => {
      e.preventDefault();
      const a = actual();
      if (!a.hash) return;
      busq.guardar(document.getElementById("search-name").value.trim() || a.etiqueta || "Mi búsqueda", a.hash, a.total);
      pinta(); alCambiar?.();
    });
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg) { dlg.close(); return; }
      const del = e.target.closest("[data-del]");
      if (del) { busq.quitar(del.dataset.del); pinta(); alCambiar?.(); return; }
      if (e.target.closest("[data-go]")) dlg.close();   // el enlace cambia el hash y la página se actualiza
    });
    document.getElementById("searches-close").addEventListener("click", () => dlg.close());
    return { abrir() { pinta(); dlg.showModal(); } };
  }

  // ---------------------------------------------------------------- navegación inferior (móvil)
  function navInferior(acciones) {
    document.querySelector(".bottom-nav")?.addEventListener("click", (e) => {
      const b = e.target.closest("[data-nav]"); if (!b) return;
      acciones[b.dataset.nav]?.();
    });
    /** marca el botón activo y pone números en las insignias */
    return (activo, badges = {}) => {
      document.querySelectorAll(".bottom-nav [data-nav]").forEach((b) => b.setAttribute("aria-current", String(b.dataset.nav === activo)));
      for (const [k, n] of Object.entries(badges)) {
        document.querySelectorAll(`[data-badge="${k}"]`).forEach((i) => { i.hidden = !n; i.textContent = n || ""; });
      }
    };
  }

  // ---------------------------------------------------------------- métricas (opcionales)
  // Para activarlas: crea una cuenta gratuita en https://www.goatcounter.com (sin cookies ni
  // datos personales) y escribe aquí tu código, por ejemplo "arriendo-santiago".
  const GOATCOUNTER = "";
  const pendientes = [];
  if (GOATCOUNTER) {
    window.goatcounter = { no_onload: false };
    const s = document.createElement("script");
    s.async = true; s.src = "https://gc.zgo.at/count.js";
    s.dataset.goatcounter = `https://${GOATCOUNTER}.goatcounter.com/count`;
    s.onload = () => pendientes.splice(0).forEach(([e, d]) => medir(e, d));
    document.head.appendChild(s);
  }
  /** Registra un evento de uso (ej. clic hacia un portal). No hace nada si no hay GoatCounter. */
  function medir(evento, detalle = "") {
    if (!GOATCOUNTER) return;
    if (!window.goatcounter?.count) { pendientes.push([evento, detalle]); return; }
    window.goatcounter.count({ path: `evento/${evento}/${detalle}`.slice(0, 200), title: evento, event: true });
  }
  // Clics hacia los portales: la métrica más útil del sitio
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href^='http']");
    if (a && !a.href.includes(location.host)) medir("ir-a-portal", new URL(a.href).hostname);
  });

  menuSecciones(document.body?.dataset.seccion);

  return { SECCIONES, icono, url, menuSecciones, store, cargar, Guardados, Busquedas, ultimaVisita, chipsRapidos, dialogoBusquedas, navInferior, medir, fecha };
})();
