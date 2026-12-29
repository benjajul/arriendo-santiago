// Arriendo Santiago — lógica de la página (sin frameworks).
// Carga data/listings.json, data/metro.json y data/meta.json y filtra todo en el navegador.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const fmt = new Intl.NumberFormat("es-CL");
// La misma página sirve para varias secciones (arriendos, venta…): cada index.html define window.SECCION
const CFG = Object.assign({ id: "arriendos", data: "../data/", venta: false, unidad: ["departamento", "departamentos"] }, window.SECCION || {});
const VENTA = !!CFG.venta;
const TERRENOS = !!CFG.terrenos;
const VAC = !!CFG.vacaciones;      // precio por noche, semana o mes, y capacidad en personas
const PER = { noche: "por noche", semana: "por semana", mes: "por mes" };   // la superficie que importa es la del terreno, no la útil
const sup = (d) => (TERRENOS ? d.area_total_m2 : d.area_useful_m2);
const TIPOS = Array.isArray(CFG.tipos) ? CFG.tipos : CFG.tipos ? [["departamento", "Departamentos"], ["casa", "Casas"], ["pieza", "Piezas"]] : null;
const TIPO1 = { departamento: "Depto.", casa: "Casa", pieza: "Pieza", "cabaña": "Cabaña", sitio: "Sitio", parcela: "Parcela", terreno: "Terreno" };
let UF = 0;   // UF del día de la actualización (meta.json)
const PAGE = 48;
const DEFAULT_METRO_RADIUS = 1000;  // radio si se eligen líneas/estaciones sin distancia
const WALK_M_PER_MIN = 80 / 1.3;    // 80 m/min a pie, +30 % porque las calles no son línea recta
const SOURCE_NAMES = { portalinmobiliario: "Portal Inmobiliario", yapo: "Yapo", chilepropiedades: "Chilepropiedades" };
const FEATURES = {
  terrace: "Terraza", washer_connection: "Conexión lavadora", heating: "Calefacción", fridge: "Refrigerador",
  parking: "Estacionamiento", storage: "Bodega", furnished: "Amoblado", pets_allowed: "Acepta mascotas",
  elevator: "Ascensor", concierge: "Conserjería", pool: "Piscina", gym: "Gimnasio", bbq: "Quincho",
  laundry: "Lavandería", direct_owner: "Trato directo", sea_view: "Vista al mar",
};
const ORIENT = {
  norte: (o) => o.startsWith("nor"), oriente: (o) => o.includes("oriente"),
  poniente: (o) => o.includes("poniente"), sur: (o) => o.startsWith("sur"),
};
const DEFAULT_CHECKED = new Set(["f-unknown", "f-metro-text", "f-dedup"]);

let FIRST_DAY = ""; // día de la primera carga de cada portal: esos avisos no son "nuevos"
let CUR = null; // filtros vigentes (se leen una vez por cambio)
let ALL = [], FILTERED = [], shown = PAGE, map, markerLayer, stationLayer, mapFitted = false;
let METRO = { lines: {}, future_lines: {}, stations: [] };
let OPER = []; // índices de estaciones en servicio (las de líneas en construcción quedan fuera)
// Filtros que vienen del mapa
const MAPF = {
  ref: null,          // punto de referencia {lat, lon} (ej. tu trabajo)
  refRadius: 2000,    // metros
  inView: false,      // solo lo que se ve en el mapa
  bounds: null,       // [[s, w], [n, e]] del mapa cuando inView
  colorBy: "price",   // simbología de los avisos en el mapa
  hidden: new Set(),  // clases de la leyenda ocultas en el mapa
  stations: !CFG.sinMetro,   // mostrar estaciones de metro (no en secciones fuera de Santiago o sin metro)
  cluster: true,      // agrupar puntos cercanos (con color según el precio de la mayoría)
};
const sel = { comunas: new Set(), lines: new Set(), stations: new Set() };
let VIEW = "list";                // list | split | map
const COMPARE = new Map();        // url -> aviso (hasta 3)
const MARKERS = new Map();        // url -> marcador del mapa (para resaltar desde la lista)
const WIDE = () => window.matchMedia("(min-width: 1200px)").matches;
// Personal (solo en este navegador): guardados, búsquedas y "nuevos desde tu última visita"
const FAV = Comun.Guardados(CFG.id);
const BUSQ = Comun.Busquedas(CFG.id);
const PREV_VISIT = Comun.ultimaVisita(CFG.id);
const FLAGS = { favs: false, nuevos: false, zona: false };   // filtros que no están en el panel (chips y navegación)
const SEARCH_SEEN = new Map();
let RESPALDO = "";   // aviso si se muestra la copia guardada   // hash de búsqueda guardada -> fecha de su visita anterior (una vez por sesión)
let SINCE = null, syncQuick = () => {}, navSync = () => {}, searchesDlg = null;
const ZONE_MIN = 20;             // avisos de la misma comuna y dormitorios para calcular su mediana

// ------------------------------------------------------------------ utilidades
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const norm = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const money = (n) => "$" + fmt.format(Math.round(n));
const ufTxt = (clp) => "UF " + fmt.format(Math.round(clp / UF));
const pmoney = (clp) => (VENTA && UF ? ufTxt(clp) : money(clp));           // precio en la unidad de la sección
const priceTxt = (d) => (VENTA && d.currency === "UF" && d.price ? "UF " + fmt.format(Math.round(d.price)) : pmoney(d.price_clp));
const unit = (n) => (n === 1 ? `1 ${CFG.unidad[0]}` : `${fmt.format(n)} ${CFG.unidad[1]}`);
const srcName = (s) => SOURCE_NAMES[s] || s;
const digits = (v) => { const d = String(v || "").replace(/\D/g, ""); return d === "" ? null : Number(d); };
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const ICON_EXT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>';
const ICON_HEART = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>';
const ICON_HOME = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 12 4l9 7v9h-6v-6H9v6H3z"/></svg>';

function haversine(lat1, lon1, lat2, lon2) {
  const R = 6371000, r = Math.PI / 180;
  const a = Math.sin((lat2 - lat1) * r / 2) ** 2 + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin((lon2 - lon1) * r / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}
const distTxt = (m) => (m < 1000 ? `${Math.round(m / 10) * 10} m` : `${(m / 1000).toFixed(1).replace(".", ",")} km`);
const walkTxt = (m) => `${Math.max(1, Math.round(m / WALK_M_PER_MIN))} min a pie`;

// ------------------------------------------------------------------ inicio
async function init() {
  $("#list").innerHTML = Array.from({ length: 6 }, () => '<div class="skeleton" aria-hidden="true"></div>').join("");
  try {
    const [res, meta, metro] = await Promise.all([
      Comun.cargar(CFG.data + "listings.json", { onIntento: (n, t) => { $("#count").textContent = `Reintentando la carga (${n} de ${t})…`; } }),
      Comun.cargar(CFG.data + "meta.json", { intentos: 2 }).then((r) => r.data).catch(() => null),
      Comun.cargar("../data/metro.json", { intentos: 2 }).then((r) => r.data).catch(() => METRO),
    ]);
    METRO = metro;
    UF = (meta && meta.uf) || 0;
    ALL = res.data.filter((d) => d.active !== false && d.price_clp);
    FIRST_DAY = ALL.reduce((m, d) => (d.first_seen && d.first_seen < m ? d.first_seen : m), "9999");
    showMeta(meta);
    if (res.desdeRespaldo) {
      $("#news").hidden = false;
      RESPALDO = `No pudimos conectar con el servidor: mostramos la copia guardada en este navegador${res.fechaRespaldo ? ` el ${Comun.fecha(res.fechaRespaldo.slice(0, 10))}` : ""}. Puede no estar al día.`;
      $("#news").textContent = RESPALDO;
    }
  } catch (e) {
    loadFailed();
    return;
  }
  precomputeZones();
  precomputeMetro();
  buildComunas();
  buildMetro();
  buildSources();
  bindControls();
  bindPersonal();
  restoreFromHash();
  if (!new URLSearchParams(location.hash.slice(1)).get("vista") && WIDE()) VIEW = "split";
  applyView();
  apply();
}

// Sin datos ni copia guardada: mensaje claro, botón y un reintento automático en 30 s
function loadFailed() {
  $("#count").textContent = "No se pudieron cargar los avisos";
  $("#list").setAttribute("aria-busy", "false");
  $("#list").innerHTML = `<div class="empty-state"><h2>No pudimos cargar los avisos</h2>
    <p>Puede ser tu conexión o una actualización en curso de la página. Volveremos a intentarlo solos en <b id="retry-s">30</b> segundos.</p>
    <button type="button" class="btn primary" onclick="location.reload()">Reintentar ahora</button></div>`;
  let n = 30;
  const t = setInterval(() => { n--; const el = $("#retry-s"); if (el) el.textContent = n; if (n <= 0) { clearInterval(t); location.reload(); } }, 1000);
}

// Mediana de arriendo por comuna y dormitorios: base del orden "más bajo para su comuna"
function precomputeZones() {
  const g = {};
  const zk = (d) => (TERRENOS ? `${d.comuna}|${d.property_type}` : VAC ? `${d.comuna}|${d.price_period}|${d.bedrooms}`
    : `${d.comuna}|${VENTA ? d.property_type : ""}|${d.bedrooms}`);
  const zv = (d) => (TERRENOS ? d.price_clp / d.area_total_m2 : d.price_clp);
  const usable = (d) => d.comuna && !d.project_units && (TERRENOS ? d.area_total_m2 > 0 : d.bedrooms != null);
  for (const d of ALL) if (usable(d)) (g[zk(d)] ||= []).push(zv(d));
  const med = {};
  for (const [k, v] of Object.entries(g)) {
    if (v.length < ZONE_MIN) continue;
    v.sort((a, b) => a - b);
    med[k] = [v[Math.floor(v.length / 2)], v.length];
  }
  for (const d of ALL) {
    const m = med[zk(d)];
    if (m && usable(d)) { d._zmed = m[0]; d._zn = m[1]; d._zr = zv(d) / m[0] - 1;
      if (d._zr < -0.6) d._zr = null; }   // más de 60 % bajo: casi siempre error del aviso (estacionamiento, bodega, precio diario)
  }
}
const zoneLabel = (d) => (TERRENOS ? `${d.property_type}s en ${d.comuna} (por m²)`
  : VAC ? `${d.bedrooms === 0 ? "estudios" : `${d.bedrooms}D`} en ${d.comuna}, ${PER[d.price_period] || ""}`
  : `${VENTA && d.property_type ? d.property_type + "s " : ""}${d.bedrooms === 0 ? "estudios" : `${d.bedrooms}D`} en ${d.comuna}`);
// superficie de un terreno: en hectáreas desde 1 ha
const supTxt = (m2) => (m2 >= 10_000 ? `${fmt.format(Math.round(m2 / 1000) / 10)} ha` : `${fmt.format(Math.round(m2))} m²`);
// UF por m² en un terreno rural puede ser menos de 1: se muestran decimales
const ufM2 = (clpM2) => { const v = clpM2 / UF; return `UF ${v < 10 ? v.toLocaleString("es-CL", { maximumFractionDigits: v < 1 ? 2 : 1 }) : fmt.format(Math.round(v))}`; };

function showMeta(meta) {
  if (!meta) return;
  const when = new Date(meta.updated_at).toLocaleDateString("es-CL", { day: "numeric", month: "long", year: "numeric" });
  const sources = Object.entries(meta.sources || {}).filter(([, v]) => v.ok).map(([k, v]) => v.label || srcName(k));
  const list = sources.length > 1 ? `${sources.slice(0, -1).join(", ")} y ${sources.at(-1)}` : sources[0];
  $("#meta").textContent = `Avisos recopilados semanalmente${list ? ` desde ${list}` : ""}. Actualizado el ${when}.`;
  $("#meta").dataset.base = $("#meta").textContent;
  $("#foot-updated").textContent = `Última actualización: ${when}. Los avisos en UF se convierten con la UF de ese día (${money(meta.uf)}).`;
}

// ------------------------------------------------------------------ metro
function precomputeMetro() {
  const st = METRO.stations || [], fut = METRO.future_lines || {};
  st.forEach((s, i) => { s.live = s.lines.filter((l) => !(l in fut)); if (s.live.length) OPER.push(i); });
  for (const d of ALL) {
    if (d.lat != null && d.lon != null && OPER.length) {
      let best = -1, bestD = Infinity;
      for (const i of OPER) { const v = haversine(d.lat, d.lon, st[i].lat, st[i].lon); if (v < bestD) { bestD = v; best = i; } }
      if (bestD <= 5000) d._near = { station: st[best], dist: bestD };   // fuera de Santiago no hay metro cerca
    } else if (d.metro_station) {
      const s = st.find((x) => x.name === d.metro_station);
      if (s) d._near = { station: s, dist: null };
    }
  }
}

function buildMetro() {
  const fut = METRO.future_lines || {};
  const lines = Object.entries(METRO.lines || {});
  $("#f-lines").innerHTML = lines.length
    ? lines.map(([ref, color]) => {
        const f = fut[ref];
        return `<button type="button" data-line="${esc(ref)}" aria-pressed="false" style="--c:${esc(color)}"
          class="${f ? "future" : ""}" title="${f ? `En construcción, apertura estimada ${esc(f)}` : `Línea ${esc(ref.replace("L", ""))}`}">${esc(ref)}${f ? ` <small>${esc(f)}</small>` : ""}</button>`;
      }).join("")
    : '<p class="hint">Las estaciones se cargan con la próxima actualización.</p>';
  $$("#f-lines button").forEach((b) => b.addEventListener("click", () => {
    toggle(sel.lines, b.dataset.line); apply();
  }));
  $("#stations-dl").innerHTML = (METRO.stations || []).map((s) => `<option value="${esc(s.name)}">${esc(s.lines.join(", "))}</option>`).join("");
  const pick = () => {
    const input = $("#f-station-q");
    const s = (METRO.stations || []).find((x) => norm(x.name) === norm(input.value.trim()));
    if (s) { sel.stations.add(s.name); input.value = ""; apply(); }
  };
  $("#f-station-q").addEventListener("change", pick);
  $("#f-station-q").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); pick(); } });
}

