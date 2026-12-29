"""Corre las fuentes, fusiona con la corrida anterior y escribe los datos.

Dos archivos:
- data/estado.json         estado completo (incluye avisos dados de baja, fechas y qué fichas
                           ya se leyeron). Lo usa el scraper; no se publica.
- docs/data/listings.json  solo lo que muestra la página (avisos activos, campos mínimos).
- docs/data/meta.json      fecha, UF y resumen por portal.

Secciones: arriendos (por defecto) y venta (casas y departamentos en venta, RM y V Región).
Cada una tiene su estado, sus datos publicados y su carpeta en el histórico.

Uso:
    python -m scraper.run                       # todas las fuentes
    python -m scraper.run --seccion venta       # venta de viviendas
    python -m scraper.run --sources yapo --max-pages 2 --max-details 20   # prueba rápida
"""
from __future__ import annotations

import argparse
from urllib.parse import urlparse
import json
import logging
from datetime import date, datetime, timezone
from pathlib import Path

from . import metro, normalize
from .http import PoliteClient
from .normalize import _UF_CACHE, REGION_DE_COMUNA, uf_value
from .sources import SOURCES
from .sources.arriendos_v import ARRIENDOS_V_SOURCES
from .sources.terrenos import TERRENOS_SOURCES
from .sources.vacaciones import VACACIONES_SOURCES
from .sources.venta import VENTA_SOURCES

log = logging.getLogger("scraper")
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "docs" / "data"
LISTINGS = DATA_DIR / "listings.json"
META = DATA_DIR / "meta.json"
STATE = ROOT / "data" / "estado.json"
LAST_RUN = ROOT / "data" / "ultima_corrida.json"  # qué portales se leyeron bien en esta corrida (no se sube)
KEEP_INACTIVE_DAYS = 30

SECCIONES = {
    "arriendos": {"data": ROOT / "docs" / "data", "state": ROOT / "data" / "estado.json",
                  "last_run": ROOT / "data" / "ultima_corrida.json", "sources": SOURCES, "regiones": {"RM"}},
    "venta": {"data": ROOT / "docs" / "venta" / "data", "state": ROOT / "data" / "venta_estado.json",
              "last_run": ROOT / "data" / "venta_ultima_corrida.json", "sources": VENTA_SOURCES, "regiones": {"RM", "V"}},
    "arriendos_v": {"data": ROOT / "docs" / "arriendos-v" / "data", "state": ROOT / "data" / "arriendos_v_estado.json",
                    "last_run": ROOT / "data" / "arriendos_v_ultima_corrida.json", "sources": ARRIENDOS_V_SOURCES,
                    "regiones": {"V"}},
    "terrenos": {"data": ROOT / "docs" / "terrenos" / "data", "state": ROOT / "data" / "terrenos_estado.json",
                 "last_run": ROOT / "data" / "terrenos_ultima_corrida.json", "sources": TERRENOS_SOURCES,
                 "regiones": {"RM", "V"}},
    "vacaciones": {"data": ROOT / "docs" / "vacaciones" / "data", "state": ROOT / "data" / "vacaciones_estado.json",
                   "last_run": ROOT / "data" / "vacaciones_ultima_corrida.json", "sources": VACACIONES_SOURCES,
                   "regiones": {"V", "VI"}},
}
SECCION = "arriendos"
ACTIVE_SOURCES = SOURCES


def configurar(nombre: str) -> None:
    """Apunta rutas, portales y reglas a la sección pedida (arriendos o venta)."""
    global SECCION, DATA_DIR, LISTINGS, META, STATE, LAST_RUN, ACTIVE_SOURCES
    cfg = SECCIONES[nombre]
    SECCION, ACTIVE_SOURCES = nombre, cfg["sources"]
    DATA_DIR, STATE, LAST_RUN = cfg["data"], cfg["state"], cfg["last_run"]
    LISTINGS, META = DATA_DIR / "listings.json", DATA_DIR / "meta.json"
    normalize.REGIONES = set(cfg["regiones"])
    if nombre in ("venta", "arriendos_v", "terrenos", "vacaciones"):  # importan el tipo (casa, depto, pieza) y el terreno de las casas
        NOT_STORED.difference_update({"property_type", "area_total_m2"})
    else:
        NOT_STORED.update({"property_type", "area_total_m2"})

# No se guardan: la descripción completa solo sirve para detectar terraza, calefacción, etc.
# al leer la ficha, y sigue disponible en el aviso original.
NOT_STORED = {"source_id", "geo_source", "property_type", "description", "metro_source", "metro_lines",
              "area_total_m2", "published_at", "near_metro"}
