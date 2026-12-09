// Arriendo Santiago — lógica de la página (sin frameworks).
// Carga data/listings.json, data/metro.json y data/meta.json y filtra todo en el navegador.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const fmt = new Intl.NumberFormat("es-CL");
const PAGE = 48;
const DEFAULT_METRO_RADIUS = 1000;  // radio si se eligen líneas/estaciones sin distancia
const WALK_M_PER_MIN = 80 / 1.3;    // 80 m/min a pie, +30 % porque las calles no son línea recta
const SOURCE_NAMES = { portalinmobiliario: "Portal Inmobiliario", yapo: "Yapo", chilepropiedades: "Chilepropiedades" };
const FEATURES = {
  terrace: "Terraza", washer_connection: "Conexión lavadora", heating: "Calefacción", fridge: "Refrigerador",
  parking: "Estacionamiento", storage: "Bodega", furnished: "Amoblado", pets_allowed: "Acepta mascotas",
  elevator: "Ascensor", concierge: "Conserjería", pool: "Piscina", gym: "Gimnasio", bbq: "Quincho",
  laundry: "Lavandería", direct_owner: "Trato directo",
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
  stations: true,     // mostrar estaciones de metro
};
const sel = { comunas: new Set(), lines: new Set(), stations: new Set() };

// ------------------------------------------------------------------ utilidades
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const norm = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const money = (n) => "$" + fmt.format(Math.round(n));
const srcName = (s) => SOURCE_NAMES[s] || s;
const digits = (v) => { const d = String(v || "").replace(/\D/g, ""); return d === "" ? null : Number(d); };
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const ICON_EXT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>';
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
  try {
    const [data, meta, metro] = await Promise.all([
      fetch("data/listings.json", { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }),
      fetch("data/meta.json", { cache: "no-cache" }).then((r) => r.json()).catch(() => null),
      fetch("data/metro.json").then((r) => r.json()).catch(() => METRO),
    ]);
    METRO = metro;
    ALL = data.filter((d) => d.active !== false && d.price_clp);
    FIRST_DAY = ALL.reduce((m, d) => (d.first_seen && d.first_seen < m ? d.first_seen : m), "9999");
    showMeta(meta);
  } catch (e) {
    $("#count").textContent = "No se pudieron cargar los avisos";
    $("#list").innerHTML = `<div class="empty-state"><h2>Los datos no están disponibles</h2><p>Recarga la página en unos minutos. Si el problema sigue, revisa que exista docs/data/listings.json.</p></div>`;
    return;
  }
  precomputeMetro();
  buildComunas();
  buildMetro();
  buildSources();
  bindControls();
  restoreFromHash();
  apply();
}

function showMeta(meta) {
  if (!meta) return;
  const when = new Date(meta.updated_at).toLocaleDateString("es-CL", { day: "numeric", month: "long", year: "numeric" });
  const sources = Object.entries(meta.sources || {}).filter(([, v]) => v.ok).map(([k, v]) => v.label || srcName(k));
  const list = sources.length > 1 ? `${sources.slice(0, -1).join(", ")} y ${sources.at(-1)}` : sources[0];
  $("#meta").textContent = `Actualizado el ${when}${list ? `, desde ${list}` : ""}. UF a ${money(meta.uf)}.`;
}

