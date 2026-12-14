// Autos — lógica de la página (sin frameworks).
// Carga data/autos.json y data/meta.json y filtra todo en el navegador.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const fmt = new Intl.NumberFormat("es-CL");
const PAGE = 48;
const THIS_YEAR = new Date().getFullYear();
const TRANSFER_TAX = 0.015;   // impuesto a la transferencia: 1,5 % del mayor valor entre precio y tasación fiscal
const REGISTRY_FEE = 36030;   // arancel de inscripción del Registro Civil (aprox.; se reajusta cada año)
const DEAL_BAND = 0.05;       // ±5 % de la mediana se considera "en línea"
const HIGH_KM_YEAR = 25000;   // sobre esto, el uso anual es alto
const SOURCE_NAMES = { chileautos: "Chileautos", yapo: "Yapo", mercadolibre: "Mercado Libre", kavak: "Kavak",
  autocorp: "Autocorp Seminuevos", derco: "Derco" };  // los nombres de portales nuevos llegan en meta.json
const FEATURES = {
  single_owner: "Único dueño", maintenance_ok: "Mantenciones al día", papers_ok: "Papeles al día",
  no_crash: "Sin choques", warranty: "Con garantía", financing: "Financiamiento", trade_in: "Recibe tu auto",
  air_conditioning: "Aire acondicionado", rear_camera: "Cámara de retroceso", parking_sensors: "Sensores de estacionamiento",
  carplay: "CarPlay / Android Auto", leather: "Tapiz de cuero", sunroof: "Techo solar", alloy_wheels: "Llantas de aleación",
};
const BODY_NAMES = { "pick-up": "Camioneta", suv: "SUV", "sedán": "Sedán", hatchback: "Hatchback", "station wagon": "Station wagon",
  minivan: "Minivan", "coupé": "Coupé", "furgón": "Furgón", convertible: "Convertible" };
const DEFAULT_CHECKED = new Set(["f-unknown", "f-dedup", "f-catalog"]);
const MANUAL_INPUTS = new Set(["f-brand-q", "f-model-q", "f-pmin", "f-pmax", "f-ymin", "f-ymax"]);

let ALL = [], FILTERED = [], shown = PAGE, CUR = null, FIRST_DAY = "";
const sel = { brands: new Set(), models: new Set(), fuel: new Set(), body: new Set() };
const COMPARE = new Map();

// ------------------------------------------------------------------ utilidades
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const norm = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const money = (n) => "$" + fmt.format(Math.round(n));
const srcName = (s) => SOURCE_NAMES[s] || s;
const digits = (v) => { const d = String(v || "").replace(/\D/g, ""); return d === "" ? null : Number(d); };
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const toggle = (set, v) => (set.has(v) ? set.delete(v) : set.add(v));
const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const modelKey = (d) => (d.brand && d.model ? `${d.brand}|${d.model.split(" ")[0]}` : null);
const ICON_EXT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>';
const ICON_CAR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 16v-4l2.5-5h13L21 12v4z"/><circle cx="7.5" cy="16.5" r="2"/><circle cx="16.5" cy="16.5" r="2"/></svg>';

// costo de compra (sin la tasación fiscal, el impuesto es un mínimo: se calcula sobre el precio)
const transferCost = (price, fiscal = 0) => Math.round(Math.max(price, fiscal || 0) * TRANSFER_TAX) + REGISTRY_FEE;
const buyCost = (d) => (d.condition === "nuevo" ? d.price_clp : d.price_clp + transferCost(d.price_clp));
const dealRatio = (d) => (d.ref_price ? d.price_clp / d.ref_price - 1 : null);
const kmYear = (d) => (d.km != null && d.year ? Math.round(d.km / Math.max(1, THIS_YEAR - d.year + (d.year >= THIS_YEAR ? 1 : 0))) : null);
const weekAgo = () => new Date(Date.now() - 8 * 864e5).toISOString().slice(0, 10);
const isNew = (d) => d.first_seen > FIRST_DAY && d.first_seen >= weekAgo();
const carName = (d) => [d.brand, d.model].filter(Boolean).join(" ") || d.title;