# Solo para el scraper: no van a la página.
NOT_PUBLISHED = {"key", "last_seen", "active", "detail_fetched", "price_history"}
CONTROL = {"key", "source", "source_id", "url", "first_seen", "last_seen", "active", "price_history", "also_in"}


# ------------------------------------------------------------------ lectura
def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def load_previous() -> dict[str, dict]:
    """Estado anterior. Si aún no existe data/estado.json, usa el listings.json publicado (versión antigua)."""
    rows = _read_json(STATE, None)
    if rows is None:
        rows = _read_json(LISTINGS, [])
    return {d["key"]: d for d in rows if isinstance(d, dict) and d.get("key")}


# ------------------------------------------------------------------ fusión
def compact(d: dict) -> dict:
    """Quita campos vacíos o que no se guardan (la página trata la ausencia como 'no informado')."""
    out = {k: v for k, v in d.items()
           if k not in NOT_STORED and v is not None and v != "" and v != [] and v != {}
           and not (k == "detail_fetched" and v is False)}
    if out.get("lat") is not None:
        out["lat"], out["lon"] = round(out["lat"], 5), round(out["lon"], 5)
        out.pop("metro_station", None)  # con coordenadas, la página calcula la estación más cercana
    if out.get("images"):
        out["images"] = out["images"][:1]
    if out.get("area_useful_m2"):
        out["area_useful_m2"] = round(out["area_useful_m2"], 1)
    return out


def merge(previous: dict[str, dict], fresh: list[dict], ok_sources: set[str], today: str) -> list[dict]:
    out: dict[str, dict] = {}
    for d in fresh:
        old = previous.get(d["key"])
        if old:
            # lo que no trae la tarjeta de esta semana se conserva de la ficha leída antes
            for k, v in old.items():
                cur = d.get(k)
                if k not in CONTROL and (cur is None or cur == "" or cur == [] or (k == "detail_fetched" and cur is False)):
                    d[k] = v
        d["first_seen"] = old.get("first_seen", today) if old else today
        d["last_seen"] = today
        d["active"] = True
        if old and old.get("price_clp") and d.get("price_clp") and old["price_clp"] != d["price_clp"]:
            d["price_history"] = (old.get("price_history") or [[old.get("last_seen"), old["price_clp"]]]) + [[today, d["price_clp"]]]
        elif old and old.get("price_history"):
            d["price_history"] = old["price_history"]
        out[d["key"]] = d

    for key, old in previous.items():
        if key in out:
            continue
        if old["source"] in ok_sources:
            old["active"] = False  # la fuente corrió bien y el aviso ya no está
        last = old.get("last_seen") or today
        if (date.fromisoformat(today) - date.fromisoformat(last)).days <= KEEP_INACTIVE_DAYS:
            out[key] = old
    return list(out.values())


def mark_duplicates(items: list[dict]) -> None:
    """Marca el mismo depto publicado en otro portal (misma comuna, dormitorios, baños, m² y precio).

    Solo se compara cuando el aviso trae baños y m²: sin esos datos hay demasiadas coincidencias falsas.
    """
    groups: dict[tuple, list[dict]] = {}
    for d in items:
        d.pop("also_in", None)
        d.pop("fingerprint", None)
        if not d.get("active", True):
            continue
        if None in (d.get("comuna"), d.get("bedrooms"), d.get("bathrooms"), d.get("area_useful_m2"), d.get("price_clp")):
            continue
        k = (d["comuna"], d["bedrooms"], d["bathrooms"], round(d["area_useful_m2"]), round(d["price_clp"] / 10_000))
        groups.setdefault(k, []).append(d)
    for ds in groups.values():
        sources = {d["source"] for d in ds}
        if len(sources) < 2 or len(ds) > 2 * len(sources):  # grupos grandes = coincidencia, no duplicado
            continue
        for d in ds:
            others, seen = [], set()
            for o in ds:
                if o["source"] != d["source"] and o["source"] not in seen:
                    seen.add(o["source"])
                    others.append({"source": o["source"], "url": o["url"]})
            d["also_in"] = others
            d["fingerprint"] = "-".join(str(x) for x in (d["comuna"], d["bedrooms"], d["bathrooms"],
                                                         round(d["area_useful_m2"]), round(d["price_clp"] / 10_000)))


def fix_price(d: dict) -> None:
    """Corrige precios mal escritos por quien publica (pasa a menudo en Yapo y Chilepropiedades):
    "$ 19" es UF 19, "$ 450" es $450.000. Montos imposibles para un arriendo quedan sin precio
    (y no se muestran)."""
    p, cur = d.get("price"), d.get("currency") or "CLP"
    if not p:
        return
    if cur == "CLP":
        if p < 100:
            d["currency"] = "UF"
        elif p < 2_000:
            d["price"] = p * 1_000
        elif p < 60_000 or p > 15_000_000:
            d["price"] = d["price_clp"] = None
    elif cur == "UF" and not (1 <= p <= 400):  # más de 400 UF al mes suele ser un precio de venta
        d["price"] = d["price_clp"] = None