// ------------------------------------------------------------------ metro
function precomputeMetro() {
  const st = METRO.stations || [], fut = METRO.future_lines || {};
  st.forEach((s, i) => { s.live = s.lines.filter((l) => !(l in fut)); if (s.live.length) OPER.push(i); });
  for (const d of ALL) {
    if (d.lat != null && d.lon != null && OPER.length) {
      let best = -1, bestD = Infinity;
      for (const i of OPER) { const v = haversine(d.lat, d.lon, st[i].lat, st[i].lon); if (v < bestD) { bestD = v; best = i; } }
      d._near = { station: st[best], dist: bestD };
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
  $("#f-q").addEventListener("input", debounce(apply, 200));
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

  // hoja de filtros en móvil
  $("#open-filters").addEventListener("click", () => openFilters(true));
  $$(".close-filters").forEach((b) => b.addEventListener("click", () => openFilters(false)));
  $(".scrim").addEventListener("click", () => openFilters(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") openFilters(false); });

  // chips de filtros activos
  $("#active-chips").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-clear]"); if (!b) return;
    clearOne(b.dataset.clear, b.dataset.v); apply();
  });
  window.addEventListener("hashchange", () => { if (location.hash !== lastHash) { clearAll(); restoreFromHash(); apply(); } });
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
function readFilters() {
  const num = (id) => { const v = $(id).value; return v === "" ? null : Number(v); };
  return {
    q: norm($("#f-q").value.trim()),
    pmin: digits($("#f-pmin").value), pmax: digits($("#f-pmax").value),
    gc: $("#f-gc").checked, gcmax: digits($("#f-gcmax").value), orient: $("#f-orient").value,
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
  const ok = (v, cond) => (v == null ? f.unk : cond(v));

  FILTERED = ALL.filter((d) => {
    d._m = null; d._ref = null;
    if (sel.comunas.size && !sel.comunas.has(d.comuna)) return false;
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
    if (f.m2 != null && !ok(d.area_useful_m2, (v) => v >= f.m2)) return false;
    if (f.floor != null && !ok(d.floor, (v) => v >= f.floor)) return false;
    for (const b of f.bools) { const v = has[b](d); if (v === false || (v == null && !f.unk)) return false; }
    if (f.kitchen && !ok(d.kitchen_type, (v) => v === f.kitchen)) return false;
    if (f.gcmax != null && !ok(d.common_expenses_clp, (v) => v <= f.gcmax)) return false;
    if (f.orient && !ok(d.orientation, ORIENT[f.orient])) return false;
    if (f.source && d.source !== f.source) return false;
    if (f.onlyNew && !isNew(d)) return false;
    if (f.q && !(d._text ||= norm(`${d.title} ${d.description || ""} ${d.address || ""} ${d.comuna || ""} ${d._near?.station.name || ""}`)).includes(f.q)) return false;
    if (radius != null) {
      const m = metroMatch(d, cand, radius, f.metroText);
      if (!m) return false;
      d._m = m;
    }
    return true;
  });

  const metroDist = (d) => (d._m || d._near)?.dist ?? Infinity;
  const key = {
    price: (d) => total(d, f), "-price": (d) => -total(d, f),
    ppm2: (d) => (d.area_useful_m2 ? total(d, f) / d.area_useful_m2 : Infinity),
    "-area": (d) => -(d.area_useful_m2 || 0),
    metro: metroDist,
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
  saveHash();
  render();
}

// ------------------------------------------------------------------ chips de filtros activos
function renderActiveChips(f, radius, picked) {
  const chips = [];
  const add = (label, key, v = "") => chips.push(`<span class="chip">${esc(label)}<button type="button" data-clear="${key}" data-v="${esc(v)}" aria-label="Quitar ${esc(label)}">×</button></span>`);
  if (f.q) add(`"${$("#f-q").value.trim()}"`, "q");
  sel.comunas.forEach((c) => add(c, "comuna", c));
  if (f.pmin != null || f.pmax != null) add(`${f.pmin != null ? "desde " + money(f.pmin) : ""}${f.pmin != null && f.pmax != null ? " " : ""}${f.pmax != null ? "hasta " + money(f.pmax) : ""}`, "price");
  if (f.bed != null) add(f.bed === 0 ? "Estudio o más" : `${f.bed}+ dormitorios`, "bed");
  if (f.bath != null) add(`${f.bath}+ baños`, "bath");
  if (f.m2 != null) add(`${f.m2}+ m²`, "m2");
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
  $("#active-chips").innerHTML = chips.join("") + (chips.length > 1 ? '<button type="button" class="link clear" data-clear="all">Limpiar todo</button>' : "");
  const n = chips.length;
  $("#filters-badge").hidden = !n; $("#filters-badge").textContent = n;
}

function clearOne(key, v) {
  const set = (id, val = "") => { $(id).value = val; };
  switch (key) {
    case "q": set("#f-q"); break;
    case "comuna": sel.comunas.delete(v); break;
    case "price": set("#f-pmin"); set("#f-pmax"); break;
    case "bed": set("#f-bed"); break;
    case "bath": set("#f-bath"); break;
    case "m2": set("#f-m2"); break;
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
function resetFilters() { clearAll(); apply(); }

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
  const where = m.dist != null ? `<span class="far">${distTxt(m.dist)}, ${walkTxt(m.dist)}</span>` : '<span class="far">cerca, según el aviso</span>';
  return `<div class="metro">${lineTags(lines)}<b>${esc(m.station.name)}</b>${where}</div>`;
}

const spec = (v, label, suf = "") => `<span${v == null ? ' class="unk"' : ""}>${v == null ? "?" : esc(v) + suf}<em>${label}</em></span>`;
const feat = (label, v) => (v == null ? "" : `<span class="feat${v ? "" : " no"}">${esc(label)}</span>`);
function buildingFeats(d) {
  const items = [["elevator", "Ascensor"], ["concierge", "Conserjería"], ["pool", "Piscina"], ["gym", "Gimnasio"],
    ["bbq", "Quincho"], ["laundry", "Lavandería"]].filter(([k]) => d[k] === true).map(([, l]) => l);
  const owner = d.direct_owner ? '<span class="feat owner">Trato directo</span>' : "";
  if (!items.length && !owner) return "";
  return `<div class="feats bld">${owner}${items.length ? `<span class="bld-label">Edificio:</span> ${items.map((l) => `<span class="feat">${l}</span>`).join("")}` : ""}</div>`;
}

function card(d) {
  const f = CUR;
  const fresh = isNew(d);
  const img = d.images && d.images[0]
    ? `<img loading="lazy" decoding="async" src="${esc(d.images[0])}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">`
    : "";
  const uf = d.currency === "UF" ? `<small>UF ${fmt.format(d.price)}</small>` : "";
  const shownPrice = total(d, f);
  const gcv = d.common_expenses_clp;
  const costs = gcv
    ? (f.gc ? `<div class="costs">Arriendo ${money(d.price_clp)} + gastos comunes ${money(gcv)}</div>`
            : `<div class="costs">+ ${money(gcv)} gastos comunes <b>= ${money(d.price_clp + gcv)} al mes</b></div>`)
    : '<div class="costs unk">Gastos comunes no informados</div>';
  const bed = d.bedrooms === 0 ? "Estudio" : d.bedrooms;
  const heating = d.heating && d.heating !== "sin calefacción" ? `Calefacción ${d.heating.replace("sí (tipo no especificado)", "")}`.trim() : null;
  const others = (d.also_in || []).map((o) => `<a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(srcName(o.source))}</a>`).join("");
  return `<article class="card">
    <a class="photo" href="${esc(d.url)}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">
      <span class="noimg">${ICON_HOME}</span>${img}${fresh ? '<span class="tag-new">Nuevo</span>' : ""}
    </a>
    <div class="card-body">
      <div class="price">${d.project_units ? "<small>Desde</small>" : ""}<strong>${money(shownPrice)}</strong>${f.gc && gcv ? "<small>total con gastos comunes</small>" : ""}${uf}</div>
      ${costs}
      <h2 class="title">${esc(d.title)}</h2>
      <div class="addr">${esc([d.address, d.comuna && !(d.address || "").includes(d.comuna) ? d.comuna : null].filter(Boolean).join(", "))}</div>
      ${metroHtml(d)}
      ${d._ref != null ? `<div class="metro"><span class="pin">●</span> a ${distTxt(d._ref)} de tu punto</div>` : ""}
      <div class="specs">${spec(bed, "dorm.")}${spec(d.bathrooms, "baños")}${spec(d.area_useful_m2 != null ? Math.round(d.area_useful_m2) : null, "útiles", " m²")}${spec(d.floor, "piso")}</div>
      <div class="feats">
        ${feat("Terraza", d.terrace)}${feat("Conexión lavadora", d.washer_connection)}
        ${heating ? feat(heating, true) : feat("Calefacción", d.heating === "sin calefacción" ? false : null)}
        ${feat("Refrigerador", d.fridge)}${d.kitchen_type ? feat("Cocina " + d.kitchen_type, true) : ""}
        ${d.stove_type ? feat(d.stove_type.startsWith("encimera") ? d.stove_type[0].toUpperCase() + d.stove_type.slice(1) : "Encimera " + d.stove_type.replace(/^gas$/, "a gas"), true) : ""}
        ${d.parking != null ? feat(d.parking > 1 ? `${d.parking} estacionamientos` : "Estacionamiento", d.parking > 0) : ""}
        ${feat("Bodega", d.storage)}${feat("Amoblado", d.furnished)}${feat("Mascotas", d.pets_allowed)}
        ${d.orientation ? feat("Orientación " + d.orientation, true) : ""}
        ${d.project_units ? feat(`Edificio con ${d.project_units} ${d.project_units === 1 ? "unidad disponible" : "unidades disponibles"}`, true) : ""}
      </div>
      ${buildingFeats(d)}
      <div class="card-foot">
        <a class="btn primary" href="${esc(d.url)}" target="_blank" rel="noopener" aria-label="Ver aviso original en ${esc(srcName(d.source))}">Ver aviso original ${ICON_EXT}</a>
        <div class="src">En ${esc(srcName(d.source))}${others ? `. También en ${others}` : ""}</div>
      </div>
    </div>
  </article>`;
}

// ------------------------------------------------------------------ dibujar
function render() {
  const n = FILTERED.length;
  $("#count").textContent = n === 1 ? "1 departamento" : `${fmt.format(n)} departamentos`;
  $("#apply-mobile").textContent = n ? `Ver ${fmt.format(n)} ${n === 1 ? "resultado" : "resultados"}` : "Sin resultados";
  if (!$("#map").hidden) { renderMap(); return; }
  if ($("#meta").dataset.base) $("#meta").textContent = $("#meta").dataset.base;
  if (!ALL.length) {
    $("#count").textContent = "Aún no hay avisos";
    $("#list").innerHTML = `<div class="empty-state"><h2>Los avisos se están reuniendo</h2>
      <p>La primera actualización recorre los portales y tarda unas horas. Vuelve a cargar la página más tarde.</p></div>`;
    $("#more").hidden = true;
    return;
  }
  if (!n) {
    $("#list").innerHTML = `<div class="empty-state"><h2>Ningún departamento cumple todos los filtros</h2>
      <p>Quita alguno de los filtros de arriba o amplía la distancia al metro.</p>
      <button type="button" class="btn ghost" onclick="resetFilters()">Limpiar filtros</button></div>`;
    $("#more").hidden = true;
    return;
  }
  $("#list").innerHTML = FILTERED.slice(0, shown).map(card).join("");
  $("#more").hidden = shown >= n;
  if (!$("#more").hidden) $("#more").textContent = `Mostrar más (${fmt.format(n - shown)} restantes)`;
}

function setView(v) {
  $$(".view-toggle button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === v)));
  $("#map").hidden = v !== "map";
  $("#list").hidden = v === "map";
  $("#more").hidden = true;
  window.scrollTo({ top: 0 });
  render();
  saveHash();
}

// ------------------------------------------------------------------ mapa
const MAP_PALETTE = ["#2166ac", "#67a9cf", "#f2c14e", "#ef8a62", "#b2182b"]; // barato → caro
const CAT_PALETTE = ["#1f4fd1", "#e8590c", "#2b8a3e", "#ae3ec9", "#c92a2a"];
const NO_DATA = "#9aa5b1";
const COLOR_BY = {
  price: { label: "Precio", value: (d) => total(d, CUR), fmt: money, step: 50000 },
  ppm2: { label: "Precio por m²", value: (d) => (d.area_useful_m2 ? total(d, CUR) / d.area_useful_m2 : null), fmt: money, step: 1000 },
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

function initMap() {
  map = L.map("map", { preferCanvas: true, scrollWheelZoom: true }).setView([-33.44, -70.62], 12);
  // Mapa base de OpenStreetMap (sin clave), en gris para que resalten los colores.
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '© <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>',
    maxZoom: 19, className: "basemap",
  }).addTo(map);
  stationLayer = L.layerGroup().addTo(map);
  markerLayer = L.layerGroup().addTo(map);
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
          <button type="button" id="m-fit" class="link">Centrar en los resultados</button>
        </div>`;
      L.DomEvent.disableClickPropagation(div);
      L.DomEvent.disableScrollPropagation(div);
      return div;
    },
  });
  new Panel({ position: "topright" }).addTo(map);

  const panel = $(".map-panel");
  if (window.matchMedia("(max-width: 900px)").matches) panel.classList.add("collapsed");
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
    <strong class="pop-price">${d.project_units ? "Desde " : ""}${money(d.price_clp)}</strong>
    <div class="pop-gc">${gcv ? `+ ${money(gcv)} gastos comunes = <b>${money(d.price_clp + gcv)}</b>` : "Gastos comunes no informados"}</div>
    <div class="pop-title">${esc(d.title)}</div>
    <div class="pop-specs">${d.bedrooms === 0 ? "Estudio" : (d.bedrooms ?? "?") + " dorm."}, ${d.bathrooms ?? "?"} baños, ${d.area_useful_m2 ? Math.round(d.area_useful_m2) + " m²" : "? m²"}${d.floor != null ? `, piso ${d.floor}` : ""}</div>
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
        .bindTooltip(`Metro ${esc(s.name)} (${esc(s.lines.join(", "))})`).addTo(stationLayer);
      if (on && radius && picked && cand.size <= 12) L.circle([s.lat, s.lon], { radius, color, weight: 1, fillOpacity: 0.04, interactive: false }).addTo(stationLayer);
    });
  }

  // departamentos, coloreados según la leyenda
  markerLayer.clearLayers();
  const geo = FILTERED.filter((d) => d.lat != null);
  legendClasses = buildClasses(geo);
  let shownOnMap = 0;
  for (const d of geo) {
    const c = legendClasses.find((x) => x.test(d)) || { id: "_", color: NO_DATA };
    if (MAPF.hidden.has(c.id)) continue;
    shownOnMap++;
    L.circleMarker([d.lat, d.lon], { radius: 7, color: "#fff", weight: 1.5, fillColor: c.color, fillOpacity: 0.92 })
      .bindTooltip(`${money(total(d, f))}${d.bedrooms != null ? ` · ${d.bedrooms === 0 ? "estudio" : d.bedrooms + "D"}` : ""}`, { direction: "top", offset: [0, -6] })
      .bindPopup(() => popupHtml(d), { maxWidth: 260, minWidth: 220 })
      .addTo(markerLayer);
  }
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
  if (!$("#map").hidden) p.set("vista", "mapa");
  if (MAPF.colorBy !== "price") p.set("color", MAPF.colorBy);
  if (MAPF.ref) { p.set("punto", `${MAPF.ref.lat},${MAPF.ref.lon}`); p.set("radio", MAPF.refRadius); }
  if (!MAPF.stations) p.set("estaciones", 0);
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
  MAPF.stations = p.get("estaciones") !== "0";
  if (p.get("vista") === "mapa") setTimeout(() => setView("map"), 0);
}

window.resetFilters = resetFilters;
init();