// Estaciones a considerar: las elegidas, las de las líneas elegidas, o todas las en servicio
function candidateStations() {
  if (!sel.lines.size && !sel.stations.size) return OPER;
  const idx = [];
  (METRO.stations || []).forEach((s, i) => {
    if (sel.stations.has(s.name) || s.lines.some((l) => sel.lines.has(l))) idx.push(i);
  });
  return idx;
}

function metroMatch(d, cand, maxDist, allowText) {
  if (d.lat != null && d._near) {
    // sin líneas ni estaciones elegidas basta la estación más cercana ya calculada
    if (cand === OPER) return d._near.dist <= maxDist ? d._near : null;
    let best = -1, bestD = Infinity;
    for (const i of cand) {
      const s = METRO.stations[i];
      if (Math.abs(s.lat - d.lat) > 0.02 && bestD < Infinity) continue; // descarta rápido las lejanas (~2 km)
      const v = haversine(d.lat, d.lon, s.lat, s.lon);
      if (v < bestD) { bestD = v; best = i; }
    }
    if (best < 0 || bestD > maxDist) return null;
    return { station: METRO.stations[best], dist: bestD };
  }
  if (allowText && d._near && cand.some((i) => METRO.stations[i] === d._near.station)) return d._near;
  return null;
}

// ------------------------------------------------------------------ comunas, portales
function buildComunas() {
  const counts = {};
  ALL.forEach((d) => { if (d.comuna) counts[d.comuna] = (counts[d.comuna] || 0) + 1; });
  const names = Object.keys(counts).sort((a, b) => a.localeCompare(b, "es"));
  $("#f-comuna").innerHTML = names.map((c) =>
    `<label data-k="${esc(norm(c))}"><input type="checkbox" value="${esc(c)}"><span>${esc(c)}</span><small>${counts[c]}</small></label>`).join("")
    + '<p class="empty" hidden>Ninguna comuna coincide.</p>';
  $("#f-comuna").addEventListener("change", (e) => {
    if (e.target.checked) sel.comunas.add(e.target.value); else sel.comunas.delete(e.target.value);
    apply();
  });
  $("#f-comuna-q").addEventListener("input", (e) => {
    const q = norm(e.target.value.trim());
    let any = false;
    $$("#f-comuna label").forEach((l) => { l.hidden = !!q && !l.dataset.k.includes(q); any ||= !l.hidden; });
    $("#f-comuna .empty").hidden = any;
  });
}

function buildSources() {
  const sources = [...new Set(ALL.map((d) => d.source))];
  $("#f-source").insertAdjacentHTML("beforeend", sources.map((s) => `<option value="${esc(s)}">${esc(srcName(s))}</option>`).join(""));
}

const toggle = (set, v) => (set.has(v) ? set.delete(v) : set.add(v));

// ------------------------------------------------------------------ controles
function bindControls() {
  // inputs normales (los de comunas y estaciones tienen su propio manejo)
  $$("#filters input, #filters select, #sort")
    .filter((el) => !el.closest("#f-comuna") && !["f-comuna-q", "f-station-q", "f-pmin", "f-pmax", "f-gcmax"].includes(el.id) && el.type !== "hidden")
    .forEach((el) => el.addEventListener("change", apply));
  $("#f-q").addEventListener("input", debounce(apply, 250));
  $("#search-form").addEventListener("submit", (e) => { e.preventDefault(); apply(); $("#results").focus({ preventScroll: true }); });
  $("#sort").addEventListener("change", apply);

  // precios con separador de miles
  for (const id of ["#f-pmin", "#f-pmax", "#f-gcmax"]) {
    const el = $(id);
    el.addEventListener("input", debounce(() => { const n = digits(el.value); el.value = n == null ? "" : fmt.format(n); apply(); }, 350));
  }
  ["#f-m2", "#f-floor"].forEach((id) => $(id).addEventListener("input", debounce(apply, 300)));

  // botones segmentados → input oculto
  $$(".seg").forEach((seg) => {
    const target = $("#" + seg.dataset.seg);
    seg.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      target.value = b.dataset.v; syncSeg(); apply();
    });
  });

  $("#reset").addEventListener("click", resetFilters);
  $("#more").addEventListener("click", () => { shown += PAGE; render(); });
  $$(".view-toggle button").forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));
  window.addEventListener("resize", debounce(() => { if (VIEW === "split" && !WIDE()) setView("list"); else if (map) map.invalidateSize(); }, 200));
  bindResizer();
  bindCompare();
  // tarjeta ↔ marcador
  $("#list").addEventListener("mouseover", (e) => { const c = e.target.closest(".card"); if (c) highlight(c.dataset.url, true); });
  $("#list").addEventListener("mouseout", (e) => { const c = e.target.closest(".card"); if (c && !c.contains(e.relatedTarget)) highlight(c.dataset.url, false); });
  $("#list").addEventListener("change", (e) => { if (e.target.matches(".cmp input")) toggleCompare(e.target.value, e.target.checked, e.target); });

  // hoja de filtros en móvil
  $("#open-filters").addEventListener("click", () => openFilters(true));
  $$(".close-filters").forEach((b) => b.addEventListener("click", () => openFilters(false)));
  $(".scrim").addEventListener("click", () => openFilters(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") openFilters(false); });
  $("#notice").addEventListener("click", (e) => { if (e.target.closest("[data-act=strict]")) { $("#f-unknown").checked = false; apply(); } });

  // chips de filtros activos
  $("#active-chips").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-clear]"); if (!b) return;
    clearOne(b.dataset.clear, b.dataset.v); apply();
  });
  // sugerencias del estado vacío (quitan solo el filtro elegido)
  $("#list").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-clear]"); if (!b) return;
    clearOne(b.dataset.clear, b.dataset.v); apply();
  });
  window.addEventListener("hashchange", () => { if (location.hash !== lastHash) { clearAll(); restoreFromHash(); applyView(); apply(); } });
}

function syncSeg() {
  $$(".seg").forEach((seg) => {
    const v = $("#" + seg.dataset.seg).value;
    $$("button", seg).forEach((b) => { b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(b.dataset.v === v)); });
  });
}

function openFilters(open) {
  const f = $("#filters");
  if (open === f.classList.contains("open")) return;
  f.classList.toggle("open", open);
  $(".scrim").hidden = !open;
  document.body.style.overflow = open ? "hidden" : "";
  if (open) $(".filters-body").scrollTop = 0;
  else $("#open-filters").focus({ preventScroll: true });
}

// ------------------------------------------------------------------ leer filtros
const toClp = (v) => (v == null ? null : VENTA && UF ? v * UF : v);
function readFilters() {
  const num = (id) => { const v = $(id).value; return v === "" ? null : Number(v); };
  return {
    q: norm($("#f-q").value.trim()),
    // en venta el presupuesto se escribe en UF y se compara en pesos
    pmin: toClp(digits($("#f-pmin").value)), pmax: toClp(digits($("#f-pmax").value)),
    tipo: $("#f-tipo")?.value || "", region: $("#f-region")?.value || "",
    guests: $("#f-guests")?.value ? Number($("#f-guests").value) : null, period: $("#f-period")?.value || "",
    gc: !!$("#f-gc")?.checked, gcmax: digits($("#f-gcmax").value), orient: $("#f-orient").value,
    bed: num("#f-bed"), bath: num("#f-bath"), m2: num("#f-m2"), floor: num("#f-floor"),
    metroDist: num("#f-metro-dist"),
    bools: $$("[data-bool]").filter((c) => c.checked).map((c) => c.dataset.bool),
    kitchen: $("#f-kitchen").value, source: $("#f-source").value,
    unk: $("#f-unknown").checked, metroText: $("#f-metro-text").checked,
    dedup: $("#f-dedup").checked, onlyNew: $("#f-new").checked,
  };
}

