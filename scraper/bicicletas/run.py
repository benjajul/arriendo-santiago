"""Lee los portales de bicicletas, junta con la corrida anterior y escribe los datos.

- data/bicicletas_estado.json             estado completo (no se publica)
- docs/bicicletas/data/listings.json      lo que muestra la página
- docs/bicicletas/data/meta.json          fecha y resumen por portal

Uso:
    python -m scraper.bicicletas.run                          # todos los portales
    python -m scraper.bicicletas.run --max-pages 2            # prueba
    python -m scraper.bicicletas.run combine remoto_estado.json remoto_meta.json
"""
from __future__ import annotations

import argparse
import json
import logging
import statistics
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from ..combine import combine
from ..http import PoliteClient
from ..run import ROOT, _read_json, last_change, merge
from .fuentes import SOURCES

log = logging.getLogger("scraper")
DATA_DIR = ROOT / "docs" / "bicicletas" / "data"
LISTINGS = DATA_DIR / "listings.json"
META = DATA_DIR / "meta.json"
STATE = ROOT / "data" / "bicicletas_estado.json"
LAST_RUN = ROOT / "data" / "bicicletas_ultima_corrida.json"

NOT_STORED = {"source_id", "description"}
NOT_PUBLISHED = {"key", "last_seen", "active", "detail_fetched", "price_history", "price", "currency"}
PRECIO_MIN, PRECIO_MAX = 15_000, 25_000_000   # fuera de esto es un error del aviso ("$ 1", "$ 999.999.999")
MIN_REF = 8   # avisos parecidos necesarios para dar una mediana


def compact(d: dict) -> dict:
    out = {k: v for k, v in d.items() if k not in NOT_STORED and v is not None and v != "" and v != []
           and not (k == "detail_fetched" and v is False) and not (k == "electric" and v is False)}
    if out.get("images"):
        out["images"] = out["images"][:1]
    return out


def precio_valido(d: dict) -> None:
    p = d.get("price_clp")
    if p is not None and not (PRECIO_MIN <= p <= PRECIO_MAX):
        d["price_clp"] = None


def referencias(items: list[dict]) -> None:
    """Mediana por tipo, estado y material (o solo tipo y estado si son pocas): 'bajo la mediana'."""
    def claves(d):
        base = (d["bike_type"], d.get("condition"), None)
        return [(d["bike_type"], d.get("condition"), d["material"]), base] if d.get("material") else [base]

    grupos = defaultdict(list)
    for d in items:
        if d.get("active", True) and d.get("price_clp") and d.get("bike_type"):
            for k in claves(d):
                grupos[k].append(d["price_clp"])
    for d in items:
        for k in ("ref_price", "ref_n", "ref_group"):
            d.pop(k, None)
        if not d.get("bike_type") or not d.get("price_clp"):
            continue
        for k in claves(d):
            v = grupos.get(k, [])
            if len(v) >= MIN_REF:
                estado = {"nueva": "nuevas", "usada": "usadas"}.get(k[1] or "", "")
                d["ref_price"], d["ref_n"] = int(statistics.median(v)), len(v)
                d["ref_group"] = " ".join(x for x in (k[0], estado, f"de {k[2]}" if k[2] else "") if x)
                break


def publishable(d: dict) -> dict:
    out = {k: v for k, v in d.items() if k not in NOT_PUBLISHED}
    prev, when = last_change(d)
    if prev and d.get("price_clp") and abs(prev - d["price_clp"]) / prev >= 0.01:
        out["price_prev"], out["price_changed"] = prev, when
    return out


def write_all(state: list[dict], meta: dict) -> None:
    for d in state:
        precio_valido(d)
    referencias(state)
    state.sort(key=lambda d: (not d.get("active", True), d.get("price_clp") or 10**12))
    STATE.parent.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    page = [publishable(d) for d in state if d.get("active", True) and d.get("price_clp")]
    LISTINGS.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta["total"], meta["active"] = len(state), len(page)
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Escrito %s (%s bicicletas)", LISTINGS, len(page))
    from ..historico import registrar_seguro
    registrar_seguro("bicicletas", state, meta)


def load_previous() -> dict[str, dict]:
    return {d["key"]: d for d in _read_json(STATE, []) if isinstance(d, dict) and d.get("key")}


def scrape(args):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = date.today().isoformat()
    client = PoliteClient(min_delay=args.delay, max_delay=args.delay * 1.8)
    previous = load_previous()
    previous_meta = _read_json(META, {})
    fresh, report, ok_sources = [], {}, set()
    for name in args.sources:
        cls = SOURCES[name]
        src = cls(client)
        if args.max_pages:
            src.max_pages = args.max_pages
        if args.listing_minutes:
            src.listing_budget_s = args.listing_minutes * 60
        before = dict(client.stats)
        try:
            rows = [b.to_dict() for b in src.run() if b.price_clp]
        except Exception as e:  # noqa: BLE001
            log.exception("[%s] falló: %s", name, e)
            report[name] = {"ok": False, "label": cls.label, "error": str(e)[:300], "date": today}
            continue
        fresh.extend(rows)
        prev_active = sum(1 for v in previous.values() if v["source"] == name and v.get("active", True))
        ok = len(rows) > 0
        # solo se dan de baja avisos si la lectura fue completa (no si el tiempo máximo la cortó)
        if ok and src.listings_complete and len(rows) >= 0.6 * prev_active:
            ok_sources.add(name)
        report[name] = {"ok": ok, "label": src.label, "listings": len(rows), "complete": src.listings_complete,
                        "date": today, **{k: client.stats[k] - before[k] for k in client.stats}}
        log.info("[%s] %s bicicletas", name, len(rows))
    client.close()
    merged = [compact(d) for d in merge(previous, fresh, ok_sources, today)]
    sources = {**previous_meta.get("sources", {}),
               **{k: v for k, v in report.items() if v.get("ok") or k not in previous_meta.get("sources", {})}}
    LAST_RUN.parent.mkdir(parents=True, exist_ok=True)
    LAST_RUN.write_text(json.dumps({"date": today, "sources_ok": sorted(k for k, v in report.items() if v.get("ok"))}),
                        encoding="utf-8")
    write_all(merged, {"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sources": sources})


def combine_cmd(args):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    mine = set(args.mine or _read_json(LAST_RUN, {}).get("sources_ok", []))
    rows, meta = combine(load_previous(), _read_json(META, {}), _read_json(Path(args.remote_state), []),
                         _read_json(Path(args.remote_meta), {}), mine)
    write_all(rows, meta)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("combine")
    c.add_argument("remote_state")
    c.add_argument("remote_meta")
    c.add_argument("--mine", nargs="*")
    ap.add_argument("--sources", nargs="*", default=list(SOURCES), choices=list(SOURCES))
    ap.add_argument("--max-pages", type=int)
    ap.add_argument("--listing-minutes", type=float)
    ap.add_argument("--delay", type=float, default=2.0)
    args = ap.parse_args(argv)
    {"combine": combine_cmd}.get(args.cmd, scrape)(args)


if __name__ == "__main__":
    main()
