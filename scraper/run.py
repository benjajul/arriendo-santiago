"""Corre todas las fuentes, fusiona con la corrida anterior y escribe docs/data/.

Uso:
    python -m scraper.run                       # todas las fuentes
    python -m scraper.run --sources yapo --max-pages 2 --max-details 20   # prueba rápida
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import date, datetime, timezone
from pathlib import Path

from . import metro
from .http import PoliteClient
from .normalize import uf_value
from .sources import SOURCES

log = logging.getLogger("scraper")
DATA_DIR = Path(__file__).resolve().parent.parent / "docs" / "data"
LISTINGS = DATA_DIR / "listings.json"
META = DATA_DIR / "meta.json"
KEEP_INACTIVE_DAYS = 30
# Campos que la página no usa: se quitan del JSON publicado para que cargue rápido en el celular.
# (La descripción completa sirve para detectar terraza, calefacción, etc. al leer la ficha, y se
#  queda en el aviso original.)
NOT_PUBLISHED = {"source_id", "geo_source", "property_type", "description", "metro_source", "metro_lines",
                 "area_total_m2", "published_at", "elevator", "pool", "gym", "near_metro"}
CONTROL = {"key", "source", "source_id", "url", "first_seen", "last_seen", "active", "price_history", "also_in"}


def load_previous() -> dict[str, dict]:
    if not LISTINGS.exists():
        return {}
    try:
        return {d["key"]: d for d in json.loads(LISTINGS.read_text(encoding="utf-8"))}
    except (json.JSONDecodeError, KeyError):
        return {}


def compact(d: dict) -> dict:
    """Deja solo lo que usa la página, sin campos vacíos (la página trata la ausencia como 'no informado')."""
    out = {k: v for k, v in d.items()
           if k not in NOT_PUBLISHED and v is not None and v != "" and v != [] and v != {}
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
    """Agrupa avisos con la misma huella en distintos portales."""
    groups: dict[str, list[dict]] = {}
    for d in items:
        if d.get("fingerprint") and d.get("price_clp") and d.get("bedrooms") is not None:
            groups.setdefault(d["fingerprint"], []).append(d)
    for fp, ds in groups.items():
        for d in ds:
            # mismo depto publicado en otros portales: se guarda el link de cada uno
            others = [{"source": o["source"], "url": o["url"]} for o in ds if o["source"] != d["source"]]
            if others:
                d["also_in"] = others
            else:
                d.pop("also_in", None)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*", default=list(SOURCES))
    ap.add_argument("--max-pages", type=int)
    ap.add_argument("--max-details", type=int)
    ap.add_argument("--delay", type=float, default=2.0, help="segundos mínimos entre requests (o el Crawl-delay del sitio si es mayor)")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    client = PoliteClient(min_delay=args.delay, max_delay=args.delay * 1.8)

    previous = load_previous()
    previous = {k: v for k, v in previous.items() if "EJEMPLO" not in v.get("source_id", "")}  # datos de muestra
    fresh, report, ok_sources = [], {}, set()
    for name in args.sources:
        cls = SOURCES[name]
        known = {k for k, v in previous.items() if v["source"] == name and v.get("detail_fetched")}
        src = cls(client, known=known)
        if args.max_pages:
            src.max_pages = args.max_pages
        if args.max_details is not None:
            src.max_details = args.max_details
        before = dict(client.stats)
        try:
            items = src.run()
        except Exception as e:  # noqa: BLE001
            log.exception("[%s] falló: %s", name, e)
            report[name] = {"ok": False, "error": str(e)[:300]}
            continue
        items = [it for it in items if (it.comuna or it.lat is not None) and it.price]  # RM y con precio
        fresh.extend(it.to_dict() for it in items)
        prev_active = sum(1 for v in previous.values() if v["source"] == name and v.get("active", True))
        ok = len(items) > 0
        # solo se dan de baja avisos si la fuente respondió completa (no si la cortaron a mitad)
        if ok and len(items) >= 0.6 * prev_active:
            ok_sources.add(name)
        if not ok:
            log.warning("[%s] el portal no entregó avisos: probablemente bloquea esta conexión "
                        "(pasa con los servidores de GitHub; corre actualizar_datos.bat en tu computador)", name)
        report[name] = {"ok": ok, "label": src.label, "listings": len(items),
                        "with_detail": sum(1 for it in items if it.detail_fetched or it.key in known),
                        **{k: client.stats[k] - before[k] for k in client.stats}}
        log.info("[%s] %s avisos", name, len(items))
    client.close()

    merged = merge(previous, fresh, ok_sources, today)
    mark_duplicates(merged)
    metro_data = metro.load(refresh=True)
    metro.annotate(merged, metro_data)
    merged = [compact(d) for d in merged]
    merged.sort(key=lambda d: (not d.get("active", True), d.get("price_clp") or 10**12))
    LISTINGS.write_text(json.dumps(merged, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    META.write_text(json.dumps({
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "uf": uf_value(),
        "total": len(merged),
        "active": sum(1 for d in merged if d.get("active", True)),
        "sources": report,
        "metro_stations": len(metro_data.get("stations", [])),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Escrito %s (%s avisos)", LISTINGS, len(merged))


if __name__ == "__main__":
    main()