// ------------------------------------------------------------------ inicio
async function init() {
  $("#list").innerHTML = Array.from({ length: 6 }, () => '<div class="skeleton" aria-hidden="true"></div>').join("");
  bindGuide();
  let meta = null;
  try {
    const r = await fetch("data/autos.json", { cache: "no-cache" });
    if (r.status === 404) ALL = [];
    else if (!r.ok) throw new Error(r.status);
    else ALL = (await r.json()).filter((d) => d.active !== false && d.price_clp);
    meta = await fetch("data/meta.json", { cache: "no-cache" }).then((x) => (x.ok ? x.json() : null)).catch(() => null);
  } catch (e) {
    $("#count").textContent = "No se pudieron cargar los autos";
    $("#list").setAttribute("aria-busy", "false");
    $("#list").innerHTML = `<div class="empty-state"><h2>No pudimos cargar los autos</h2>
      <p>Puede ser un problema de conexión. Vuelve a intentarlo en unos segundos.</p>
      <button type="button" class="btn ghost" onclick="location.reload()">Reintentar</button></div>`;
    return;
  }
  FIRST_DAY = ALL.reduce((m, d) => (d.first_seen && d.first_seen < m ? d.first_seen : m), "9999");
  ALL.forEach((d) => {
    d._hay = norm([d.title, d.brand, d.model, d.version, d.year, d.fuel, d.transmission, d.body, d.region, d.city, d.seller, d.color].join(" "));
    d._mk = modelKey(d);
  });
  showMeta(meta);
  buildBrands();
  buildModels();
  buildSelect("#f-region", ALL.map((d) => d.region), (a, b) => a.localeCompare(b, "es"));
  buildSelect("#f-source", ALL.map((d) => d.source), null, srcName);
  bindControls();
  restoreFromHash();
  apply();
}

function showMeta(meta) {
  if (!meta) return;
  Object.entries(meta.sources || {}).forEach(([k, v]) => { if (v.label) SOURCE_NAMES[k] = v.label; });
  const when = new Date(meta.updated_at).toLocaleDateString("es-CL", { day: "numeric", month: "long", year: "numeric" });
  const sources = Object.entries(meta.sources || {}).filter(([, v]) => v.ok).map(([k, v]) => v.label || srcName(k));
  const list = sources.length > 1 ? `${sources.slice(0, -1).join(", ")} y ${sources.at(-1)}` : sources[0];
  $("#meta").textContent = `Avisos recopilados semanalmente${list ? ` desde ${list}` : ""}. Actualizado el ${when}.`;
  if (list) $("#foot-sources").textContent = list;
  $("#foot-updated").textContent = `Última actualización: ${when}.`;
}

function counts(values) {
  const c = {};
  values.forEach((v) => { if (v) c[v] = (c[v] || 0) + 1; });
  return c;
}

function buildSelect(id, values, sort, label = (x) => x) {
  const c = counts(values);
  const keys = Object.keys(c).sort(sort || ((a, b) => c[b] - c[a]));
  $(id).insertAdjacentHTML("beforeend", keys.map((k) => `<option value="${esc(k)}">${esc(label(k))} (${fmt.format(c[k])})</option>`).join(""));
}

function buildBrands() {
  const c = counts(ALL.map((d) => d.brand));
  const names = Object.keys(c).sort((a, b) => c[b] - c[a] || a.localeCompare(b, "es"));
  $("#f-brand").innerHTML = names.map((b) =>
    `<label data-k="${esc(norm(b))}"><input type="checkbox" value="${esc(b)}"><span>${esc(b)}</span><small>${fmt.format(c[b])}</small></label>`).join("")
    + `<p class="empty"${names.length ? " hidden" : ""}>${names.length ? "Ninguna marca coincide." : "Sin marcas todavía."}</p>`;
  $("#f-brand").addEventListener("change", (e) => {
    if (e.target.checked) sel.brands.add(e.target.value); else sel.brands.delete(e.target.value);
    buildModels(); apply();
  });
  $("#f-brand-q").addEventListener("input", (e) => {
    const q = norm(e.target.value.trim());
    let any = false;
    $$("#f-brand label").forEach((l) => { l.hidden = !!q && !l.dataset.k.includes(q); any ||= !l.hidden; });
    $("#f-brand .empty").hidden = any || !ALL.length;
  });
}

// Los modelos que sugiere el buscador dependen de las marcas elegidas
function buildModels() {
  const pool = sel.brands.size ? ALL.filter((d) => sel.brands.has(d.brand)) : ALL;
  const c = counts(pool.map((d) => d._mk));
  const keys = Object.keys(c).sort((a, b) => c[b] - c[a]).slice(0, 400);
  $("#models-dl").innerHTML = keys.map((k) => `<option value="${esc(k.replace("|", " "))}">${fmt.format(c[k])} avisos</option>`).join("");
}

