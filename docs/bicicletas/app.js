// Bicicletas — lógica de la página (sin frameworks).
// Carga data/listings.json y data/meta.json y filtra todo en el navegador.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const fmt = new Intl.NumberFormat("es-CL");
const PAGE = 48;
const DEAL_BAND = 0.05;   // ±5 % de la mediana se considera "en línea"
const SOURCE_NAMES = { yapo: "Yapo" };
const TYPE_NAMES = { "montaña": "Montaña", ruta: "Ruta", gravel: "Gravel", urbana: "Urbana o paseo", "eléctrica": "Eléctrica",
  plegable: "Plegable", bmx: "BMX", infantil: "Infantil", __none: "Tipo sin identificar" };
const TYPE_PLURAL = { "montaña": "de montaña", ruta: "de ruta", gravel: "gravel", urbana: "urbanas", "eléctrica": "eléctricas",
  plegable: "plegables", bmx: "BMX", infantil: "infantiles" };
const WHEEL_ORDER = ["12", "14", "16", "18", "20", "24", "26", "27.5", "28", "29", "700c"];
const SIZE_ORDER = ["XXS", "XS", "S", "M", "L", "XL", "XXL"];
const DEFAULT_CHECKED = new Set(["f-dedup"]);
const MANUAL_INPUTS = new Set(["f-brand-q", "f-pmin", "f-pmax"]);

let ALL = [], FILTERED = [], shown = PAGE, CUR = null, FIRST_DAY = "";
const FAV = Comun.Guardados("bicicletas");
const BUSQ = Comun.Busquedas("bicicletas");
const PREV_VISIT = Comun.ultimaVisita("bicicletas");
const FLAGS = { favs: false, nuevos: false };
const SEARCH_SEEN = new Map();
let RESPALDO = "";
let SINCE = null, syncQuick = () => {}, navSync = () => {}, searchesDlg = null;
const sel = { brands: new Set(), types: new Set() };

// ------------------------------------------------------------------ utilidades
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const norm = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const money = (n) => "$" + fmt.format(Math.round(n));
const srcName = (s) => SOURCE_NAMES[s] || s;
const digits = (v) => { const d = String(v || "").replace(/\D/g, ""); return d === "" ? null : Number(d); };
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const toggle = (set, v) => (set.has(v) ? set.delete(v) : set.add(v));
const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const wheelTxt = (w) => (w === "700c" ? "700c" : w ? `Aro ${w.replace(".", ",")}` : null);
const dealRatio = (d) => (d.ref_price ? d.price_clp / d.ref_price - 1 : null);
const weekAgo = () => new Date(Date.now() - 8 * 864e5).toISOString().slice(0, 10);
const isNew = (d) => d.first_seen > FIRST_DAY && d.first_seen >= weekAgo();
const regionTxt = (r) => ({ RM: "Región Metropolitana", V: "V Región" }[r] || "");
const ICON_EXT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>';
const ICON_HEART = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>';
const ICON_BIKE = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="6" cy="16" r="3.5"/><circle cx="18" cy="16" r="3.5"/><path d="M6 16l4-7h5l3 7M10 9l3 7h-7M14 6h2"/></svg>';