def fix_price_venta(d: dict) -> None:
    """Precios de venta: "$ 4.500" es UF 4.500; fuera de UF 300 a 200.000 (o $5 millones a
    $30.000 millones) es un error del aviso (arriendo publicado como venta, precio por m²...)."""
    p, cur = d.get("price"), d.get("currency") or "CLP"
    if not p:
        return
    if cur == "CLP" and 300 <= p <= 200_000:
        d["currency"] = "UF"
    elif cur == "CLP" and not (5_000_000 <= p <= 30_000_000_000):
        d["price"] = d["price_clp"] = None
    elif cur == "UF" and not (300 <= p <= 200_000):
        d["price"] = d["price_clp"] = None


def fix_price_terreno(d: dict) -> None:
    """Terrenos: de UF 100 (una parcela chica lejos) a UF 2 millones (un paño industrial grande).
    "$ 4.500" es UF 4.500; lo de afuera es un error del aviso ("UF 90.000.000")."""
    p, cur = d.get("price"), d.get("currency") or "CLP"
    if not p:
        return
    if cur == "CLP" and 100 <= p <= 200_000:
        d["currency"] = "UF"
    elif cur == "CLP" and not (2_000_000 <= p <= 80_000_000_000):
        d["price"] = d["price_clp"] = None
    elif cur == "UF" and not (100 <= p <= 2_000_000):
        d["price"] = d["price_clp"] = None


def fix_price_vacaciones(d: dict) -> None:
    """Por noche: de $8.000 a $3 millones; por semana o mes, hasta $30 millones."""
    p, cur = d.get("price"), d.get("currency") or "CLP"
    if not p:
        return
    if cur == "UF":
        if not (0.3 <= p <= 800):
            d["price"] = d["price_clp"] = None
        return
    tope = 3_000_000 if d.get("price_period", "noche") == "noche" else 30_000_000
    if not (8_000 <= p <= tope):
        d["price"] = d["price_clp"] = None


def reprice_uf(items: list[dict], uf: float) -> None:
    """Corrige precios y pasa los avisos en UF a pesos con la UF del día."""
    for d in items:
        {"venta": fix_price_venta, "terrenos": fix_price_terreno, "vacaciones": fix_price_vacaciones}.get(SECCION, fix_price)(d)
        if d.get("price") and d.get("currency") == "UF":
            d["price_clp"] = int(round(d["price"] * uf))
        elif d.get("price") and d.get("currency", "CLP") == "CLP":
            d["price_clp"] = int(round(d["price"]))


def last_change(d: dict):
    """(precio anterior, fecha del cambio) según price_history, o (None, None)."""
    hist = [h for h in d.get("price_history") or [] if h and h[1]]
    for i in range(len(hist) - 1, 0, -1):
        if hist[i][1] != hist[i - 1][1]:
            return hist[i - 1][1], hist[i][0]
    return None, None


def publishable(d: dict) -> dict:
    out = {k: v for k, v in d.items() if k not in NOT_PUBLISHED}
    prev, when = last_change(d)
    # Solo cambios reales del aviso: en avisos en UF el precio en pesos cambia con la UF, no con el dueño
    if prev and d.get("price_clp") and d.get("currency") != "UF" and abs(prev - d["price_clp"]) / prev >= 0.01:
        out["price_prev"], out["price_changed"] = prev, when
    if out.get("currency") != "UF":  # en pesos basta price_clp
        out.pop("currency", None)
        out.pop("price", None)
    if not out.get("also_in"):
        out.pop("fingerprint", None)
    return out


def write_all(state: list[dict], meta: dict) -> None:
    """Escribe el estado completo y la versión liviana que lee la página."""
    mark_duplicates(state)
    state.sort(key=lambda d: (not d.get("active", True), d.get("price_clp") or 10**12))
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    page = [publishable(d) for d in state if d.get("active", True) and d.get("price_clp")]
    LISTINGS.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta["total"] = len(state)
    meta["active"] = len(page)
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Escrito %s (%s avisos activos, %.1f MB)", LISTINGS, len(page), LISTINGS.stat().st_size / 1e6)
    from .historico import registrar_seguro
    registrar_seguro(SECCION, state, meta)


def current_uf(previous_meta: dict) -> float:
    uf = uf_value()
    if _UF_CACHE.get("fallback") and previous_meta.get("uf"):
        uf = float(previous_meta["uf"])  # sin conexión a mindicador.cl: la última UF conocida
    return uf