const has = {
  terrace: (d) => d.terrace, washer_connection: (d) => d.washer_connection, fridge: (d) => d.fridge,
  furnished: (d) => d.furnished, pets_allowed: (d) => d.pets_allowed, storage: (d) => d.storage,
  parking: (d) => (d.parking == null ? null : d.parking > 0),
  heating: (d) => (d.heating == null ? null : d.heating !== "sin calefacción"),
  elevator: (d) => d.elevator, concierge: (d) => d.concierge, pool: (d) => d.pool, gym: (d) => d.gym,
  bbq: (d) => d.bbq, laundry: (d) => d.laundry,
  direct_owner: (d) => (d.direct_owner ? true : null), // solo se sabe cuando el aviso lo dice
  sea_view: (d) => (d.sea_view ? true : null),         // ídem: solo cuando el aviso lo dice
};
const total = (d, f) => d.price_clp + (f.gc ? d.common_expenses_clp || 0 : 0);
const weekAgo = () => new Date(Date.now() - 8 * 864e5).toISOString().slice(0, 10);
const isNew = (d) => d.first_seen > FIRST_DAY && d.first_seen >= weekAgo();

// ------------------------------------------------------------------ filtrar
function apply() {
  const f = (CUR = readFilters());
  syncSeg(); syncComunas(); syncMetro();

  const cand = candidateStations();
  const picked = sel.lines.size || sel.stations.size;
  const radius = f.metroDist ?? (picked ? DEFAULT_METRO_RADIUS : null);
  let unkHit = false;  // el aviso pasó un filtro porque no informa el dato
  const ok = (v, cond) => (v == null ? ((unkHit = true), f.unk) : cond(v));

  SINCE = sinceDate();
  FILTERED = ALL.filter((d) => {
    d._m = null; d._ref = null; unkHit = false;
    if (FLAGS.favs && !FAV.has(d.url)) return false;
    if (FLAGS.nuevos && !(SINCE && d.first_seen > SINCE)) return false;
    if (FLAGS.zona && !(d._zr <= -0.05)) return false;
    if (sel.comunas.size && !sel.comunas.has(d.comuna)) return false;
    if (f.tipo && d.property_type !== f.tipo) return false;
    if (f.region && d.region !== f.region) return false;
    if (MAPF.ref) {  // cerca de mi punto: solo avisos con ubicación
      if (d.lat == null) return false;
      const r = haversine(d.lat, d.lon, MAPF.ref.lat, MAPF.ref.lon);
      if (r > MAPF.refRadius) return false;
      d._ref = r;
    }
    if (MAPF.inView && MAPF.bounds) {
      const [[s, w], [n, e]] = MAPF.bounds;
      if (d.lat == null || d.lat < s || d.lat > n || d.lon < w || d.lon > e) return false;
    }
    const p = total(d, f);
    if (f.pmin != null && p < f.pmin) return false;
    if (f.pmax != null && p > f.pmax) return false;
    if (f.bed != null && !ok(d.bedrooms, (v) => v >= f.bed)) return false;
    if (f.bath != null && !ok(d.bathrooms, (v) => v >= f.bath)) return false;
    if (f.m2 != null && !ok(sup(d), (v) => v >= f.m2)) return false;
    if (f.floor != null && !ok(d.floor, (v) => v >= f.floor)) return false;
    for (const b of f.bools) {
      const v = has[b](d);
      if (v === false || (v == null && !f.unk)) return false;
      if (v == null && b !== "direct_owner") unkHit = true;
    }
    if (f.kitchen && !ok(d.kitchen_type, (v) => v === f.kitchen)) return false;
    if (f.gcmax != null && !ok(d.common_expenses_clp, (v) => v <= f.gcmax)) return false;
    if (f.orient && !ok(d.orientation, ORIENT[f.orient])) return false;
    if (f.guests != null && !ok(d.guests, (v) => v >= f.guests)) return false;
    if (f.period && d.price_period !== f.period) return false;
    if (f.source && d.source !== f.source) return false;
    if (f.onlyNew && !isNew(d)) return false;
    if (f.q && !(d._text ||= norm(`${d.title} ${d.description || ""} ${d.address || ""} ${d.comuna || ""} ${d._near?.station.name || ""}`)).includes(f.q)) return false;
    if (radius != null) {
      const m = metroMatch(d, cand, radius, f.metroText);
      if (!m) return false;
      d._m = m;
    }
    d._unk = unkHit;
    return true;
  });

  const metroDist = (d) => (d._m || d._near)?.dist ?? Infinity;
  const key = {
    price: (d) => total(d, f), "-price": (d) => -total(d, f),
    ppm2: (d) => (sup(d) ? total(d, f) / sup(d) : Infinity),
    "-area": (d) => -(sup(d) || 0),
    metro: metroDist,
    zona: (d) => d._zr ?? Infinity,
    ref: (d) => d._ref ?? Infinity,
    "-first_seen": (d) => -Date.parse(d.first_seen || 0),
  }[$("#sort").value] || ((d) => total(d, f));
  FILTERED.sort((a, b) => key(a) - key(b));

  if (f.dedup) {
    const seen = new Set();
    FILTERED = FILTERED.filter((d) => {
      if (!d.also_in || !d.also_in.length) return true;
      if (seen.has(d.fingerprint)) return false;
      seen.add(d.fingerprint); return true;
    });
  }

  shown = PAGE;
  renderActiveChips(f, radius, picked);
  syncGroupBadges();
  const unk = FILTERED.filter((d) => d._unk).length;
  $("#notice").hidden = !(unk && f.unk);
  if (unk && f.unk) $("#notice").innerHTML = `${fmt.format(unk)} de estos avisos no informan alguno de los datos que filtraste y se muestran igual.
    <button type="button" class="link" data-act="strict">Mostrar solo los que sí lo informan</button>`;
  saveHash();
  render();
  afterApply();
  Comun.verResultados();
}

// ------------------------------------------------------------------ chips de filtros activos
function renderActiveChips(f, radius, picked) {
  const chips = [];
  const add = (label, key, v = "") => chips.push(`<span class="chip">${esc(label)}<button type="button" data-clear="${key}" data-v="${esc(v)}" aria-label="Quitar ${esc(label)}">×</button></span>`);
  if (f.q) add(`"${$("#f-q").value.trim()}"`, "q");
  sel.comunas.forEach((c) => add(c, "comuna", c));
  if (f.pmin != null || f.pmax != null) add(`${f.pmin != null ? "desde " + pmoney(f.pmin) : ""}${f.pmin != null && f.pmax != null ? " " : ""}${f.pmax != null ? "hasta " + pmoney(f.pmax) : ""}`, "price");
  if (f.guests != null) add(`${f.guests}+ personas`, "guests");
  if (f.period) add(`precio ${PER[f.period]}`, "period");
  if (f.tipo) add((TIPOS || []).find(([v]) => v === f.tipo)?.[1] || { casa: "Casas", pieza: "Piezas" }[f.tipo] || "Departamentos", "tipo");
  if (f.region) add(f.region === "V" ? "V Región" : "Región Metropolitana", "region");
  if (f.bed != null) add(f.bed === 0 ? "Estudio o más" : `${f.bed}+ dormitorios`, "bed");
  if (f.bath != null) add(`${f.bath}+ baños`, "bath");
  if (f.m2 != null) add(`${fmt.format(f.m2)}+ m²`, "m2");
  if (f.floor != null) add(`piso ${f.floor} o más`, "floor");
  if (radius != null) add(`metro a ${distTxt(radius)}${f.metroDist == null ? " (por defecto)" : ""}`, "metroDist");
  sel.lines.forEach((l) => add(`Línea ${l.replace("L", "")}`, "line", l));
  sel.stations.forEach((s) => add(`Estación ${s}`, "station", s));
  f.bools.forEach((b) => add(FEATURES[b], "bool", b));
  if (f.kitchen) add(`cocina ${f.kitchen}`, "kitchen");
  if (f.gcmax != null) add(`gastos comunes hasta ${money(f.gcmax)}`, "gcmax");
  if (f.orient) add(`orientación ${f.orient}`, "orient");
  if (MAPF.ref) add(`a menos de ${distTxt(MAPF.refRadius)} de tu punto`, "ref");
  if (MAPF.inView) add("solo la zona del mapa", "inView");
  if (f.source) add(srcName(f.source), "source");
  if (f.onlyNew) add("nuevos esta semana", "onlyNew");
  if (FLAGS.favs) add("solo guardados", "flag", "favs");
  if (FLAGS.nuevos) add("nuevos desde tu última visita", "flag", "nuevos");
  if (FLAGS.zona) add("bajo la mediana de su comuna", "flag", "zona");
  $("#active-chips").innerHTML = chips.join("") + (chips.length > 1 ? '<button type="button" class="link clear" data-clear="all">Limpiar todo</button>' : "");
  const n = chips.length;
  $("#filters-badge").hidden = !n; $("#filters-badge").textContent = n;
}

// cuántos filtros activos hay dentro de cada grupo plegable (para verlos aunque esté cerrado)
function syncGroupBadges() {
  $$(".group-badge").forEach((b) => {
    const g = document.getElementById(b.dataset.group);
    let n = $$("input[type=checkbox]:checked", g).filter((i) => !DEFAULT_CHECKED.has(i.id)).length;
    n += $$("input[type=checkbox]", g).filter((i) => DEFAULT_CHECKED.has(i.id) && !i.checked).length;
    n += $$("select", g).filter((s) => s.value).length;
    b.hidden = !n; b.textContent = n;
  });
}