// ------------------------------------------------------------------ inicio
async function init() {
  $("#list").innerHTML = Array.from({ length: 6 }, () => '<div class="skeleton" aria-hidden="true"></div>').join("");
  bindGuide();
  let meta = null;
  try {
    const res = await Comun.cargar("data/listings.json", { onIntento: (n, t) => { $("#count").textContent = `Reintentando la carga (${n} de ${t})…`; } })
      .catch((e) => { if (e.status === 404) return { data: [] }; throw e; });
    ALL = res.data.filter((d) => d.active !== false && d.price_clp);
    meta = await Comun.cargar("data/meta.json", { intentos: 2 }).then((r) => r.data).catch(() => null);
    if (res.desdeRespaldo) {
      RESPALDO = `No pudimos conectar con el servidor: mostramos la copia guardada en este navegador${res.fechaRespaldo ? ` el ${Comun.fecha(res.fechaRespaldo.slice(0, 10))}` : ""}. Puede no estar al día.`;
      $("#news").hidden = false;
      $("#news").textContent = RESPALDO;
    }
  } catch (e) {
    $("#count").textContent = "No se pudieron cargar las bicicletas";
    $("#list").setAttribute("aria-busy", "false");
    $("#list").innerHTML = `<div class="empty-state"><h2>No pudimos cargar las bicicletas</h2>
      <p>Puede ser tu conexión o una actualización en curso de la página. Volveremos a intentarlo solos en <b id="retry-s">30</b> segundos.</p>
      <button type="button" class="btn primary" onclick="location.reload()">Reintentar ahora</button></div>`;
    let n = 30;
    const t = setInterval(() => { n--; const el = $("#retry-s"); if (el) el.textContent = n; if (n <= 0) { clearInterval(t); location.reload(); } }, 1000);
    return;
  }
  FIRST_DAY = ALL.reduce((m, d) => (d.first_seen && d.first_seen < m ? d.first_seen : m), "9999");
  ALL.forEach((d) => {
    d._hay = norm([d.title, d.brand, d.bike_type, TYPE_NAMES[d.bike_type], d.wheel && `aro ${d.wheel}`, d.size && `talla ${d.size}`,
      d.material, d.suspension && `suspension ${d.suspension}`, d.electric && "electrica", d.condition, d.year, d.city, regionTxt(d.region)]
      .filter(Boolean).join(" "));
  });
  showMeta(meta);
  buildBrands();
  buildSelect("#f-wheel", ALL.map((d) => d.wheel), (a, b) => WHEEL_ORDER.indexOf(a) - WHEEL_ORDER.indexOf(b), wheelTxt);
  buildSelect("#f-size", ALL.map((d) => d.size), (a, b) => (SIZE_ORDER.indexOf(a) + 1 || 99) - (SIZE_ORDER.indexOf(b) + 1 || 99) || a.localeCompare(b));
  buildSelect("#f-city", ALL.map((d) => d.city), (a, b) => a.localeCompare(b, "es"));
  buildSelect("#f-source", ALL.map((d) => d.source), null, srcName);
  showCoverage();
  bindControls();
  bindPersonal();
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

// Cuántos avisos informan cada dato: se muestra junto a los filtros con poca cobertura
function showCoverage() {
  const n = ALL.length || 1;
  $$(".cov").forEach((el) => {
    const pct = Math.round(100 * ALL.filter((d) => d[el.dataset.cov]).length / n);
    el.textContent = ALL.length && pct < 90 ? `· lo informa el ${pct} %` : "";
  });
  const c = counts(ALL.map((d) => d.bike_type || "__none"));
  $$("#f-type input").forEach((i) => i.nextElementSibling.insertAdjacentHTML("beforeend", ` <small class="n">${fmt.format(c[i.value] || 0)}</small>`));
}

function buildBrands() {
  const c = counts(ALL.map((d) => d.brand));
  const names = Object.keys(c).sort((a, b) => c[b] - c[a] || a.localeCompare(b, "es"));
  $("#f-brand").innerHTML = names.map((b) =>
    `<label data-k="${esc(norm(b))}"><input type="checkbox" value="${esc(b)}"><span>${esc(b)}</span><small>${fmt.format(c[b])}</small></label>`).join("")
    + `<p class="empty"${names.length ? " hidden" : ""}>${names.length ? "Ninguna marca coincide." : "Sin marcas todavía."}</p>`;
  $("#f-brand").addEventListener("change", (e) => {
    if (e.target.checked) sel.brands.add(e.target.value); else sel.brands.delete(e.target.value);
    apply();
  });
  $("#f-brand-q").addEventListener("input", (e) => {
    const q = norm(e.target.value.trim());
    let any = false;
    $$("#f-brand label").forEach((l) => { l.hidden = !!q && !l.dataset.k.includes(q); any ||= !l.hidden; });
    $("#f-brand .empty").hidden = any || !ALL.length;
  });
}

// ------------------------------------------------------------------ controles
function bindControls() {
  $$("#filters input, #filters select, #sort")
    .filter((el) => !el.closest("#f-brand, #f-type") && !MANUAL_INPUTS.has(el.id) && el.type !== "hidden")
    .forEach((el) => el.addEventListener("change", apply));
  $("#f-q").addEventListener("input", debounce(apply, 250));
  $("#search-form").addEventListener("submit", (e) => { e.preventDefault(); apply(); $("#results").focus({ preventScroll: true }); });
  for (const id of ["#f-pmin", "#f-pmax"]) {
    const el = $(id);
    el.addEventListener("input", debounce(() => { const n = digits(el.value); el.value = n == null ? "" : fmt.format(n); apply(); }, 350));
  }
  $("#f-type").addEventListener("change", (e) => { if (e.target.checked) sel.types.add(e.target.value); else sel.types.delete(e.target.value); apply(); });
  $$(".seg").forEach((seg) => {
    const target = $("#" + seg.dataset.seg);
    seg.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      target.value = b.dataset.v; syncSeg(); apply();
    });
  });
  $("#reset").addEventListener("click", resetFilters);
  $("#more").addEventListener("click", () => { shown += PAGE; render(); });
  $("#open-filters").addEventListener("click", () => openFilters(true));
  $$(".close-filters").forEach((b) => b.addEventListener("click", () => openFilters(false)));
  $(".scrim").addEventListener("click", () => openFilters(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") openFilters(false); });
  $("#notice").addEventListener("click", (e) => { if (e.target.closest("[data-act=strict]")) { $("#f-unkmode").value = "0"; apply(); } });
  const clearHandler = (e) => {
    const b = e.target.closest("button[data-clear]"); if (!b) return;
    clearOne(b.dataset.clear, b.dataset.v); apply();
  };
  $("#active-chips").addEventListener("click", clearHandler);
  $("#list").addEventListener("click", clearHandler);
  $("#brand-chips").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-v]"); if (!b) return;
    sel.brands.delete(b.dataset.v); apply();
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

// ------------------------------------------------------------------ filtrar
function readFilters() {
  return {
    q: norm($("#f-q").value.trim()).split(/\s+/).filter(Boolean), qRaw: $("#f-q").value.trim(),
    pmin: digits($("#f-pmin").value), pmax: digits($("#f-pmax").value), below: $("#f-below").checked,
    wheel: $("#f-wheel").value, size: $("#f-size").value, cond: $("#f-cond").value, mat: $("#f-mat").value,
    susp: $("#f-susp").value, region: $("#f-region").value, city: $("#f-city").value, source: $("#f-source").value,
    unk: $("#f-unkmode").value !== "0", dedup: $("#f-dedup").checked, onlyNew: $("#f-new").checked,
  };
}

function apply() {
  const f = (CUR = readFilters());
  const out = [];
  SINCE = sinceDate();
  for (const d of ALL) {
    if (FLAGS.favs && !FAV.has(d.url)) continue;
    if (FLAGS.nuevos && !(SINCE && d.first_seen > SINCE)) continue;
    if (f.pmin != null && d.price_clp < f.pmin) continue;
    if (f.pmax != null && d.price_clp > f.pmax) continue;
    if (f.q.length && !f.q.every((t) => d._hay.includes(t))) continue;
    if (sel.brands.size && !sel.brands.has(d.brand)) continue;
    // el tipo no reconocido solo aparece si se elige "Sin identificar"
    if (sel.types.size && !sel.types.has(d.bike_type || "__none")) continue;
    if (f.region && d.region !== f.region) continue;
    if (f.city && d.city !== f.city) continue;
    if (f.source && d.source !== f.source) continue;
    if (f.onlyNew && !isNew(d)) continue;
    if (f.below && !(d.ref_price && d.price_clp < d.ref_price * (1 - DEAL_BAND) && dealRatio(d) > -0.6)) continue;
    let unk = false;
    const check = (v, ok) => { if (v == null || v === "") { if (f.unk) { unk = true; return true; } return false; } return ok(v); };
    if (f.wheel && !check(d.wheel, (v) => v === f.wheel)) continue;
    if (f.size && !check(d.size, (v) => v === f.size)) continue;
    if (f.cond && !check(d.condition, (v) => v === f.cond)) continue;
    if (f.mat && !check(d.material, (v) => v === f.mat)) continue;
    if (f.susp && !check(d.suspension, (v) => v === f.susp)) continue;
    d._unk = unk;
    out.push(d);
  }
  sortList(out);
  if (f.dedup) {
    const seen = new Set();
    FILTERED = out.filter((d) => { if (!d.fingerprint || !d.brand) return true; if (seen.has(d.fingerprint)) return false; seen.add(d.fingerprint); return true; });
  } else FILTERED = out;
  const nUnk = FILTERED.filter((d) => d._unk).length;
  $("#notice").hidden = !nUnk;
  if (nUnk) $("#notice").innerHTML = `${fmt.format(nUnk)} de estas bicicletas no informan alguno de los datos filtrados. <button type="button" class="link" data-act="strict">Mostrar solo las que sí lo informan</button>`;
  shown = PAGE;
  syncSeg(); syncChecks(); syncGroupBadges();
  renderActiveChips(f);
  render();
  saveHash();
  afterApply();
  Comun.verResultados();
}

function sortList(arr) {
  const v = $("#sort").value;
  const last = (x) => (x == null ? Infinity : x);
  const by = {
    price: (a, b) => a.price_clp - b.price_clp,
    "-price": (a, b) => b.price_clp - a.price_clp,
    // más de 60 % bajo la mediana suele ser un error o un repuesto: al final
    deal: (a, b) => (!!b.ref_price - !!a.ref_price) || ((dealRatio(a) ?? 0) <= -0.6) - ((dealRatio(b) ?? 0) <= -0.6) || last(dealRatio(a)) - last(dealRatio(b)),
    "-year": (a, b) => (b.year || 0) - (a.year || 0) || a.price_clp - b.price_clp,
    "-first_seen": (a, b) => String(b.first_seen || "").localeCompare(String(a.first_seen || "")),
  }[v] || ((a, b) => a.price_clp - b.price_clp);
  arr.sort(by);
}

// ------------------------------------------------------------------ chips y estado de filtros
function renderActiveChips(f) {
  const chips = [];
  const add = (label, key, v = "") => chips.push(`<span class="chip">${esc(label)}<button type="button" data-clear="${key}" data-v="${esc(v)}" aria-label="Quitar ${esc(label)}">×</button></span>`);
  if (f.qRaw) add(`"${f.qRaw}"`, "q");
  sel.types.forEach((t) => add(TYPE_NAMES[t] || t, "type", t));
  sel.brands.forEach((b) => add(b, "brand", b));
  if (f.pmin != null || f.pmax != null) add(`${f.pmin != null ? "desde " + money(f.pmin) : ""}${f.pmin != null && f.pmax != null ? " " : ""}${f.pmax != null ? "hasta " + money(f.pmax) : ""}`, "price");
  if (f.below) add("bajo la mediana de parecidas", "below");
  if (!f.unk) add("sin avisos que no informan el dato", "unk");
  if (f.wheel) add(wheelTxt(f.wheel), "wheel");
  if (f.size) add(`Talla ${f.size}`, "size");
  if (f.cond) add(cap(f.cond), "cond");
  if (f.mat) add(cap(f.mat), "mat");
  if (f.susp) add(`Suspensión ${f.susp}`, "susp");
  if (f.region) add(regionTxt(f.region), "region");
  if (f.city) add(f.city, "city");
  if (f.source) add(srcName(f.source), "source");
  if (f.onlyNew) add("nuevas esta semana", "onlyNew");
  if (FLAGS.favs) add("solo guardadas", "flag", "favs");
  if (FLAGS.nuevos) add("nuevas desde tu última visita", "flag", "nuevos");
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

function syncChecks() {
  $$("#f-brand input").forEach((i) => { i.checked = sel.brands.has(i.value); });
  $$("#f-type input").forEach((i) => { i.checked = sel.types.has(i.value); });
  $("#brand-chips").innerHTML = [...sel.brands].map((b) => `<span class="chip">${esc(b)}<button type="button" data-v="${esc(b)}" aria-label="Quitar ${esc(b)}">×</button></span>`).join("");
}

function clearOne(key, v) {
  if (key === "flag") { FLAGS[v] = false; return; }
  const set = (id, val = "") => { $(id).value = val; };
  switch (key) {
    case "q": set("#f-q"); break;
    case "type": sel.types.delete(v); break;
    case "brand": sel.brands.delete(v); break;
    case "price": set("#f-pmin"); set("#f-pmax"); break;
    case "below": $("#f-below").checked = false; break;
    case "unk": set("#f-unkmode"); break;
    case "wheel": set("#f-wheel"); break;
    case "size": set("#f-size"); break;
    case "cond": set("#f-cond"); break;
    case "mat": set("#f-mat"); break;
    case "susp": set("#f-susp"); break;
    case "region": set("#f-region"); break;
    case "city": set("#f-city"); break;
    case "source": set("#f-source"); break;
    case "onlyNew": $("#f-new").checked = false; break;
    case "all": clearAll(); break;
  }
}

function clearAll() {
  FLAGS.favs = FLAGS.nuevos = false;
  $$("#filters input, #filters select").forEach((el) => {
    if (el.closest("#f-brand, #f-type")) return;
    if (el.type === "checkbox") el.checked = DEFAULT_CHECKED.has(el.id);
    else el.value = "";
  });
  $("#f-q").value = "";
  Object.values(sel).forEach((s) => s.clear());
  $("#f-brand-q").dispatchEvent(new Event("input"));
}
function resetFilters() { clearAll(); $("#sort").value = "price"; apply(); }

// ------------------------------------------------------------------ tarjeta
const NI = "No informado";
const spec = (v, label) => (v == null || v === ""
  ? `<span><span class="unk">${NI}</span><em>${label}</em></span>`
  : `<span>${esc(v)}<em>${label}</em></span>`);

function dealHtml(d) {
  const r = dealRatio(d);
  if (r == null) return "";
  const why = `Mediana de ${d.ref_n} bicicletas ${d.ref_group || ""} reunidas aquí: ${money(d.ref_price)}. Es lo que piden avisos parecidos, no una tasación.`;
  const pct = Math.round(Math.abs(r) * 100);
  if (r <= -0.6) return `<span class="deal" title="${esc(why)}">${pct} % bajo la mediana: revisa que sea una bicicleta completa</span>`;
  if (r <= -DEAL_BAND) return `<span class="deal low" title="${esc(why)}">${pct} % bajo la mediana de ${d.ref_n} parecidas</span>`;
  if (r >= DEAL_BAND) return `<span class="deal high" title="${esc(why)}">${pct} % sobre la mediana de ${d.ref_n} parecidas</span>`;
  return `<span class="deal" title="${esc(why)}">En la mediana de ${d.ref_n} parecidas</span>`;
}

function card(d) {
  const img = d.images && d.images[0]
    ? `<img loading="lazy" decoding="async" src="${esc(d.images[0])}" alt="" width="400" height="250" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  const tags = [isNew(d) && '<span class="tag new">Nueva en la base</span>',
    d.condition === "nueva" && '<span class="tag cond-nuevo">Nueva</span>'].filter(Boolean).join("");
  const type = d.bike_type ? `<span class="body-tag">${esc(TYPE_NAMES[d.bike_type])}</span>` : "";
  const feats = [d.brand, d.suspension && (d.suspension === "rígida" ? "Rígida" : `Suspensión ${d.suspension}`), d.electric && d.bike_type !== "eléctrica" && "Eléctrica",
    d.year && `Modelo ${d.year}`].filter(Boolean);
  const where = [d.city, regionTxt(d.region)].filter(Boolean).join(", ");
  const fav = FAV.has(d.url);
  return `<article class="card" data-url="${esc(d.url)}">
    <button type="button" class="fav" data-fav="${esc(d.url)}" aria-pressed="${fav}" aria-label="${fav ? "Quitar de guardados" : "Guardar"}: ${esc(d.title)}" title="${fav ? "Quitar de guardados" : "Guardar"}">${ICON_HEART}</button>
    <a class="photo" href="${esc(d.url)}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">
      <span class="noimg">${ICON_BIKE}</span>${img}${tags}
    </a>
    <div class="card-body">
      <div class="price"><strong>${money(d.price_clp)}</strong>${dealHtml(d)}</div>
      ${d.price_prev && d.price_prev > d.price_clp ? `<div class="drop">Bajó de ${money(d.price_prev)} el ${new Date(d.price_changed + "T12:00:00").toLocaleDateString("es-CL", { day: "numeric", month: "short" })}</div>` : ""}
      <h2 class="title">${esc(d.title)}${type}</h2>
      <div class="specs">${spec(d.wheel ? d.wheel.replace(".", ",") : null, d.wheel === "700c" ? "rueda" : "aro")}${spec(d.size, "talla")}${spec(cap(d.material), "marco")}${spec(cap(d.condition), "estado")}</div>
      ${feats.length ? `<div class="feats">${feats.map((l) => `<span class="feat">${esc(l)}</span>`).join("")}</div>` : ""}
      ${where ? `<div class="seller">${esc(where)}</div>` : ""}
      <div class="card-foot">
        <div class="actions">
          <a class="btn outline" href="${esc(d.url)}" target="_blank" rel="noopener">Ver aviso original ${ICON_EXT}<span class="sr-only"> en ${esc(srcName(d.source))} (se abre en otra pestaña)</span></a>
        </div>
        <div class="src">En ${esc(srcName(d.source))}</div>
      </div>
    </div>
  </article>`;
}

function render() {
  const n = FILTERED.length;
  $("#list").setAttribute("aria-busy", "false");
  $("#count").textContent = n === 1 ? "1 bicicleta" : `${fmt.format(n)} bicicletas`;
  $("#apply-mobile").textContent = n ? `Ver ${fmt.format(n)} ${n === 1 ? "resultado" : "resultados"}` : "Sin resultados con estos filtros";
  if (!ALL.length) {
    $("#count").textContent = "Aún no hay bicicletas";
    $("#list").innerHTML = `<div class="empty-state"><h2>Los avisos se están reuniendo</h2>
      <p>La primera actualización recorre los portales y tarda alrededor de una hora. Vuelve a cargar la página más tarde.</p>
      <button type="button" class="btn ghost" onclick="document.getElementById('open-guide').click()">Mientras tanto, revisa qué mirar antes de comprar</button></div>`;
    $("#more").hidden = true;
    return;
  }
  if (!n && FLAGS.favs) {
    $("#list").innerHTML = `<div class="empty-state"><h2>${FAV.count() ? "Tus guardadas no calzan con estos filtros" : "Aún no guardas bicicletas"}</h2>
      <p>${FAV.count() ? "Quita algún filtro para verlas." : "Usa el corazón de cada aviso para guardarlo. Quedan en este navegador."}</p>
      <button type="button" class="btn ghost" data-clear="flag" data-v="favs">Ver todas las bicicletas</button></div>`;
    $("#more").hidden = true;
    return;
  }
  if (!n) {
    const sugg = $$("#active-chips .chip").map((c) => {
      const b = $("button", c);
      return `<button type="button" class="suggest" data-clear="${b.dataset.clear}" data-v="${esc(b.dataset.v)}">Quitar «${esc(c.firstChild.textContent)}»</button>`;
    }).slice(0, 6).join("");
    $("#list").innerHTML = `<div class="empty-state"><h2>Ninguna bicicleta cumple todos los filtros</h2>
      <p>Prueba ampliar el presupuesto o quitar alguno de estos filtros:</p>
      <div class="chips">${sugg}</div>
      <button type="button" class="btn ghost" onclick="resetFilters()">Limpiar todos los filtros</button></div>`;
    $("#more").hidden = true;
    return;
  }
  $("#list").innerHTML = FILTERED.slice(0, shown).map(card).join("");
  $("#more").hidden = shown >= n;
  if (!$("#more").hidden) $("#more").textContent = `Mostrar más (${fmt.format(n - shown)} restantes)`;
}

// ------------------------------------------------------------------ personal: guardados, búsquedas, novedades
const missingFavs = () => FAV.urls().filter((u) => !ALL.some((d) => d.url === u)).length;

function sinceDate() {
  const h = lastHash || location.hash;
  const saved = BUSQ.guardadas().find((b) => b.hash === h);
  if (saved) {
    if (!SEARCH_SEEN.has(h)) SEARCH_SEEN.set(h, BUSQ.visitar(h));
    return SEARCH_SEEN.get(h);
  }
  return PREV_VISIT;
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
  const typeChip = (v, label) => ({ id: v, label, activo: () => sel.types.has(v), alternar: () => toggle(sel.types, v) });
  const setChip = (id, label, sel_, v) => ({ id, label, activo: () => $(sel_).value === v, alternar: () => { $(sel_).value = $(sel_).value === v ? "" : v; } });
  syncQuick = Comun.chipsRapidos($("#quick"), [
    { id: "favs", label: "Guardadas", activo: () => FLAGS.favs, alternar: () => { FLAGS.favs = !FLAGS.favs; } },
    { id: "nuevos", label: "Nuevas para ti", activo: () => FLAGS.nuevos, alternar: () => { FLAGS.nuevos = !FLAGS.nuevos; } },
    { id: "below", label: "Bajo la mediana", activo: () => $("#f-below").checked, alternar: () => { $("#f-below").checked = !$("#f-below").checked; if ($("#f-below").checked) $("#sort").value = "deal"; } },
    typeChip("montaña", "Montaña"), typeChip("ruta", "Ruta"), typeChip("urbana", "Urbanas"), typeChip("eléctrica", "Eléctricas"), typeChip("infantil", "Infantiles"),
    { id: "p300", label: "Hasta $300.000", activo: () => digits($("#f-pmax").value) === 300000, alternar: () => { $("#f-pmax").value = digits($("#f-pmax").value) === 300000 ? "" : fmt.format(300000); } },
    setChip("a29", "Aro 29", "#f-wheel", "29"), setChip("usada", "Usadas", "#f-cond", "usada"), setChip("v", "V Región", "#f-region", "V"),
  ], apply);
  searchesDlg = Comun.dialogoBusquedas(BUSQ, () => ({ hash: lastHash, etiqueta: currentLabel(), total: FILTERED.length }), afterApply);
  $("#open-searches").addEventListener("click", () => searchesDlg.abrir());
  navSync = Comun.navInferior({
    list: () => { FLAGS.favs = false; apply(); window.scrollTo({ top: 0 }); },
    filters: () => openFilters(true),
    favs: () => { FLAGS.favs = !FLAGS.favs; apply(); window.scrollTo({ top: 0 }); },
    searches: () => searchesDlg.abrir(),
    guide: () => $("#open-guide").click(),
  });
  $("#news").addEventListener("click", (e) => {
    const b = e.target.closest("[data-news]"); if (!b) return;
    FLAGS.nuevos = b.dataset.news === "on"; apply();
  });
}

const currentLabel = () => $$("#active-chips .chip").map((c) => c.firstChild.textContent.trim()).join(" · ");
const recordRecent = debounce(() => { if (lastHash && currentLabel()) BUSQ.reciente(lastHash, currentLabel(), FILTERED.length); }, 4000);

function afterApply() {
  syncQuick();
  const nNew = SINCE ? FILTERED.filter((d) => d.first_seen > SINCE).length : 0;
  const saved = BUSQ.guardadas().some((b) => b.hash === lastHash);
  const news = $("#news");
  if (FLAGS.nuevos) {
    news.hidden = false;
    news.innerHTML = SINCE ? `Mostrando solo lo nuevo desde ${saved ? "la última vez que abriste esta búsqueda" : "tu última visita"} (${Comun.fecha(SINCE)}). <button type="button" class="link" data-news="off">Ver todas</button>`
      : `Es tu primera visita en este navegador: la próxima vez aquí verás lo nuevo. <button type="button" class="link" data-news="off">Ver todas</button>`;
  } else if (nNew && nNew < FILTERED.length) {
    news.hidden = false;
    news.innerHTML = `<b>${fmt.format(nNew)} ${nNew === 1 ? "bicicleta nueva" : "bicicletas nuevas"}</b> desde ${saved ? "la última vez que abriste esta búsqueda" : "tu última visita"} (${Comun.fecha(SINCE)}). <button type="button" class="link" data-news="on">Ver solo esas</button>`;
  } else news.hidden = !RESPALDO;
  if (RESPALDO && !news.innerHTML.startsWith("No pudimos")) news.innerHTML = RESPALDO + (news.hidden ? "" : "<br>" + news.innerHTML);
  if (RESPALDO) news.hidden = false;
  if (FLAGS.favs && missingFavs()) {
    news.hidden = false;
    news.innerHTML = `${missingFavs()} de tus guardadas ya no están publicadas en los portales.`;
  }
  navSync(FLAGS.favs ? "favs" : "list", { filters: Number($("#filters-badge").textContent) || 0, favs: FAV.count(), searches: BUSQ.guardadas().length });
  $("#searches-badge").hidden = !BUSQ.guardadas().length;
  $("#searches-badge").textContent = BUSQ.guardadas().length;
  recordRecent();
}

// ------------------------------------------------------------------ guía
function bindGuide() {
  const dlg = $("#guide-dialog");
  $("#open-guide").addEventListener("click", () => dlg.showModal());
  $("#guide-close").addEventListener("click", () => dlg.close());
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
}

// ------------------------------------------------------------------ enlace con filtros
let lastHash = "";
function saveHash() {
  const p = new URLSearchParams();
  $$("#filters input, #filters select, #sort, #f-q").forEach((el) => {
    const k = el.id;
    if (!k || el.closest("#f-brand, #f-type") || k === "f-brand-q") return;
    if (el.type === "checkbox") { if (el.checked !== DEFAULT_CHECKED.has(k)) p.set(k, el.checked ? 1 : 0); }
    else if (el.value && !(k === "sort" && el.value === "price")) p.set(k, el.value);
  });
  for (const [k, set] of Object.entries(sel)) if (set.size) p.set(k, [...set].join("~"));
  if (FLAGS.favs) p.set("guardados", 1);
  if (FLAGS.nuevos) p.set("nuevos", 1);
  lastHash = p.toString() ? "#" + p.toString() : "";
  history.replaceState(null, "", lastHash || location.pathname + location.search);
}
function restoreFromHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  $$("#filters input, #filters select, #sort, #f-q").forEach((el) => {
    const k = el.id;
    if (!k || !p.has(k) || el.closest("#f-brand, #f-type")) return;
    if (el.type === "checkbox") el.checked = p.get(k) === "1";
    else el.value = p.get(k);
  });
  for (const k of Object.keys(sel)) if (p.has(k)) p.get(k).split("~").filter(Boolean).forEach((v) => sel[k].add(v));
  FLAGS.favs = p.get("guardados") === "1"; FLAGS.nuevos = p.get("nuevos") === "1";
  setTimeout(() => $$("details.fold").forEach((d) => {
    const active = $$("input[type=checkbox]", d).some((i) => i.checked !== DEFAULT_CHECKED.has(i.id)) || $$("select", d).some((x) => x.value);
    if (active) d.open = true;
  }), 0);
}

window.resetFilters = resetFilters;
init();
