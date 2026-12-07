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


def load_previous() -> dict[str, dict]:
    if not LISTINGS.exists():
        return {}
    try:
        return {d["key"]: d for d in json.loads(LISTINGS.read_text(encoding="utf-8"))}
    except (json.JSONDecodeError, KeyError):
        return {}


def merge(previous: dict[str, dict], fresh: list[dict], ok_sources: set[str], today: str) -> list[dict]:
    out: dict[str, dict] = {}
    for d in fresh:
        old = previous.get(d["key"])
        d["first_seen"] = old.get("first_seen", today) if old else today
        d["last_seen"] = today
        d["active"] = True
        if old and old.get("price_clp") and d.get("price_clp") and old["price_clp"] != d["price_clp"]:
            d["price_history"] = (old.get("price_history") or [[old.get("last_seen"), old["price_clp"]]]) + [[today, d["price_clp"]]]
        elif old and old.get("price_history"):
            d["price_history"] = old["price_history"]
        # no perder coordenadas ya geocodificadas
        if old and d.get("lat") is None and old.get("lat") is not None:
            d["lat"], d["lon"], d["geo_source"] = old["lat"], old["lon"], old.get("geo_source")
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
            d["also_in"] = [{"source": o["source"], "url": o["url"]} for o in ds
                            if o["source"] != d["source"]]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*", default=list(SOURCES))
    ap.add_argument("--max-pages", type=int)
    ap.add_argument("--max-details", type=int)
    ap.add_argument("--delay", type=float, default=2.5, help="segundos mínimos entre requests")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    client = PoliteClient(min_delay=args.delay, max_delay=args.delay * 1.8)

    fresh, report, ok_sources = [], {}, set()
    for name in args.sources:
        cls = SOURCES[name]
        src = cls(client)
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
        items = [it for it in items if it.comuna or it.lat is not None]  # solo RM reconocible
        fresh.extend(it.to_dict() for it in items)
        ok = len(items) > 0
        if ok:
            ok_sources.add(name)
        report[name] = {"ok": ok, "listings": len(items),
                        **{k: client.stats[k] - before[k] for k in client.stats}}
        log.info("[%s] %s avisos", name, len(items))
    client.close()

    merged = merge(load_previous(), fresh, ok_sources, today)
    mark_duplicates(merged)
    metro_data = metro.load(refresh=True)
    metro.annotate(merged, metro_data)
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