function clearOne(key, v) {
  if (key === "flag") { FLAGS[v] = false; return; }
  const set = (id, val = "") => { $(id).value = val; };
  switch (key) {
    case "q": set("#f-q"); break;
    case "comuna": sel.comunas.delete(v); break;
    case "price": set("#f-pmin"); set("#f-pmax"); break;
    case "tipo": set("#f-tipo"); break;
    case "region": set("#f-region"); break;
    case "bed": set("#f-bed"); break;
    case "bath": set("#f-bath"); break;
    case "m2": set("#f-m2"); break;
    case "guests": set("#f-guests"); break;
    case "period": set("#f-period"); break;
    case "floor": set("#f-floor"); break;
    case "metroDist": set("#f-metro-dist"); sel.lines.clear(); sel.stations.clear(); break;
    case "line": sel.lines.delete(v); break;
    case "station": sel.stations.delete(v); break;
    case "bool": $(`[data-bool="${v}"]`).checked = false; break;
    case "kitchen": set("#f-kitchen"); break;
    case "gcmax": set("#f-gcmax"); break;
    case "orient": set("#f-orient"); break;
    case "ref": setRef(null); break;
    case "inView": MAPF.inView = false; syncMapPanel(); break;
    case "source": set("#f-source"); break;
    case "onlyNew": $("#f-new").checked = false; break;
    case "all": clearAll(); break;
  }
}

function clearAll() {
  FLAGS.favs = FLAGS.nuevos = FLAGS.zona = false;
  $$("#filters input, #filters select").forEach((el) => {
    if (el.closest("#f-comuna")) return;
    if (el.type === "checkbox") el.checked = DEFAULT_CHECKED.has(el.id);
    else el.value = "";
  });
  $("#f-q").value = "";
  sel.comunas.clear(); sel.lines.clear(); sel.stations.clear();
  MAPF.inView = false; setRef(null, true); syncMapPanel();
  $("#f-comuna-q").dispatchEvent(new Event("input"));
}
function resetFilters() { clearAll(); $("#sort").value = "price"; apply(); }

function syncComunas() {
  $$("#f-comuna input").forEach((i) => { i.checked = sel.comunas.has(i.value); });
  $("#comuna-chips").innerHTML = [...sel.comunas].map((c) =>
    `<span class="chip">${esc(c)}<button type="button" data-c="${esc(c)}" aria-label="Quitar ${esc(c)}">×</button></span>`).join("");
  $$("#comuna-chips button").forEach((b) => b.addEventListener("click", () => { sel.comunas.delete(b.dataset.c); apply(); }));
  $("#comuna-count").textContent = sel.comunas.size ? `${sel.comunas.size} elegidas` : "todas";
}
function syncMetro() {
  $$("#f-lines button").forEach((b) => b.setAttribute("aria-pressed", String(sel.lines.has(b.dataset.line))));
  $("#station-chips").innerHTML = [...sel.stations].map((s) =>
    `<span class="chip">${esc(s)}<button type="button" data-s="${esc(s)}" aria-label="Quitar ${esc(s)}">×</button></span>`).join("");
  $$("#station-chips button").forEach((b) => b.addEventListener("click", () => { sel.stations.delete(b.dataset.s); apply(); }));
}

// ------------------------------------------------------------------ ficha
const lineTags = (lines) => (lines || []).map((l) => {
  const f = (METRO.future_lines || {})[l];
  return `<span class="line${f ? " future" : ""}" style="background:${esc(METRO.lines?.[l] || "#666")}" title="${f ? "En construcción, apertura " + esc(f) : "Línea " + esc(l.replace("L", ""))}">${esc(l)}</span>`;
}).join("");

function metroHtml(d) {
  const m = d._m || d._near;
  if (!m) return "";
  const lines = sel.lines.size ? m.station.lines : (m.station.live || m.station.lines);
  const where = m.dist != null
    ? `<span class="far" title="Distancia aproximada en línea recta; minutos a pie estimados">${distTxt(m.dist)} · ${walkTxt(m.dist)}</span>`
    : '<span class="far">el aviso dice estar cerca</span>';
  return `<div class="metro">${lineTags(lines)}<b>${esc(m.station.name)}</b>${where}</div>`;
}

const NI = "No informado";
const spec = (v, label, suf = "") => (v == null
  ? `<span><span class="unk">${NI}</span><em>${label}</em></span>`
  : `<span>${esc(v)}${suf}<em>${label}</em></span>`);
const feat = (label, v) => (v == null ? "" : `<span class="feat${v ? "" : " no"}">${esc(label)}</span>`);

// Pocas etiquetas: primero lo que más se filtra; el resto se resume en "+N"
function featList(d) {
  const heating = d.heating && d.heating !== "sin calefacción"
    ? `Calefacción ${d.heating.replace("sí (tipo no especificado)", "").replace(/, /g, " / ")}`.trim() : null;
  const yes = [
    d.direct_owner && ["Trato directo", "owner"],
    d.terrace && ["Terraza"], d.washer_connection && ["Conexión lavadora"],
    d.parking > 0 && [d.parking > 1 ? `${d.parking} estacionamientos` : "Estacionamiento"],
    d.pets_allowed && ["Acepta mascotas"], heating && [heating], d.storage && ["Bodega"],
    d.furnished && ["Amoblado"], d.fridge && ["Refrigerador"],
    d.kitchen_type && [`Cocina ${d.kitchen_type}`], d.orientation && [`Orientación ${d.orientation}`],
    d.elevator && ["Ascensor"], d.concierge && ["Conserjería"], d.pool && ["Piscina"], d.gym && ["Gimnasio"],
    d.bbq && ["Quincho"], d.laundry && ["Lavandería"], d.sea_view && ["Vista al mar"],
    d.project_units && [`Edificio con ${d.project_units} ${d.project_units === 1 ? "unidad disponible" : "unidades disponibles"}`],
  ].filter(Boolean);
  // lo que el aviso dice explícitamente que NO tiene (false), distinto de "no informado" (null)
  const no = [d.terrace === false && "Terraza", d.pets_allowed === false && "Mascotas", d.furnished === false && "Amoblado"].filter(Boolean);
  const MAX = 5;
  const shownYes = yes.slice(0, MAX), rest = yes.length - shownYes.length;
  const all = yes.map(([l]) => l).join(", ");
  return `<div class="feats">${shownYes.map(([l, c]) => `<span class="feat${c ? " " + c : ""}">${esc(l)}</span>`).join("")}${
    rest > 0 ? `<span class="feat more" title="${esc(all)}">+${rest} más</span>` : ""}${
    no.map((l) => `<span class="feat no" title="El aviso indica que no tiene">${esc(l)}</span>`).join("")}</div>`;
}

const fmtDate = (iso) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString("es-CL", { day: "numeric", month: "short" }) : "");