// ------------------------------------------------------------------ controles
function bindControls() {
  $$("#filters input, #filters select, #sort")
    .filter((el) => !el.closest("#f-brand, #f-fuel, #f-body") && !MANUAL_INPUTS.has(el.id) && el.type !== "hidden")
    .forEach((el) => el.addEventListener("change", apply));
  $("#f-q").addEventListener("input", debounce(apply, 250));
  $("#search-form").addEventListener("submit", (e) => { e.preventDefault(); apply(); $("#results").focus({ preventScroll: true }); });

  for (const id of ["#f-pmin", "#f-pmax"]) {
    const el = $(id);
    el.addEventListener("input", debounce(() => { const n = digits(el.value); el.value = n == null ? "" : fmt.format(n); apply(); }, 350));
  }
  ["#f-ymin", "#f-ymax"].forEach((id) => $(id).addEventListener("input", debounce(apply, 400)));

  for (const [box, set] of [["#f-fuel", sel.fuel], ["#f-body", sel.body]]) {
    $(box).addEventListener("change", (e) => { if (e.target.checked) set.add(e.target.value); else set.delete(e.target.value); apply(); });
  }

  const pickModel = () => {
    const input = $("#f-model-q"), q = norm(input.value.trim());
    if (!q) return;
    const k = [...new Set(ALL.map((d) => d._mk).filter(Boolean))].find((x) => norm(x.replace("|", " ")) === q);
    if (k) { sel.models.add(k); input.value = ""; apply(); }
  };
  $("#f-model-q").addEventListener("change", pickModel);
  $("#f-model-q").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); pickModel(); } });

  $$(".seg").forEach((seg) => {
    const target = $("#" + seg.dataset.seg);
    seg.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      target.value = b.dataset.v; syncSeg(); apply();
    });
  });

  $("#reset").addEventListener("click", resetFilters);
  $("#more").addEventListener("click", () => { shown += PAGE; render(); });
  bindCompare();
  $("#list").addEventListener("change", (e) => { if (e.target.matches(".cmp input")) toggleCompare(e.target.value, e.target.checked, e.target); });

  $("#open-filters").addEventListener("click", () => openFilters(true));
  $$(".close-filters").forEach((b) => b.addEventListener("click", () => openFilters(false)));
  $(".scrim").addEventListener("click", () => openFilters(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") openFilters(false); });
  $("#notice").addEventListener("click", (e) => { if (e.target.closest("[data-act=strict]")) { $("#f-unknown").checked = false; apply(); } });

  const clearHandler = (e) => {
    const b = e.target.closest("button[data-clear]"); if (!b) return;
    clearOne(b.dataset.clear, b.dataset.v); apply();
  };
  $("#active-chips").addEventListener("click", clearHandler);
  $("#list").addEventListener("click", clearHandler);
  for (const [box, set, rebuild] of [["#brand-chips", sel.brands, true], ["#model-chips", sel.models, false]]) {
    $(box).addEventListener("click", (e) => {
      const b = e.target.closest("button[data-v]"); if (!b) return;
      set.delete(b.dataset.v); if (rebuild) buildModels(); apply();
    });
  }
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

// ------------------------------------------------------------------ filtrar
function readFilters() {
  const num = (id) => { const v = $(id).value; return v === "" ? null : Number(v); };
  return {
    q: norm($("#f-q").value.trim()).split(/\s+/).filter(Boolean),
    qRaw: $("#f-q").value.trim(),
    pmin: digits($("#f-pmin").value), pmax: digits($("#f-pmax").value),
    total: $("#f-total").checked, below: $("#f-below").checked,
    ymin: num("#f-ymin"), ymax: num("#f-ymax"), kmmax: num("#f-kmmax"),
    cond: $("#f-cond").value, trans: $("#f-trans").value, seller: $("#f-seller").value,
    x4: $("#f-4x4").checked,
    bools: $$("[data-bool]").filter((c) => c.checked).map((c) => c.dataset.bool),
    region: $("#f-region").value, source: $("#f-source").value,
    unk: $("#f-unknown").checked, dedup: $("#f-dedup").checked, onlyNew: $("#f-new").checked,
    catalog: $("#f-catalog").checked,
  };
}

const has = {
  no_crash: (d) => (d.crashed == null ? null : !d.crashed),
};
const boolOf = (d, b) => (has[b] ? has[b](d) : d[b]);
const priceOf = (d, f) => (f.total ? buyCost(d) : d.price_clp);

function apply() {
  const f = (CUR = readFilters());
  let unkUsed = 0;
  // un dato que el aviso no informa (null) pasa si "incluir no informados" está marcado
  const pass = (v, ok) => { if (v == null || v === "") { if (f.unk) { unkUsed++; return "u"; } return false; } return ok(v); };
  const out = [];
  for (const d of ALL) {
    const p = priceOf(d, f);
    if (f.pmin != null && p < f.pmin) continue;
    if (f.pmax != null && p > f.pmax) continue;
    if (f.q.length && !f.q.every((t) => d._hay.includes(t))) continue;
    if (sel.brands.size && !sel.brands.has(d.brand)) continue;
    if (sel.models.size && !sel.models.has(d._mk)) continue;
    if (f.source && d.source !== f.source) continue;
    if (!f.catalog && d.catalog) continue;
    if (f.region && d.region !== f.region) continue;
    if (f.onlyNew && !isNew(d)) continue;
    if (f.below && !(d.ref_price && d.price_clp < d.ref_price)) continue;
    let unk = false;
    const check = (v, ok) => { const r = pass(v, ok); if (r === "u") unk = true; return r; };
    if ((f.ymin != null || f.ymax != null) && !check(d.year, (y) => (f.ymin == null || y >= f.ymin) && (f.ymax == null || y <= f.ymax))) continue;
    if (f.kmmax != null && !check(d.km, (k) => k <= f.kmmax)) continue;
    if (f.cond && !check(d.condition, (c) => c === f.cond)) continue;
    if (f.trans && !check(d.transmission, (t) => t === f.trans)) continue;
    if (f.seller && !check(d.seller_type, (s) => s === f.seller)) continue;
    if (sel.fuel.size && !check(d.fuel, (x) => sel.fuel.has(x))) continue;
    if (sel.body.size && !check(d.body, (x) => sel.body.has(x))) continue;
    if (f.x4 && !check(d.traction, (t) => t === "4x4" || t === "awd")) continue;
    if (!f.bools.every((b) => check(boolOf(d, b), (v) => v === true))) continue;
    d._unk = unk;
    out.push(d);
  }
  sortList(out, f);
  // el mismo auto en dos portales: se muestra una vez (el primero según el orden elegido)
  if (f.dedup) {
    const seen = new Set();
    FILTERED = out.filter((d) => { if (!d.dup) return true; if (seen.has(d.dup)) return false; seen.add(d.dup); return true; });
  } else FILTERED = out;

  const nUnk = FILTERED.filter((d) => d._unk).length;
  $("#notice").hidden = !nUnk;
  if (nUnk) $("#notice").innerHTML = `${fmt.format(nUnk)} de estos avisos no informan alguno de los datos filtrados. <button type="button" class="link" data-act="strict">Mostrar solo los que sí lo informan</button>`;

  shown = PAGE;
  syncSeg(); syncBrandChips(); syncGroupBadges();
  renderActiveChips(f);
  render();
  saveHash();
}

function sortList(arr, f) {
  const v = $("#sort").value;
  const last = (x) => (x == null ? Infinity : x);
  const by = {
    price: (a, b) => priceOf(a, f) - priceOf(b, f),
    "-price": (a, b) => priceOf(b, f) - priceOf(a, f),
    deal: (a, b) => last(dealRatio(a)) - last(dealRatio(b)),
    km: (a, b) => last(a.km) - last(b.km),
    "-year": (a, b) => (b.year || 0) - (a.year || 0) || a.price_clp - b.price_clp,
    kmy: (a, b) => last(kmYear(a)) - last(kmYear(b)),
    "-first_seen": (a, b) => String(b.first_seen || "").localeCompare(String(a.first_seen || "")),
  }[v] || ((a, b) => a.price_clp - b.price_clp);
  arr.sort(by);
}

// ------------------------------------------------------------------ chips y estado de filtros
function renderActiveChips(f) {
  const chips = [];
  const add = (label, key, v = "") => chips.push(`<span class="chip">${esc(label)}<button type="button" data-clear="${key}" data-v="${esc(v)}" aria-label="Quitar ${esc(label)}">×</button></span>`);
  if (f.qRaw) add(`"${f.qRaw}"`, "q");
  sel.brands.forEach((b) => add(b, "brand", b));
  sel.models.forEach((m) => add(m.replace("|", " "), "model", m));
  if (f.pmin != null || f.pmax != null) add(`${f.pmin != null ? "desde " + money(f.pmin) : ""}${f.pmin != null && f.pmax != null ? " " : ""}${f.pmax != null ? "hasta " + money(f.pmax) : ""}`, "price");
  if (f.total) add("costo de compra", "total");
  if (f.below) add("bajo precio de referencia", "below");
  if (f.ymin != null || f.ymax != null) add(f.ymin != null && f.ymax != null ? `años ${f.ymin} a ${f.ymax}` : f.ymin != null ? `${f.ymin} o más nuevo` : `${f.ymax} o más antiguo`, "year");
  if (f.kmmax != null) add(`hasta ${fmt.format(f.kmmax)} km`, "kmmax");
  if (f.cond) add(cap(f.cond), "cond");
  if (f.trans) add(cap(f.trans), "trans");
  sel.fuel.forEach((x) => add(cap(x), "fuel", x));
  sel.body.forEach((x) => add(BODY_NAMES[x] || x, "body", x));
  if (f.x4) add("4x4 o integral", "x4");
  f.bools.forEach((b) => add(FEATURES[b], "bool", b));
  if (f.seller) add(f.seller === "particular" ? "Vende un particular" : "Vende una automotora", "seller");
  if (f.region) add(`Región ${f.region}`, "region");
  if (f.source) add(srcName(f.source), "source");
  if (f.onlyNew) add("nuevos esta semana", "onlyNew");
  if (!f.catalog) add("sin modelos de catálogo", "catalog");
  $("#active-chips").innerHTML = chips.join("") + (chips.length > 1 ? '<button type="button" class="link clear" data-clear="all">Limpiar todo</button>' : "");
  $("#filters-badge").hidden = !chips.length;
  $("#filters-badge").textContent = chips.length;
}

function syncGroupBadges() {
  $$(".group-badge").forEach((b) => {
    const g = document.getElementById(b.dataset.group);
    let n = $$("input[type=checkbox]:checked", g).filter((i) => !DEFAULT_CHECKED.has(i.id)).length;
    n += $$("input[type=checkbox]", g).filter((i) => DEFAULT_CHECKED.has(i.id) && !i.checked).length;
    n += $$("select", g).filter((s) => s.value).length;
    b.hidden = !n; b.textContent = n;
  });
}

function syncBrandChips() {
  $$("#f-brand input").forEach((i) => { i.checked = sel.brands.has(i.value); });
  $$("#f-fuel input").forEach((i) => { i.checked = sel.fuel.has(i.value); });
  $$("#f-body input").forEach((i) => { i.checked = sel.body.has(i.value); });
  const chip = (v, label) => `<span class="chip">${esc(label)}<button type="button" data-v="${esc(v)}" aria-label="Quitar ${esc(label)}">×</button></span>`;
  $("#brand-chips").innerHTML = [...sel.brands].map((b) => chip(b, b)).join("");
  $("#model-chips").innerHTML = [...sel.models].map((m) => chip(m, m.replace("|", " "))).join("");
  $("#brand-count").textContent = sel.brands.size ? `${sel.brands.size} elegidas` : "todas";
}

function clearOne(key, v) {
  const set = (id, val = "") => { $(id).value = val; };
  switch (key) {
    case "q": set("#f-q"); break;
    case "brand": sel.brands.delete(v); buildModels(); break;
    case "model": sel.models.delete(v); break;
    case "price": set("#f-pmin"); set("#f-pmax"); break;
    case "total": $("#f-total").checked = false; break;
    case "below": $("#f-below").checked = false; break;
    case "year": set("#f-ymin"); set("#f-ymax"); break;
    case "kmmax": set("#f-kmmax"); break;
    case "cond": set("#f-cond"); break;
    case "trans": set("#f-trans"); break;
    case "seller": set("#f-seller"); break;
    case "fuel": sel.fuel.delete(v); break;
    case "body": sel.body.delete(v); break;
    case "x4": $("#f-4x4").checked = false; break;
    case "bool": $(`[data-bool="${v}"]`).checked = false; break;
    case "region": set("#f-region"); break;
    case "source": set("#f-source"); break;
    case "onlyNew": $("#f-new").checked = false; break;
    case "catalog": $("#f-catalog").checked = true; break;
    case "all": clearAll(); break;
  }
}

function clearAll() {
  $$("#filters input, #filters select").forEach((el) => {
    if (el.closest("#f-brand, #f-fuel, #f-body")) return;
    if (el.type === "checkbox") el.checked = DEFAULT_CHECKED.has(el.id);
    else el.value = "";
  });
  $("#f-q").value = "";
  Object.values(sel).forEach((s) => s.clear());
  buildModels();
  $("#f-brand-q").dispatchEvent(new Event("input"));
}
function resetFilters() { clearAll(); $("#sort").value = "price"; apply(); }

// ------------------------------------------------------------------ tarjeta
const NI = "No informado";
const spec = (v, label) => (v == null || v === ""
  ? `<span><span class="unk">${NI}</span><em>${label}</em></span>`
  : `<span>${esc(v)}<em>${label}</em></span>`);

// celda sin unidad: si falta el dato, se nombra qué falta
const spec2 = (v, extra, what) => (v == null || v === ""
  ? `<span><span class="unk">${what}</span></span>`
  : `<span>${esc(v)}${extra ? `<em>${esc(extra)}</em>` : ""}</span>`);
const REGION_DE = { "Biobío": "del Biobío", Maule: "del Maule", "Araucanía": "de La Araucanía", Metropolitana: "Metropolitana" };
const regionTxt = (r) => (r ? `Región ${REGION_DE[r] || "de " + r}` : "");

function dealHtml(d) {
  const r = dealRatio(d);
  if (r == null) return "";
  const pct = Math.round(Math.abs(r) * 100);
  const base = `frente a ${d.ref_n} ${carName(d)} ${d.ref_years ? `de ${d.year - 1} a ${d.year + 1}` : `del ${d.year}`} (mediana ${money(d.ref_price)})`;
  if (r <= -DEAL_BAND) return `<span class="deal low" title="${esc(base)}">${pct} % bajo la referencia</span>`;
  if (r >= DEAL_BAND) return `<span class="deal high" title="${esc(base)}">${pct} % sobre la referencia</span>`;
  return `<span class="deal" title="${esc(base)}">En línea con la referencia</span>`;
}

function kmHtml(d) {
  const ky = kmYear(d);
  if (ky == null || d.km === 0) return "";
  return `<div class="kmy">≈ <b>${fmt.format(ky)} km por año</b>${ky > HIGH_KM_YEAR ? ' <span class="warn">uso alto</span>' : ""}</div>`;
}

// Historia (lo que más pesa al comprar) primero, después equipamiento
function featList(d, max = 5) {
  const good = [
    d.single_owner && "Único dueño", d.owners > 1 && `${d.owners} dueños`, d.maintenance_ok && "Mantenciones al día",
    d.papers_ok && "Papeles al día", d.crashed === false && "Sin choques", d.warranty && "Garantía",
  ].filter(Boolean);
  const bad = [d.crashed && "Tuvo choques"].filter(Boolean);
  const other = [
    d.financing && "Financiamiento", d.trade_in && "Recibe tu auto", d.negotiable && "Conversable",
    d.traction === "4x4" && "4x4", d.traction === "awd" && "Tracción integral",
    d.air_conditioning && "Aire acondicionado", d.rear_camera && "Cámara de retroceso", d.parking_sensors && "Sensores",
    d.carplay && "CarPlay / Android Auto", d.leather && "Cuero", d.sunroof && "Techo solar", d.alloy_wheels && "Llantas de aleación",
    d.airbags && `${d.airbags} airbags`,
  ].filter(Boolean);
  const all = [...bad.map((l) => [l, "bad"]), ...good.map((l) => [l, "good"]), ...other.map((l) => [l, ""])];
  const vis = all.slice(0, max), rest = all.length - vis.length;
  const no = [d.air_conditioning === false && "Aire acondicionado"].filter(Boolean);
  return `<div class="feats">${vis.map(([l, c]) => `<span class="feat${c ? " " + c : ""}">${esc(l)}</span>`).join("")}${
    rest > 0 ? `<span class="feat more" title="${esc(all.slice(max).map(([l]) => l).join(", "))}">+${rest} más</span>` : ""}${
    no.map((l) => `<span class="feat no" title="El aviso indica que no tiene">${esc(l)}</span>`).join("")}</div>`;
}

function card(d) {
  const f = CUR;
  const img = d.images && d.images[0]
    ? `<img loading="lazy" decoding="async" src="${esc(d.images[0])}" alt="" width="400" height="250" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  const tags = [isNew(d) && '<span class="tag new">Nuevo aviso</span>',
    d.catalog && '<span class="tag cond-nuevo">0 km · catálogo</span>',
    !d.catalog && d.condition === "nuevo" && '<span class="tag cond-nuevo">0 km</span>',
    d.condition === "seminuevo" && '<span class="tag cond-seminuevo">Seminuevo</span>'].filter(Boolean).slice(0, 2).join("");
  const name = carName(d);
  const ver = d.version ? ` <span class="ver">${esc(d.version)}</span>` : "";
  const cost = d.catalog
    ? `Precio de lista${d.price_max_clp ? ` hasta ${money(d.price_max_clp)} según versión` : ""}. Revisa versiones y bonos en el sitio de la marca`
    : d.condition === "nuevo"
    ? "Auto nuevo: pregunta qué incluye el precio (inscripción, impuesto verde, gastos de entrega)"
    : f.total ? `Precio ${money(d.price_clp)} + transferencia desde ${money(transferCost(d.price_clp))}`
      : `+ transferencia desde ${money(transferCost(d.price_clp))} = <b>${money(buyCost(d))}</b>`;
  const where = d.city && d.city !== d.region ? `${d.city}${d.region ? `, ${regionTxt(d.region)}` : ""}` : regionTxt(d.region);
  const who = d.seller_type === "automotora" ? `Automotora${d.seller ? ` <b>${esc(d.seller)}</b>` : ""}` : d.seller_type === "particular" ? "Particular" : "";
  const others = (d.also_in || []).map((o) => `<a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(srcName(o.source))}</a>`).join(", ");
  const engine = d.engine_l ? `${String(d.engine_l).replace(".", ",")} L` : null;
  return `<article class="card" data-url="${esc(d.url)}">
    <a class="photo" href="${esc(d.url)}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">
      <span class="noimg">${ICON_CAR}</span>${img}${tags}
    </a>
    <div class="card-body">
      <div class="price">${d.catalog ? '<span class="pre">Desde</span>' : ""}<strong>${money(f.total ? buyCost(d) : d.price_clp)}</strong>${f.total && d.condition !== "nuevo" ? '<span class="pre">costo de compra</span>' : ""}${dealHtml(d)}</div>
      <div class="costs">${cost}</div>
      <h2 class="title">${esc(name)}${ver}</h2>
      <div class="specs">${d.catalog ? '<span>Nuevo<em>modelo actual</em></span>' : spec(d.year, "año")}${spec(d.km != null ? fmt.format(d.km) : null, "km")}${spec2(cap(d.transmission), "", "Transmisión no informada")}${spec2(cap(d.fuel), engine || "", "Combustible no informado")}</div>
      ${kmHtml(d)}
      ${featList(d)}
      ${where || who ? `<div class="seller">${[esc(where), who].filter(Boolean).join(" · ")}</div>` : ""}
      <div class="card-foot">
        <div class="actions">
          <a class="btn outline" href="${esc(d.url)}" target="_blank" rel="noopener">${d.catalog ? "Ver modelo en la marca" : "Ver aviso original"} ${ICON_EXT}<span class="sr-only"> en ${esc(srcName(d.source))} (se abre en otra pestaña)</span></a>
          <label class="cmp" title="Comparar hasta 3 autos"><input type="checkbox" value="${esc(d.url)}" ${COMPARE.has(d.url) ? "checked" : ""}> Comparar</label>
        </div>
        <div class="src">En ${esc(srcName(d.source))}${others ? `. También publicado en ${others}` : ""}</div>
      </div>
    </div>
  </article>`;
}

function render() {
  const n = FILTERED.length;
  $("#list").setAttribute("aria-busy", "false");
  $("#count").textContent = n === 1 ? "1 auto" : `${fmt.format(n)} autos`;
  $("#apply-mobile").textContent = n ? `Ver ${fmt.format(n)} ${n === 1 ? "resultado" : "resultados"}` : "Sin resultados con estos filtros";
  if (!ALL.length) {
    $("#count").textContent = "Aún no hay autos";
    $("#list").innerHTML = `<div class="empty-state"><h2>Los avisos se están reuniendo</h2>
      <p>La primera actualización recorre los portales y tarda unas horas. Vuelve a cargar la página más tarde.</p>
      <button type="button" class="btn ghost" onclick="document.getElementById('open-guide').click()">Mientras tanto, revisa qué mirar antes de comprar</button></div>`;
    $("#more").hidden = true;
    return;
  }
  if (!n) {
    const sugg = $$("#active-chips .chip").map((c) => {
      const b = $("button", c);
      return `<button type="button" class="suggest" data-clear="${b.dataset.clear}" data-v="${esc(b.dataset.v)}">Quitar «${esc(c.firstChild.textContent)}»</button>`;
    }).slice(0, 6).join("");
    $("#list").innerHTML = `<div class="empty-state"><h2>Ningún auto cumple todos los filtros</h2>
      <p>Prueba ampliar el presupuesto, los años o el kilometraje, o quitar alguno de estos filtros:</p>
      <div class="chips">${sugg}</div>
      <button type="button" class="btn ghost" onclick="resetFilters()">Limpiar todos los filtros</button></div>`;
    $("#more").hidden = true;
    return;
  }
  $("#list").innerHTML = FILTERED.slice(0, shown).map(card).join("");
  $("#more").hidden = shown >= n;
  if (!$("#more").hidden) $("#more").textContent = `Mostrar más (${fmt.format(n - shown)} restantes)`;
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
    if (COMPARE.size >= 3) { input.checked = false; $("#compare-count").textContent = "Máximo 3 autos para comparar"; return; }
    const d = ALL.find((x) => x.url === url);
    if (d) COMPARE.set(url, d);
  } else COMPARE.delete(url);
  syncCompare();
}
function syncCompare() {
  const n = COMPARE.size;
  $("#compare-bar").hidden = !n;
  $("#compare-count").textContent = n === 1 ? "1 auto para comparar (elige otro)" : `${n} autos para comparar`;
  $("#compare-open").disabled = n < 2;
  $$(".cmp input").forEach((i) => { i.checked = COMPARE.has(i.value); });
}
function openCompare() {
  const ds = [...COMPARE.values()];
  const best = (vals, low = true) => { const ok = vals.filter((v) => v != null); if (ok.length < 2) return null; return low ? Math.min(...ok) : Math.max(...ok); };
  const yn = (v) => (v == null ? NI : v ? "Sí" : "No");
  const rows = [
    ["", (d) => (d.images && d.images[0] ? `<img src="${esc(d.images[0])}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : "")],
    ["Precio", (d) => (d.catalog ? `desde ${money(d.price_clp)}` : money(d.price_clp)), (d) => d.price_clp],
    ["Costo de compra", (d) => (d.condition === "nuevo" ? `${money(d.price_clp)} (nuevo)` : `desde ${money(buyCost(d))}`), (d) => buyCost(d)],
    ["Precio de referencia", (d) => (d.ref_price ? `${money(d.ref_price)} <small>(${d.ref_n} avisos)</small>` : NI)],
    ["Frente a la referencia", (d) => { const r = dealRatio(d); if (r == null) return NI; const n = Math.round(Math.abs(r) * 100); return n ? `${r > 0 ? "+" : "−"}${n} %` : "0 %"; }, dealRatio],
    ["Año", (d) => d.year ?? NI, (d) => d.year ?? null, false],
    ["Kilometraje", (d) => (d.km != null ? `${fmt.format(d.km)} km` : NI), (d) => d.km ?? null],
    ["Km por año", (d) => (kmYear(d) != null ? fmt.format(kmYear(d)) : NI), kmYear],
    ["Estado", (d) => cap(d.condition) || NI],
    ["Combustible", (d) => cap(d.fuel) || NI],
    ["Transmisión", (d) => cap(d.transmission) || NI],
    ["Carrocería", (d) => BODY_NAMES[d.body] || d.body || NI],
    ["Motor", (d) => (d.engine_l ? `${String(d.engine_l).replace(".", ",")} L` : NI)],
    ["Tracción", (d) => (d.traction ? d.traction.toUpperCase() : NI)],
    ["Dueños", (d) => (d.single_owner ? "Único dueño" : d.owners ? d.owners : NI)],
    ["Mantenciones al día", (d) => yn(d.maintenance_ok)],
    ["Papeles al día", (d) => yn(d.papers_ok)],
    ["Choques", (d) => (d.crashed == null ? NI : d.crashed ? "Sí, según el aviso" : "Sin choques")],
    ["Vende", (d) => (d.seller_type ? cap(d.seller_type) + (d.seller ? `: ${esc(d.seller)}` : "") : NI)],
    ["Ubicación", (d) => esc([d.city, regionTxt(d.region)].filter(Boolean).join(", ") || NI)],
    ["Equipamiento", (d) => featList(d, 20).replace(/<\/?div[^>]*>/g, "") || NI],
    ["", (d) => `<a class="btn outline" href="${esc(d.url)}" target="_blank" rel="noopener">Ver en ${esc(srcName(d.source))} ${ICON_EXT}</a>`],
  ];
  const body = rows.map(([label, show, val, low = true]) => {
    const b = val ? best(ds.map(val), low) : null;
    return `<tr><th scope="row">${label}</th>${ds.map((d) => `<td class="${b != null && val(d) === b ? "best" : ""}">${show(d)}</td>`).join("")}</tr>`;
  }).join("");
  $("#compare-body").innerHTML = `<table class="cmp-table"><thead><tr><th></th>${ds.map((d) => `<th scope="col">${esc(carName(d))} ${esc(d.year || "")}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table>
    <p class="hint">En verde, el mejor valor de cada fila (menor precio, menos km, más nuevo). El costo de compra suma el impuesto de transferencia calculado sobre el precio; si la tasación fiscal es mayor, el impuesto también lo es.</p>`;
  $("#compare-dialog").showModal();
}

// ------------------------------------------------------------------ guía y calculadora
function bindGuide() {
  const dlg = $("#guide-dialog");
  $("#open-guide").addEventListener("click", () => dlg.showModal());
  $("#guide-close").addEventListener("click", () => dlg.close());
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  const calc = () => {
    const p = digits($("#calc-price").value), t = digits($("#calc-tax").value);
    for (const id of ["#calc-price", "#calc-tax"]) { const n = digits($(id).value); $(id).value = n == null ? "" : fmt.format(n); }
    if (!p) { $("#calc-out").textContent = "Escribe el precio para ver el costo."; return; }
    const tax = Math.round(Math.max(p, t || 0) * TRANSFER_TAX);
    $("#calc-out").innerHTML = `Pagas en total <b>${money(p + tax + REGISTRY_FEE)}</b>
      <small>Impuesto ${money(tax)} (1,5 % de ${money(Math.max(p, t || 0))}${t > p ? ", la tasación fiscal, porque es mayor que el precio" : ""}) + inscripción en el Registro Civil ≈ ${money(REGISTRY_FEE)}. Si se hace ante notario, suma su cobro.</small>`;
  };
  ["#calc-price", "#calc-tax"].forEach((id) => $(id).addEventListener("input", debounce(calc, 300)));
}

// ------------------------------------------------------------------ enlace con filtros
let lastHash = "";
function saveHash() {
  const p = new URLSearchParams();
  $$("#filters input, #filters select, #sort, #f-q").forEach((el) => {
    const k = el.id || el.dataset.bool;
    if (!k || el.closest("#f-brand, #f-fuel, #f-body") || ["f-brand-q", "f-model-q"].includes(k)) return;
    if (el.type === "checkbox") { if (el.checked !== DEFAULT_CHECKED.has(k)) p.set(k, el.checked ? 1 : 0); }
    else if (el.value && !(k === "sort" && el.value === "price")) p.set(k, el.value);
  });
  for (const [k, set] of Object.entries(sel)) if (set.size) p.set(k, [...set].join("~"));
  lastHash = p.toString() ? "#" + p.toString() : "";
  history.replaceState(null, "", lastHash || location.pathname + location.search);
}
function restoreFromHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  $$("#filters input, #filters select, #sort, #f-q").forEach((el) => {
    const k = el.id || el.dataset.bool;
    if (!k || !p.has(k) || el.closest("#f-brand, #f-fuel, #f-body")) return;
    if (el.type === "checkbox") el.checked = p.get(k) === "1";
    else el.value = p.get(k);
  });
  for (const k of Object.keys(sel)) if (p.has(k)) p.get(k).split("~").filter(Boolean).forEach((v) => sel[k].add(v));
  if (sel.brands.size) buildModels();
  setTimeout(() => $$("details.fold").forEach((d) => {
    const active = $$("input[type=checkbox]", d).some((i) => i.checked !== DEFAULT_CHECKED.has(i.id)) || $$("select", d).some((x) => x.value);
    if (active) d.open = true;
  }), 0);
}

window.resetFilters = resetFilters;
init();