# ------------------------------------------------------------------ principal
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seccion", choices=list(SECCIONES), default="arriendos")
    ap.add_argument("--sources", nargs="*")
    ap.add_argument("--max-pages", type=int)
    ap.add_argument("--max-details", type=int)
    ap.add_argument("--detail-minutes", type=float, help="minutos máximos leyendo fichas por portal (en tu computador puede ser más)")
    ap.add_argument("--listing-minutes", type=float, help="minutos máximos leyendo listados por portal (venta: cada semana empieza por otra búsqueda)")
    ap.add_argument("--delay", type=float, default=2.0, help="segundos mínimos entre requests (o el Crawl-delay del sitio si es mayor)")
    ap.add_argument("--rehacer", action="store_true", help="solo rehace los datos publicados desde el estado guardado (sin leer portales)")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    configurar(args.seccion)
    args.sources = args.sources or list(ACTIVE_SOURCES)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if args.rehacer:
        write_all(list(load_previous().values()), _read_json(META, {}))
        return
    today = date.today().isoformat()
    client = PoliteClient(min_delay=args.delay, max_delay=args.delay * 1.8)

    previous = load_previous()
    previous_meta = _read_json(META, {})
    fresh, report, ok_sources = [], {}, set()
    for name in args.sources:
        cls = ACTIVE_SOURCES[name]
        known = {k for k, v in previous.items() if v["source"] == name and v.get("detail_fetched")}
        src = cls(client, known=known)
        if getattr(cls, "pacing", None):   # portales que piden ir más lento
            client.host_delay[urlparse(cls.base_url).netloc] = cls.pacing
        if args.max_pages:
            src.max_pages = args.max_pages
        if args.max_details is not None:
            src.max_details = args.max_details
        if args.listing_minutes:
            src.listing_budget_s = args.listing_minutes * 60
        if args.detail_minutes:
            src.detail_budget_s = args.detail_minutes * 60
            src.max_details = max(src.max_details, int(args.detail_minutes * 20))
        before = dict(client.stats)
        try:
            items = src.run()
        except Exception as e:  # noqa: BLE001
            log.exception("[%s] falló: %s", name, e)
            report[name] = {"ok": False, "label": cls.label, "error": str(e)[:300]}
            continue
        if getattr(src, "turno", None) and not items:
            # semana que no le toca (Portal Inmobiliario se turna): sus avisos y su último reporte quedan como estaban
            log.info("[%s] %s", name, src.turno)
            continue
        items = [it for it in items if (it.comuna or it.lat is not None) and it.price]  # RM y con precio
        fresh.extend(it.to_dict() for it in items)
        prev_active = sum(1 for v in previous.values() if v["source"] == name and v.get("active", True))
        ok = len(items) > 0
        # solo se dan de baja avisos si la fuente respondió completa (no si la cortaron a mitad)
        if ok and src.listings_complete and len(items) >= 0.6 * prev_active:
            ok_sources.add(name)
        if not ok:
            log.warning("[%s] el portal no entregó avisos: probablemente bloquea esta conexión "
                        "(pasa con los servidores de GitHub; corre actualizar_datos.bat en tu computador)", name)
        report[name] = {"ok": ok, "label": src.label, "listings": len(items), "complete": src.listings_complete, "turno": getattr(src, "turno", None),
                        "with_detail": sum(1 for it in items if it.detail_fetched or it.key in known),
                        "date": today, **{k: client.stats[k] - before[k] for k in client.stats}}
        log.info("[%s] %s avisos", name, len(items))
    client.close()

    merged = merge(previous, fresh, ok_sources, today)
    metro_data = metro.load(refresh=True)
    for d in merged:
        if d.get("comuna") and SECCION != "arriendos":
            d["region"] = REGION_DE_COMUNA.get(d["comuna"])
    metro.annotate([d for d in merged if d.get("region", "RM") == "RM"], metro_data)
    merged = [compact(d) for d in merged]
    uf = current_uf(previous_meta)
    reprice_uf(merged, uf)
    # el resumen conserva el último reporte de los portales que no se leyeron en esta corrida
    sources_report = {**previous_meta.get("sources", {}), **{k: v for k, v in report.items() if v.get("ok") or k not in previous_meta.get("sources", {})}}
    LAST_RUN.parent.mkdir(parents=True, exist_ok=True)
    LAST_RUN.write_text(json.dumps({"date": today, "sources_ok": sorted(k for k, v in report.items() if v.get("ok"))}),
                        encoding="utf-8")
    write_all(merged, {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "uf": uf,
        "sources": sources_report,
        "metro_stations": len(metro_data.get("stations", [])),
    })


if __name__ == "__main__":
    main()