function card(d) {
  const f = CUR, gcv = d.common_expenses_clp, fresh = isNew(d);
  const img = d.images && d.images[0]
    ? `<img loading="lazy" decoding="async" src="${esc(d.images[0])}" alt="" width="400" height="250" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  const uf = VENTA ? `<span class="uf">${d.currency === "UF" ? "≈ " : ""}${money(d.price_clp)}</span>`
    : d.currency === "UF" ? `<span class="uf">UF ${fmt.format(d.price)}</span>` : "";
  const shownPrice = total(d, f);
  const ppm = sup(d) ? d.price_clp / sup(d) : null;
  const costs = VAC
    ? [d.guests ? `Hasta ${d.guests} personas` : "Capacidad no informada", gcv ? `gastos ${money(gcv)}` : null].filter(Boolean).join(" · ")
    : TERRENOS
    ? (ppm && UF ? `${ufM2(ppm)} por m²${d.area_total_m2 >= 10_000 ? ` · ${ufTxt(ppm * 10_000)} por hectárea` : ""}` : "Superficie no informada")
    : VENTA
    ? [ppm && UF ? `UF ${fmt.format(Math.round(ppm / UF))} por m² útil` : null,
       gcv ? `gastos comunes ${money(gcv)}` : null].filter(Boolean).join(" · ") || `Superficie y gastos comunes: ${NI.toLowerCase()}`
    : gcv
    ? (f.gc ? `Arriendo ${money(d.price_clp)} + gastos comunes ${money(gcv)}`
            : `+ ${money(gcv)} gastos comunes = <b>${money(d.price_clp + gcv)} al mes</b>`)
    : f.gc ? "Total parcial: el aviso no informa gastos comunes" : `Gastos comunes: ${NI.toLowerCase()}`;
  const drop = d.price_prev && d.price_prev > d.price_clp
    ? `<div class="drop">Bajó de ${pmoney(d.price_prev)} el ${fmtDate(d.price_changed)}</div>` : "";
  // precisión de la ubicación: solo se marca cuando hay coordenadas del propio aviso (el mapa dice cuántos las tienen)
  const loc = d.lat != null ? '<span class="loc-q" title="Coordenadas del mapa del aviso: aparece en el mapa">ubicación del aviso</span>' : "";
  const m2 = d.area_useful_m2 != null
    ? `<span>${Math.round(d.area_useful_m2)}<em>m² útiles${d.area_total_m2 && Math.round(d.area_total_m2) !== Math.round(d.area_useful_m2) ? ` · ${Math.round(d.area_total_m2)} totales` : ""}</em></span>`
    : d.area_total_m2 != null ? `<span>${Math.round(d.area_total_m2)}<em>m² totales</em></span>` : spec(null, "m² útiles");
  const bed = d.bedrooms === 0 ? "Estudio" : d.bedrooms;
  const specs = VAC
    ? `${spec(bed, "dorm.")}${spec(d.bathrooms, "baños")}${spec(d.guests, "personas")}${d.area_useful_m2 != null ? `<span>${Math.round(d.area_useful_m2)}<em>m²</em></span>` : ""}`
    : TERRENOS
    ? `${d.area_total_m2 ? `<span>${supTxt(d.area_total_m2)}<em>de terreno</em></span>` : spec(null, "de terreno")}${d.area_useful_m2 ? `<span>${Math.round(d.area_useful_m2)}<em>m² construidos</em></span>` : ""}${d.bedrooms ? spec(d.bedrooms, "dorm.") : ""}`
    : `${spec(bed, "dorm.")}${spec(d.bathrooms, "baños")}${m2}${d.floor != null ? `<span><em>Piso</em>${esc(d.floor)}</span>` : `<span><em>Piso</em><span class="unk">${NI.toLowerCase()}</span></span>`}`;
  const others = (d.also_in || []).map((o) => `<a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(srcName(o.source))}</a>`).join(", ");
  const place = [d.address, d.comuna && !(d.address || "").includes(d.comuna) ? d.comuna : null].filter(Boolean);
  const inCmp = COMPARE.has(d.url);
  const fav = FAV.has(d.url);
  const zone = d._zr != null && d._zr <= -0.05
    ? `<div class="zone" title="Mediana de ${fmt.format(d._zn)} avisos de ${esc(zoneLabel(d))}: ${pmoney(d._zmed)}. Es lo que piden avisos parecidos, no una tasación.">${Math.round(-d._zr * 100)} % bajo la mediana de ${esc(zoneLabel(d))}</div>` : "";
  return `<article class="card" data-url="${esc(d.url)}">
    <button type="button" class="fav" data-fav="${esc(d.url)}" aria-pressed="${fav}" aria-label="${fav ? "Quitar de guardados" : "Guardar"}: ${esc(d.title)}" title="${fav ? "Quitar de guardados" : "Guardar"}">${ICON_HEART}</button>
    <a class="photo" href="${esc(d.url)}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">
      <span class="noimg">${ICON_HOME}</span>${img}${fresh ? '<span class="tag new" title="Apareció por primera vez en la última actualización (no es la fecha de publicación del portal)">Nuevo en la base</span>' : d.project_units ? '<span class="tag">Edificio</span>' : (VENTA || TIPOS) && d.property_type ? `<span class="tag">${TIPO1[d.property_type] || esc(d.property_type)}</span>` : ""}
    </a>
    <div class="card-body">
      <div class="price">${d.project_units ? '<span class="pre">Desde</span>' : ""}<strong>${VENTA ? priceTxt(d) : money(shownPrice)}</strong>${VAC && PER[d.price_period] ? `<span class="pre">${PER[d.price_period]}</span>` : ""}${!VAC && f.gc && gcv ? '<span class="pre">total mensual</span>' : f.gc ? '<span class="pre">total parcial</span>' : ""}${uf}</div>
      <div class="costs">${costs}</div>
      ${drop}${zone}
      <h2 class="title">${esc(d.title)}</h2>
      <div class="addr">${place.length ? esc(place.join(", ")) : esc(d.comuna || "")} ${loc}</div>
      ${metroHtml(d)}
      ${d._ref != null ? `<div class="ref-dist">a ${distTxt(d._ref)} de tu punto</div>` : ""}
      <div class="specs">${specs}</div>
      ${featList(d)}
      <div class="card-foot">
        <div class="actions">
          <a class="btn outline" href="${esc(d.url)}" target="_blank" rel="noopener">Ver aviso original ${ICON_EXT}<span class="sr-only"> en ${esc(srcName(d.source))} (se abre en otra pestaña)</span></a>
          <label class="cmp" title="Comparar hasta 3 avisos"><input type="checkbox" value="${esc(d.url)}" ${inCmp ? "checked" : ""}> Comparar</label>
        </div>
        <div class="src">En ${esc(srcName(d.source))}${others ? `. Podría ser el mismo ${VENTA || TIPOS ? "aviso" : "departamento"} en ${others}` : ""}</div>
      </div>
    </div>
  </article>`;
}

// ------------------------------------------------------------------ dibujar
function render() {
  const n = FILTERED.length;
  $("#list").setAttribute("aria-busy", "false");
  $("#count").textContent = unit(n);
  $("#apply-mobile").textContent = n ? `Ver ${fmt.format(n)} ${n === 1 ? "resultado" : "resultados"}` : "Sin resultados con estos filtros";
  if (VIEW !== "list") renderMap();
  else if ($("#meta").dataset.base) $("#meta").textContent = $("#meta").dataset.base;
  if (VIEW === "map") return;
  if (!ALL.length) {
    $("#count").textContent = "Aún no hay avisos";
    $("#list").innerHTML = `<div class="empty-state"><h2>Los avisos se están reuniendo</h2>
      <p>La primera actualización recorre los portales y tarda unas horas. Vuelve a cargar la página más tarde.</p></div>`;
    $("#more").hidden = true;
    return;
  }
  if (!n && FLAGS.favs) {
    $("#list").innerHTML = `<div class="empty-state"><h2>${FAV.count() ? "Tus guardados no calzan con estos filtros" : "Aún no guardas avisos"}</h2>
      <p>${FAV.count() ? "Quita algún filtro para verlos." : "Usa el corazón de cada aviso para guardarlo. Quedan en este navegador."}</p>
      ${missingFavs() ? `<p>${missingFavs()} guardados ya no están publicados.</p>` : ""}
      <button type="button" class="btn ghost" data-clear="flag" data-v="favs">Ver todos los avisos</button></div>`;
    $("#more").hidden = true;
    return;
  }
  if (!n) {
    // sugerencias: quitar un filtro a la vez (nunca se quitan solos)
    const sugg = $$("#active-chips .chip").map((c) => {
      const b = $("button", c);
      return `<button type="button" class="suggest" data-clear="${b.dataset.clear}" data-v="${esc(b.dataset.v)}">Quitar «${esc(c.firstChild.textContent)}»</button>`;
    }).slice(0, 6).join("");
    $("#list").innerHTML = `<div class="empty-state"><h2>Ningún aviso cumple todos los filtros</h2>
      <p>Prueba ampliar el presupuesto o la distancia al metro, cambiar de comuna o quitar alguno de estos filtros:</p>
      <div class="chips">${sugg}</div>
      <button type="button" class="btn ghost" onclick="resetFilters()">Limpiar todos los filtros</button></div>`;
    $("#more").hidden = true;
    return;
  }
  $("#list").innerHTML = FILTERED.slice(0, shown).map(card).join("") + (FLAGS.favs && shown >= n ? similarHtml() : "");
  $("#more").hidden = shown >= n;
  if (!$("#more").hidden) $("#more").textContent = `Mostrar más (${fmt.format(n - shown)} restantes)`;
}

function applyView() {
  document.body.dataset.view = VIEW;
  $$(".view-toggle button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === VIEW)));
}

function setView(v) {
  if (v === "split" && !WIDE()) v = "list";
  VIEW = v;
  applyView();
  window.scrollTo({ top: 0 });
  render();
  if (map) setTimeout(() => map.invalidateSize(), 0);
  saveHash();
}

// Arrastrar el separador cambia el ancho de la lista en la vista dividida
function bindResizer() {
  const r = $(".resizer"), stage = $(".stage");
  let saved = null;
  try { saved = localStorage.getItem("arriendo-split"); } catch (e) { /* sin almacenamiento */ }
  if (saved) document.documentElement.style.setProperty("--split", saved);
  const setPct = (pct) => {
    pct = Math.min(70, Math.max(28, pct));
    document.documentElement.style.setProperty("--split", pct + "%");
    try { localStorage.setItem("arriendo-split", pct + "%"); } catch (e) { /* sin almacenamiento */ }
    if (map) map.invalidateSize();
  };
  r.addEventListener("pointerdown", (e) => {
    r.setPointerCapture(e.pointerId);
    const move = (ev) => { const b = stage.getBoundingClientRect(); setPct(((ev.clientX - b.left) / b.width) * 100); };
    const up = () => { r.removeEventListener("pointermove", move); r.removeEventListener("pointerup", up); };
    r.addEventListener("pointermove", move); r.addEventListener("pointerup", up);
  });
  r.addEventListener("keydown", (e) => {
    const cur = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--split")) || 46;
    if (e.key === "ArrowLeft") { setPct(cur - 4); e.preventDefault(); }
    if (e.key === "ArrowRight") { setPct(cur + 4); e.preventDefault(); }
  });
}

// Resaltar el marcador del aviso que está bajo el mouse en la lista
function highlight(url, on) {
  const m = MARKERS.get(url);
  if (!m) return;
  const parent = markerLayer?.getVisibleParent ? markerLayer.getVisibleParent(m) : m;
  if (parent && parent !== m) { parent._icon?.classList.toggle("hl", on); return; }   // está dentro de un grupo
  m.setStyle(on ? { radius: 11, weight: 3, color: "#E45B3B" } : { radius: 7, weight: 1.5, color: "#fff" });
  if (on) m.bringToFront();
}

// ------------------------------------------------------------------ comparar (hasta 3)
function bindCompare() {
  $("#compare-clear").addEventListener("click", () => { COMPARE.clear(); syncCompare(); });
  $("#compare-open").addEventListener("click", openCompare);
  $("#compare-close").addEventListener("click", () => $("#compare-dialog").close());
  $("#compare-dialog").addEventListener("click", (e) => { if (e.target === $("#compare-dialog")) $("#compare-dialog").close(); });
}
function toggleCompare(url, on, input) {
  if (on) {
    if (COMPARE.size >= 3) { input.checked = false; $("#compare-count").textContent = "Máximo 3 avisos para comparar"; return; }
    const d = ALL.find((x) => x.url === url);
    if (d) COMPARE.set(url, d);
  } else COMPARE.delete(url);
  syncCompare();
}
function syncCompare() {
  const n = COMPARE.size;
  $("#compare-bar").hidden = !n;
  $("#compare-count").textContent = n === 1 ? "1 aviso para comparar (elige otro)" : `${n} avisos para comparar`;
  $("#compare-open").disabled = n < 2;
  $$(".cmp input").forEach((i) => { i.checked = COMPARE.has(i.value); });
}
function openCompare() {
  const ds = [...COMPARE.values()], f = CUR;
  const tot = (d) => d.price_clp + (d.common_expenses_clp || 0);
  const best = (vals, low = true) => { const ok = vals.filter((v) => v != null); if (ok.length < 2) return null; return low ? Math.min(...ok) : Math.max(...ok); };
  const near = (d) => (d._m || d._near)?.dist ?? null;
  const rows = [
    ["", (d) => (d.images && d.images[0] ? `<img src="${esc(d.images[0])}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : "")],
    [VENTA ? "Precio" : "Arriendo", (d) => (VENTA ? `${priceTxt(d)}<br><small>${money(d.price_clp)}</small>` : money(d.price_clp)), (d) => d.price_clp],
    ...(VENTA ? [["Tipo", (d) => esc(d.property_type || NI)]] : []),
    ["Gastos comunes", (d) => (d.common_expenses_clp ? money(d.common_expenses_clp) : NI)],
    ...(VENTA ? [] : [["Total mensual", (d) => (d.common_expenses_clp ? money(tot(d)) : `${money(d.price_clp)} + gastos comunes`), (d) => (d.common_expenses_clp ? tot(d) : null)]]),
    ["Comuna", (d) => esc(d.comuna || NI)],
    ["Dormitorios", (d) => (d.bedrooms == null ? NI : d.bedrooms === 0 ? "Estudio" : d.bedrooms)],
    ["Baños", (d) => d.bathrooms ?? NI],
    ...(VAC ? [["Personas", (d) => d.guests ?? NI, (d) => d.guests ?? null, false], ["Precio", (d) => PER[d.price_period] || NI]]
      : TERRENOS ? [["Terreno", (d) => (d.area_total_m2 ? supTxt(d.area_total_m2) : NI), (d) => d.area_total_m2 ?? null, false]]
      : [["m² útiles", (d) => (d.area_useful_m2 ? Math.round(d.area_useful_m2) : NI), (d) => d.area_useful_m2 ?? null, false]]),
    ["m² totales", (d) => (d.area_total_m2 ? Math.round(d.area_total_m2) : NI), (d) => d.area_total_m2 ?? null, false],
    ["Precio por m²", (d) => (sup(d) ? (TERRENOS && UF ? ufM2(d.price_clp / sup(d)) : pmoney(d.price_clp / sup(d))) : NI), (d) => (sup(d) ? d.price_clp / sup(d) : null)],
    ["Piso", (d) => d.floor ?? NI],
    ["Metro", (d) => metroHtml(d) || NI, near],
    ["Equipamiento", (d) => featList(d).replace(/<\/?div[^>]*>/g, "") || NI],
    ["", (d) => `<a class="btn outline" href="${esc(d.url)}" target="_blank" rel="noopener">Ver en ${esc(srcName(d.source))} ${ICON_EXT}</a>`],
  ];
  const body = rows.map(([label, show, val, low = true]) => {
    const b = val ? best(ds.map(val), low) : null;
    return `<tr><th scope="row">${label}</th>${ds.map((d) => `<td class="${b != null && val(d) === b ? "best" : ""}">${show(d)}</td>`).join("")}</tr>`;
  }).join("");
  $("#compare-body").innerHTML = `<table class="cmp-table"><thead><tr><th></th>${ds.map((d) => `<th scope="col">${esc(d.title)}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table>
    <p class="hint">En verde, el mejor valor de cada fila (menor precio, más m², metro más cercano). Confirma los datos en cada publicación.</p>`;
  $("#compare-dialog").showModal();
}

// ------------------------------------------------------------------ mapa
const MAP_PALETTE = ["#2166ac", "#67a9cf", "#f2c14e", "#ef8a62", "#b2182b"]; // barato → caro
const CAT_PALETTE = ["#1f4fd1", "#e8590c", "#2b8a3e", "#ae3ec9", "#c92a2a"];
const NO_DATA = "#9aa5b1";
const COLOR_BY = {
  price: { label: "Precio", value: (d) => total(d, CUR), fmt: (v) => pmoney(v), step: VENTA ? 20_000_000 : 50000 },
  ppm2: { label: "Precio por m²", value: (d) => (sup(d) ? total(d, CUR) / sup(d) : null), fmt: (v) => (TERRENOS && UF ? ufM2(v) : pmoney(v)), step: TERRENOS ? 20_000 : VENTA ? 200_000 : 1000 },
  gc: { label: "Gastos comunes", value: (d) => d.common_expenses_clp ?? null, fmt: money, step: 10000 },
  bedrooms: { label: "Dormitorios", cat: (d) => (d.bedrooms == null ? null : d.bedrooms >= 4 ? "4+" : String(d.bedrooms)),
    names: { 0: "Estudio", 1: "1 dorm.", 2: "2 dorm.", 3: "3 dorm.", "4+": "4 o más" }, order: ["0", "1", "2", "3", "4+"] },
  source: { label: "Portal", cat: (d) => d.source, names: SOURCE_NAMES, order: Object.keys(SOURCE_NAMES) },
};
let refLayer, picking = false, legendClasses = [];

// Clases de la leyenda según los avisos visibles (quintiles redondeados)
function buildClasses(geo) {
  const cfg = COLOR_BY[MAPF.colorBy];
  if (cfg.cat) {
    const counts = {};
    geo.forEach((d) => { const k = cfg.cat(d) ?? "_"; counts[k] = (counts[k] || 0) + 1; });
    const keys = cfg.order.filter((k) => counts[k]);
    const cls = keys.map((k, i) => ({ id: k, label: cfg.names[k] || k, color: CAT_PALETTE[i % CAT_PALETTE.length], n: counts[k], test: (d) => cfg.cat(d) === k }));
    if (counts._) cls.push({ id: "_", label: "Sin dato", color: NO_DATA, n: counts._, test: (d) => cfg.cat(d) == null });
    return cls;
  }
  const vals = geo.map(cfg.value).filter((v) => v != null).sort((a, b) => a - b);
  const cls = [];
  if (vals.length) {
    const q = (p) => Math.round(vals[Math.min(vals.length - 1, Math.floor(p * vals.length))] / cfg.step) * cfg.step;
    const cuts = [...new Set([q(0.2), q(0.4), q(0.6), q(0.8)])].filter((c) => c > vals[0]);
    const edges = [-Infinity, ...cuts, Infinity];
    for (let i = 0; i < edges.length - 1; i++) {
      const lo = edges[i], hi = edges[i + 1];
      const label = lo === -Infinity ? `Hasta ${cfg.fmt(hi)}` : hi === Infinity ? `Más de ${cfg.fmt(lo)}` : `${cfg.fmt(lo)} a ${cfg.fmt(hi)}`;
      const color = MAP_PALETTE[Math.round(i * (MAP_PALETTE.length - 1) / Math.max(1, edges.length - 2))];
      cls.push({ id: String(i), label, color, n: 0, test: (d) => { const v = cfg.value(d); return v != null && v > lo && v <= hi; } });
    }
  }
  cls.push({ id: "_", label: "Sin dato", color: NO_DATA, n: 0, test: (d) => cfg.value(d) == null });
  geo.forEach((d) => { const c = cls.find((x) => x.test(d)); if (c) c.n++; });
  return cls.filter((c) => c.n);
}

// Puntos agrupados por cercanía. El grupo toma el color de la clase más frecuente de sus
// avisos (con "Colorear por precio", es un mapa de calor de precios). Sin la librería, sin grupos.
function makeMarkerLayer() {
  if (!MAPF.cluster || !L.markerClusterGroup) return L.layerGroup();
  return L.markerClusterGroup({
    maxClusterRadius: 45, disableClusteringAtZoom: 16, chunkedLoading: true, showCoverageOnHover: false,
    iconCreateFunction(cluster) {
      const kids = cluster.getAllChildMarkers(), counts = {};
      kids.forEach((k) => { const c = k.options.fillColor; counts[c] = (counts[c] || 0) + 1; });
      const color = Object.entries(counts).sort((a, b) => b[1] - a[1])[0][0];
      const n = kids.length, size = n < 10 ? 30 : n < 100 ? 36 : 44;
      return L.divIcon({ html: `<span style="background:${color}">${n}</span>`, className: "cluster", iconSize: [size, size] });
    },
  });
}

function initMap() {
  map = L.map("map", { preferCanvas: true, scrollWheelZoom: true }).setView(CFG.centro || [-33.44, -70.62], CFG.centro ? 11 : 12);
  // Mapa base de OpenStreetMap (sin clave), en gris para que resalten los colores.
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '© <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>',
    maxZoom: 19, className: "basemap",
  }).addTo(map);
  stationLayer = L.layerGroup().addTo(map);
  markerLayer = makeMarkerLayer().addTo(map);
  refLayer = L.layerGroup().addTo(map);

  const Panel = L.Control.extend({
    onAdd() {
      const div = L.DomUtil.create("div", "map-panel");
      div.innerHTML = `
        <button type="button" class="mp-toggle" aria-expanded="true">Capas y leyenda</button>
        <div class="mp-body">
          <label class="mp-row"><span>Colorear por</span>
            <select id="m-color">${Object.entries(COLOR_BY).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("")}</select>
          </label>
          <div id="m-legend" class="legend" role="group" aria-label="Leyenda: clic para mostrar u ocultar"></div>
          <p class="hint">Clic en una clase para ocultarla o mostrarla en el mapa.</p>
          <hr>
          <div class="ref">
            <button type="button" id="m-ref" class="btn ghost sm">Marcar mi punto</button>
            <select id="m-ref-radius" aria-label="Distancia desde mi punto">
              <option value="500">500 m</option><option value="1000">1 km</option><option value="2000">2 km</option>
              <option value="3000">3 km</option><option value="5000">5 km</option>
            </select>
          </div>
          <p class="hint" id="m-ref-hint">Tu trabajo, universidad o colegio: muestra solo lo que queda cerca.</p>
          <label class="check"><input type="checkbox" id="m-inview"> Filtrar también la lista por la zona visible</label>
          <label class="check"><input type="checkbox" id="m-stations" checked> Estaciones de metro</label>
          <label class="check"><input type="checkbox" id="m-cluster" checked> Agrupar puntos cercanos</label>
          <button type="button" id="m-fit" class="link">Centrar en los resultados</button>
        </div>`;
      L.DomEvent.disableClickPropagation(div);
      L.DomEvent.disableScrollPropagation(div);
      return div;
    },
  });
  new Panel({ position: "topright" }).addTo(map);

  const panel = $(".map-panel");
  // plegado al inicio cuando el mapa es chico (celular, pantalla baja o vista dividida)
  if (VIEW === "split" || window.matchMedia("(max-width: 900px), (max-height: 760px)").matches) panel.classList.add("collapsed");
  $(".mp-toggle", panel).addEventListener("click", () => {
    panel.classList.toggle("collapsed");
    $(".mp-toggle", panel).setAttribute("aria-expanded", String(!panel.classList.contains("collapsed")));
  });
  $("#m-color").addEventListener("change", (e) => { MAPF.colorBy = e.target.value; MAPF.hidden.clear(); renderMap(); saveHash(); });
  $("#m-legend").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-cls]"); if (!b) return;
    toggle(MAPF.hidden, b.dataset.cls); renderMap();
  });
  $("#m-stations").addEventListener("change", (e) => { MAPF.stations = e.target.checked; renderMap(); saveHash(); });
  $("#m-cluster").checked = MAPF.cluster;
  $("#m-cluster").addEventListener("change", (e) => {
    MAPF.cluster = e.target.checked;
    map.removeLayer(markerLayer); markerLayer = makeMarkerLayer().addTo(map);
    renderMap(); saveHash();
  });
  $("#m-inview").addEventListener("change", (e) => { MAPF.inView = e.target.checked; updateBounds(); apply(); });
  $("#m-ref").addEventListener("click", () => {
    if (MAPF.ref) { setRef(null); return; }
    picking = !picking; syncMapPanel();
  });
  $("#m-ref-radius").addEventListener("change", (e) => { MAPF.refRadius = Number(e.target.value); if (MAPF.ref) apply(); else drawRef(); });
  $("#m-fit").addEventListener("click", () => fitResults(true));
  map.on("click", (e) => { if (picking) { picking = false; setRef({ lat: e.latlng.lat, lon: e.latlng.lng }); } });
  map.on("moveend", debounce(() => { if (MAPF.inView) { updateBounds(); apply(); } }, 250));
  syncMapPanel();
}

// Al marcar "mi punto", un clic sobre un aviso o una estación también sirve (no abre su ventana)
function pickAt(e) {
  if (!picking) return false;
  map.closePopup();
  picking = false;
  setRef({ lat: e.latlng.lat, lon: e.latlng.lng });
  return true;
}

function updateBounds() {
  if (!map) return;
  const b = map.getBounds();
  MAPF.bounds = [[b.getSouth(), b.getWest()], [b.getNorth(), b.getEast()]];
}

function setRef(pt, silent = false) {
  MAPF.ref = pt ? { lat: +pt.lat.toFixed(5), lon: +pt.lon.toFixed(5) } : null;
  picking = false;
  drawRef(); syncMapPanel();
  if (!silent) apply();
}

function drawRef() {
  if (!refLayer) return;
  refLayer.clearLayers();
  if (!MAPF.ref) return;
  const ll = [MAPF.ref.lat, MAPF.ref.lon];
  L.circle(ll, { radius: MAPF.refRadius, color: "#1f2a37", weight: 1.5, dashArray: "6 4", fillOpacity: 0.04, interactive: false }).addTo(refLayer);
  const m = L.marker(ll, { draggable: true, title: "Mi punto (arrástralo para moverlo)",
    icon: L.divIcon({ className: "ref-pin", html: "<span></span>", iconSize: [22, 22], iconAnchor: [11, 11] }) }).addTo(refLayer);
  m.on("dragend", () => { const p = m.getLatLng(); setRef({ lat: p.lat, lon: p.lng }); });
}

function syncMapPanel() {
  if (!$("#m-color")) return;
  $("#m-color").value = MAPF.colorBy;
  $("#m-stations").checked = MAPF.stations;
  $("#m-inview").checked = MAPF.inView;
  $("#m-ref-radius").value = String(MAPF.refRadius);
  $("#m-ref").textContent = MAPF.ref ? "Quitar mi punto" : picking ? "Haz clic en el mapa…" : "Marcar mi punto";
  $("#m-ref").classList.toggle("active", picking);
  $("#map").classList.toggle("picking", picking);
  $("#m-ref-hint").textContent = MAPF.ref ? "Arrastra el punto para moverlo. La lista muestra la distancia a él."
    : picking ? "Haz clic donde trabajas o estudias." : "Tu trabajo, universidad o colegio: muestra solo lo que queda cerca.";
}

function fitResults(force) {
  const geo = FILTERED.filter((d) => d.lat != null);
  if (!geo.length || (mapFitted && !force)) return;
  // sin dejar que unos pocos avisos lejanos (Melipilla, Colina...) alejen todo el mapa
  const pct = (arr, p) => arr[Math.min(arr.length - 1, Math.floor(p * arr.length))];
  const lats = geo.map((d) => d.lat).sort((a, b) => a - b), lons = geo.map((d) => d.lon).sort((a, b) => a - b);
  const [lo, hi] = geo.length > 20 ? [0.03, 0.97] : [0, 1];
  map.fitBounds(L.latLngBounds([pct(lats, lo), pct(lons, lo)], [pct(lats, hi), pct(lons, hi)]).pad(0.08), { maxZoom: 15 });
  mapFitted = true;
}

function popupHtml(d) {
  const f = CUR, gcv = d.common_expenses_clp;
  const img = d.images && d.images[0] ? `<img src="${esc(d.images[0])}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  return `<div class="pop">${img}
    <strong class="pop-price">${d.project_units ? "Desde " : ""}${VENTA ? priceTxt(d) : money(d.price_clp)}</strong>
    <div class="pop-gc">${VAC ? `${PER[d.price_period] || ""}${d.guests ? ` · hasta ${d.guests} personas` : ""}` : VENTA ? (gcv ? `Gastos comunes ${money(gcv)}` : "") : gcv ? `+ ${money(gcv)} gastos comunes = <b>${money(d.price_clp + gcv)}</b>` : "Gastos comunes no informados"}</div>
    <div class="pop-title">${esc(d.title)}</div>
    <div class="pop-specs">${TERRENOS ? `${TIPO1[d.property_type] || ""}, ${d.area_total_m2 ? supTxt(d.area_total_m2) : "superficie no informada"}${d.area_total_m2 && UF ? ` · ${ufM2(d.price_clp / d.area_total_m2)}/m²` : ""}`
      : `${d.bedrooms === 0 ? "Estudio" : (d.bedrooms ?? "?") + " dorm."}, ${d.bathrooms ?? "?"} baños, ${d.area_useful_m2 ? Math.round(d.area_useful_m2) + " m²" : "? m²"}${d.floor != null ? `, piso ${d.floor}` : ""}`}</div>
    ${metroHtml(d)}${d._ref != null ? `<div class="metro">a ${distTxt(d._ref)} de tu punto</div>` : ""}
    <a class="btn primary" href="${esc(d.url)}" target="_blank" rel="noopener">Ver aviso en ${esc(srcName(d.source))} ${ICON_EXT}</a></div>`;
}

function renderMap() {
  if (typeof L === "undefined") { $("#map").innerHTML = '<div class="empty-state"><h2>El mapa no cargó</h2><p>Revisa tu conexión y recarga la página.</p></div>'; return; }
  if (!map) initMap();
  setTimeout(() => map.invalidateSize(), 0);
  const f = CUR;

  // estaciones
  stationLayer.clearLayers();
  if (MAPF.stations) {
    const picked = sel.lines.size || sel.stations.size;
    const cand = new Set(candidateStations());
    const radius = f.metroDist ?? (picked ? DEFAULT_METRO_RADIUS : null);
    (METRO.stations || []).forEach((s, i) => {
      const on = cand.has(i), live = s.live && s.live.length;
      const line = s.lines.find((l) => sel.lines.has(l)) || (live ? s.live : s.lines)[0];
      const color = METRO.lines[line] || "#666";
      L.circleMarker([s.lat, s.lon], { radius: on && picked ? 6 : 4, color: "#fff", weight: 1.5, fillColor: color, fillOpacity: on ? 1 : 0.3 })
        .bindTooltip(`Metro ${esc(s.name)} (${esc(s.lines.join(", "))})`).on("click", pickAt).addTo(stationLayer);
      if (on && radius && picked && cand.size <= 12) L.circle([s.lat, s.lon], { radius, color, weight: 1, fillOpacity: 0.04, interactive: false }).addTo(stationLayer);
    });
  }

  // departamentos, coloreados según la leyenda
  markerLayer.clearLayers();
  MARKERS.clear();
  const batch = [];
  const geo = FILTERED.filter((d) => d.lat != null);
  legendClasses = buildClasses(geo);
  let shownOnMap = 0;
  for (const d of geo) {
    const c = legendClasses.find((x) => x.test(d)) || { id: "_", color: NO_DATA };
    if (MAPF.hidden.has(c.id)) continue;
    shownOnMap++;
    const mk = L.circleMarker([d.lat, d.lon], { radius: 7, color: "#fff", weight: 1.5, fillColor: c.color, fillOpacity: 0.92 })
      .bindTooltip(`${VENTA ? priceTxt(d) : money(total(d, f))}${VAC && d.price_period ? ` ${PER[d.price_period]}` : ""}${TERRENOS ? (d.area_total_m2 ? ` · ${supTxt(d.area_total_m2)}` : "") : d.bedrooms != null ? ` · ${d.bedrooms === 0 ? "estudio" : d.bedrooms + "D"}` : ""}`, { direction: "top", offset: [0, -6] })
      .bindPopup(() => popupHtml(d), { maxWidth: 260, minWidth: 220 });
    batch.push(mk);
    MARKERS.set(d.url, mk);
    // en la vista dividida, al elegir un punto se marca su tarjeta en la lista
    mk.on("click", (e) => {
      if (pickAt(e)) return;
      $$(".card.hl").forEach((c) => c.classList.remove("hl"));
      const card = $(`.card[data-url="${CSS.escape(d.url)}"]`);
      if (card && VIEW === "split") { card.classList.add("hl"); card.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    });
  }
  if (markerLayer.addLayers) markerLayer.addLayers(batch); else batch.forEach((m) => m.addTo(markerLayer));
  $("#m-legend").innerHTML = legendClasses.map((c) =>
    `<button type="button" data-cls="${esc(c.id)}" class="${MAPF.hidden.has(c.id) ? "off" : ""}" aria-pressed="${!MAPF.hidden.has(c.id)}">
      <i style="background:${c.color}"></i><span>${esc(c.label)}</span><small>${fmt.format(c.n)}</small></button>`).join("")
    || '<p class="hint">No hay avisos con ubicación para estos filtros.</p>';
  drawRef();
  if (!MAPF.inView) fitResults(false);

  const missing = FILTERED.length - geo.length;
  $("#meta").dataset.base ||= $("#meta").textContent;
  $("#meta").textContent = `${fmt.format(shownOnMap)} en el mapa` +
    (missing ? `. ${fmt.format(missing)} avisos no traen ubicación y solo aparecen en la lista.` : ".");
}

// ------------------------------------------------------------------ personal: guardados, búsquedas, novedades
const missingFavs = () => FAV.urls().filter((u) => !ALL.some((d) => d.url === u)).length;

// "Nuevo" para esta persona: desde su visita anterior, o desde la última vez que abrió esta búsqueda guardada
function sinceDate() {
  const h = lastHash || location.hash;
  const saved = BUSQ.guardadas().find((b) => b.hash === h);
  if (saved) {
    if (!SEARCH_SEEN.has(h)) SEARCH_SEEN.set(h, BUSQ.visitar(h));
    return SEARCH_SEEN.get(h);
  }
  return PREV_VISIT;
}

// Parecidos a los guardados: misma comuna y dormitorios, precio ±15 %
function similarHtml() {
  const favs = ALL.filter((d) => FAV.has(d.url));
  if (!favs.length) return "";
  const out = ALL.filter((d) => !FAV.has(d.url) && favs.some((f) => f.comuna === d.comuna && f.bedrooms === d.bedrooms
    && Math.abs(d.price_clp - f.price_clp) <= 0.15 * f.price_clp)).sort((a, b) => (a._zr ?? 0) - (b._zr ?? 0)).slice(0, 6);
  return out.length ? `<h2 class="similar-title">Parecidos a tus guardados <small>misma comuna y dormitorios, precio parecido</small></h2>${out.map(card).join("")}` : "";
}

function bindPersonal() {
  $("#list").addEventListener("click", (e) => {
    const b = e.target.closest("[data-fav]"); if (!b) return;
    const d = ALL.find((x) => x.url === b.dataset.fav);
    const on = FAV.toggle(b.dataset.fav, d);
    b.setAttribute("aria-pressed", String(on));
    b.title = on ? "Quitar de guardados" : "Guardar";
    if (FLAGS.favs) apply(); else afterApply();
  });
  // filtros rápidos: atajos a controles que ya existen
  const set = (id, v) => { $(id).value = v; };
  syncQuick = Comun.chipsRapidos($("#quick"), [
    { id: "favs", label: "Guardados", activo: () => FLAGS.favs, alternar: () => { FLAGS.favs = !FLAGS.favs; } },
    { id: "nuevos", label: "Nuevos para ti", activo: () => FLAGS.nuevos, alternar: () => { FLAGS.nuevos = !FLAGS.nuevos; } },
    { id: "zona", label: "Bajo la mediana de su comuna", activo: () => FLAGS.zona, alternar: () => { FLAGS.zona = !FLAGS.zona; if (FLAGS.zona) $("#sort").value = "zona"; } },
    ...(VAC ? [
      { id: "noche", label: "Por noche", activo: () => $("#f-period").value === "noche", alternar: () => set("#f-period", $("#f-period").value === "noche" ? "" : "noche") },
      ...TIPOS.map(([v, label]) => ({ id: v, label, activo: () => $("#f-tipo").value === v, alternar: () => set("#f-tipo", $("#f-tipo").value === v ? "" : v) })),
      { id: "p6", label: "6+ personas", activo: () => $("#f-guests").value === "6", alternar: () => set("#f-guests", $("#f-guests").value === "6" ? "" : "6") },
      { id: "vi", label: "Costa de O'Higgins", activo: () => $("#f-region").value === "VI", alternar: () => set("#f-region", $("#f-region").value === "VI" ? "" : "VI") },
    ] : TERRENOS ? [
      { id: "uf2000", label: "Hasta UF 2.000", activo: () => digits($("#f-pmax").value) === 2000, alternar: () => set("#f-pmax", digits($("#f-pmax").value) === 2000 ? "" : fmt.format(2000)) },
      ...TIPOS.map(([v, label]) => ({ id: v, label, activo: () => $("#f-tipo").value === v, alternar: () => set("#f-tipo", $("#f-tipo").value === v ? "" : v) })),
      { id: "m5000", label: "5.000 m² o más", activo: () => $("#f-m2").value === "5000", alternar: () => set("#f-m2", $("#f-m2").value === "5000" ? "" : "5000") },
      { id: "v", label: "V Región", activo: () => $("#f-region").value === "V", alternar: () => set("#f-region", $("#f-region").value === "V" ? "" : "V") },
    ] : VENTA ? [
      { id: "uf4000", label: "Hasta UF 4.000", activo: () => digits($("#f-pmax").value) === 4000, alternar: () => set("#f-pmax", digits($("#f-pmax").value) === 4000 ? "" : fmt.format(4000)) },
      { id: "deptos", label: "Departamentos", activo: () => $("#f-tipo").value === "departamento", alternar: () => set("#f-tipo", $("#f-tipo").value === "departamento" ? "" : "departamento") },
      { id: "casas", label: "Casas", activo: () => $("#f-tipo").value === "casa", alternar: () => set("#f-tipo", $("#f-tipo").value === "casa" ? "" : "casa") },
      { id: "v", label: "V Región", activo: () => $("#f-region").value === "V", alternar: () => set("#f-region", $("#f-region").value === "V" ? "" : "V") },
    ] : [
      { id: "p500", label: "Hasta $500.000", activo: () => digits($("#f-pmax").value) === 500000, alternar: () => set("#f-pmax", digits($("#f-pmax").value) === 500000 ? "" : fmt.format(500000)) },
      ...(TIPOS ? TIPOS.map(([v, label]) => (
        { id: v, label, activo: () => $("#f-tipo").value === v, alternar: () => set("#f-tipo", $("#f-tipo").value === v ? "" : v) })) : []),
    ]),
    ...(TERRENOS || VAC ? [] : [{ id: "d2", label: "2+ dormitorios", activo: () => $("#f-bed").value === "2", alternar: () => set("#f-bed", $("#f-bed").value === "2" ? "" : "2") }]),
    ...(CFG.sinMetro ? [] : [{ id: "metro", label: "Metro a 10 min", activo: () => $("#f-metro-dist").value === "800", alternar: () => set("#f-metro-dist", $("#f-metro-dist").value === "800" ? "" : "800") }]),
    ...(TERRENOS ? [] : VAC ? ["sea_view", "pool", "bbq", "pets_allowed"] : VENTA ? ["parking", "storage"] : ["terrace", "pets_allowed", "parking"]).map((b) => ({
      id: b, label: FEATURES[b], activo: () => $(`[data-bool="${b}"]`).checked,
      alternar: () => { const c = $(`[data-bool="${b}"]`); c.checked = !c.checked; },
    })),
  ], apply);
  searchesDlg = Comun.dialogoBusquedas(BUSQ, () => ({ hash: lastHash, etiqueta: currentLabel(), total: FILTERED.length }), afterApply);
  $("#open-searches").addEventListener("click", () => searchesDlg.abrir());
  navSync = Comun.navInferior({
    list: () => { FLAGS.favs = false; setView("list"); apply(); },
    map: () => setView("map"),
    filters: () => openFilters(true),
    favs: () => { FLAGS.favs = !FLAGS.favs; if (VIEW === "map") setView("list"); apply(); window.scrollTo({ top: 0 }); },
    searches: () => searchesDlg.abrir(),
  });
  $("#news").addEventListener("click", (e) => {
    const b = e.target.closest("[data-news]"); if (!b) return;
    FLAGS.nuevos = b.dataset.news === "on"; apply();
  });
}

// Etiqueta legible de la búsqueda actual (los chips activos)
const currentLabel = () => $$("#active-chips .chip").map((c) => c.firstChild.textContent.trim()).join(" · ");
const recordRecent = debounce(() => { if (lastHash && currentLabel()) BUSQ.reciente(lastHash, currentLabel(), FILTERED.length); }, 4000);

function afterApply() {
  syncQuick();
  const nNew = SINCE ? FILTERED.filter((d) => d.first_seen > SINCE).length : 0;
  const saved = BUSQ.guardadas().some((b) => b.hash === lastHash);
  const news = $("#news");
  if (FLAGS.nuevos) {
    news.hidden = false;
    news.innerHTML = SINCE ? `Mostrando solo lo nuevo desde ${saved ? "la última vez que abriste esta búsqueda" : "tu última visita"} (${Comun.fecha(SINCE)}). <button type="button" class="link" data-news="off">Ver todos</button>`
      : `Es tu primera visita en este navegador: la próxima vez aquí verás lo nuevo. <button type="button" class="link" data-news="off">Ver todos</button>`;
  } else if (nNew && nNew < FILTERED.length) {
    news.hidden = false;
    news.innerHTML = `<b>${fmt.format(nNew)} ${nNew === 1 ? "aviso nuevo" : "avisos nuevos"}</b> desde ${saved ? "la última vez que abriste esta búsqueda" : "tu última visita"} (${Comun.fecha(SINCE)}). <button type="button" class="link" data-news="on">Ver solo esos</button>`;
  } else news.hidden = !RESPALDO;
  if (RESPALDO && !news.innerHTML.startsWith("No pudimos")) news.innerHTML = RESPALDO + (news.hidden ? "" : "<br>" + news.innerHTML);
  if (RESPALDO) news.hidden = false;
  if (FLAGS.favs && missingFavs()) {
    news.hidden = false;
    news.innerHTML = `${missingFavs()} de tus guardados ya no están publicados en los portales.`;
  }
  navSync(FLAGS.favs ? "favs" : VIEW === "map" ? "map" : "list", {
    filters: Number($("#filters-badge").textContent) || 0, favs: FAV.count(), searches: BUSQ.guardadas().length,
  });
  $("#searches-badge").hidden = !BUSQ.guardadas().length;
  $("#searches-badge").textContent = BUSQ.guardadas().length;
  recordRecent();
}

// ------------------------------------------------------------------ URL compartible
let lastHash = "";
function saveHash() {
  const p = new URLSearchParams();
  $$("#filters input, #filters select, #sort, #f-q").forEach((el) => {
    const k = el.id || el.dataset.bool;
    if (!k || el.closest("#f-comuna") || ["f-comuna-q", "f-station-q"].includes(k)) return;
    if (el.type === "checkbox") { if (el.checked !== DEFAULT_CHECKED.has(k)) p.set(k, el.checked ? 1 : 0); }
    else if (el.value && !(k === "sort" && el.value === "price")) p.set(k, el.value);
  });
  for (const [k, set] of Object.entries(sel)) if (set.size) p.set(k, [...set].join("|"));
  if (VIEW === "map") p.set("vista", "mapa");
  else if (VIEW === "split") p.set("vista", "dividida");
  else if (WIDE()) p.set("vista", "lista");  // en pantallas anchas la vista por defecto es la dividida
  if (MAPF.colorBy !== "price") p.set("color", MAPF.colorBy);
  if (MAPF.ref) { p.set("punto", `${MAPF.ref.lat},${MAPF.ref.lon}`); p.set("radio", MAPF.refRadius); }
  if (MAPF.stations !== !CFG.sinMetro) p.set("estaciones", MAPF.stations ? 1 : 0);
  for (const [k, v] of Object.entries(FLAGS)) if (v) p.set(k === "favs" ? "guardados" : k === "zona" ? "bajo-zona" : "nuevos", 1);
  if (!MAPF.cluster) p.set("agrupar", 0);
  lastHash = p.toString() ? "#" + p.toString() : "";
  history.replaceState(null, "", lastHash || location.pathname + location.search);
}
function restoreFromHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  $$("#filters input, #filters select, #sort, #f-q").forEach((el) => {
    const k = el.id || el.dataset.bool;
    if (!k || !p.has(k) || el.closest("#f-comuna")) return;
    if (el.type === "checkbox") el.checked = p.get(k) === "1";
    else el.value = p.get(k);
  });
  for (const k of Object.keys(sel)) if (p.has(k)) p.get(k).split("|").filter(Boolean).forEach((v) => sel[k].add(v));
  if (COLOR_BY[p.get("color")]) MAPF.colorBy = p.get("color");
  if (p.get("radio")) MAPF.refRadius = Number(p.get("radio")) || 2000;
  if (p.get("punto")) { const [lat, lon] = p.get("punto").split(",").map(Number); if (lat && lon) MAPF.ref = { lat, lon }; }
  MAPF.stations = p.has("estaciones") ? p.get("estaciones") !== "0" : !CFG.sinMetro;
  MAPF.cluster = p.get("agrupar") !== "0";
  FLAGS.favs = p.get("guardados") === "1"; FLAGS.nuevos = p.get("nuevos") === "1"; FLAGS.zona = p.get("bajo-zona") === "1";
  // abre los grupos plegados que traen filtros activos desde el link
  setTimeout(() => $$("details.fold, details.more-inline").forEach((d) => {
    const active = $$("input[type=checkbox]", d).some((i) => i.checked !== DEFAULT_CHECKED.has(i.id)) || $$("select", d).some((x) => x.value);
    if (active) d.open = true;
  }), 0);
  const v = { mapa: "map", dividida: "split", lista: "list" }[p.get("vista")];
  if (v) VIEW = v === "split" && !WIDE() ? "list" : v;
}

window.resetFilters = resetFilters;
init();
