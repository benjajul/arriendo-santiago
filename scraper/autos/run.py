"""Corre los portales de autos, fusiona con la corrida anterior y escribe los datos.

- data/autos_estado.json        estado completo (no se publica)
- docs/autos/data/autos.json    lo que muestra la página
- docs/autos/data/meta.json     fecha, UF y resumen por portal

Uso:
    python -m scraper.autos.run                                   # todos los portales
    python -m scraper.autos.run --sources yapo --max-pages 2 --max-details 10   # prueba
    python -m scraper.autos.run combine remoto_estado.json remoto_meta.json     # junta con GitHub
"""
from __future__ import annotations

import argparse
import json
import logging
import statistics
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from ..extract import norm
from ..http import PoliteClient
from ..run import ROOT, _read_json, current_uf, merge
from ..combine import combine
from .sources import SOURCES

log = logging.getLogger("scraper")
DATA_DIR = ROOT / "docs" / "autos" / "data"
CARS = DATA_DIR / "autos.json"
META = DATA_DIR / "meta.json"
STATE = ROOT / "data" / "autos_estado.json"
LAST_RUN = ROOT / "data" / "autos_ultima_corrida.json"

NOT_STORED = {"source_id", "description"}
NOT_PUBLISHED = {"key", "last_seen", "active", "detail_fetched", "price_history", "price", "currency"}
MIN_SIMILAR = 4   # autos parecidos necesarios para dar un precio de referencia


def compact(d: dict) -> dict:
    out = {k: v for k, v in d.items()
           if k not in NOT_STORED and v is not None and v != "" and v != [] and v != {}
           and not (k == "detail_fetched" and v is False)}
    if out.get("images"):
        out["images"] = out["images"][:1]
    return out


def reprice(items: list[dict], uf: float) -> None:
    from .base import clean_price
    for d in items:
        if d.get("price") is not None:
            cur = d.get("currency") or "CLP"
            clp = clean_price(d["price"] * (uf if cur == "UF" else 1), "CLP") if cur in {"UF", "CLP"} else None
            d["price_clp"] = clp
        if not d.get("price_clp"):
            d.pop("price_clp", None)


def model_key(d: dict):
    if not d.get("brand") or not d.get("model") or not d.get("year"):
        return None
    return (norm(d["brand"]), norm(d["model"]).split(" ")[0])


def reference_prices(items: list[dict]) -> None:
    """Mediana de precio de autos de la misma marca, modelo y año (o ±1 año si hay pocos).

    Sirve para ver de un vistazo si un aviso está caro o barato frente a sus pares.
    """
    groups: dict[tuple, list[tuple[int, int, int]]] = defaultdict(list)
    for d in items:
        k = model_key(d)
        if k and d.get("active", True) and d.get("price_clp"):
            groups[k].append((d["year"], d["price_clp"], d.get("km") if d.get("km") is not None else -1))
    for d in items:
        d.pop("ref_price", None)
        d.pop("ref_n", None)
        d.pop("ref_years", None)
        k = model_key(d)
        if not k or not d.get("price_clp"):
            continue
        pool = groups.get(k, [])
        same = [p for y, p, _ in pool if y == d["year"]]
        span = 0
        if len(same) < MIN_SIMILAR:
            same = [p for y, p, _ in pool if abs(y - d["year"]) <= 1]
            span = 1
        if len(same) >= MIN_SIMILAR:
            d["ref_price"] = int(statistics.median(same))
            d["ref_n"] = len(same)
            if span:
                d["ref_years"] = 1


def mark_duplicates(items: list[dict]) -> None:
    """El mismo auto publicado en dos portales: misma marca, modelo, año, km (al millar) y precio (±$100.000)."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for d in items:
        d.pop("also_in", None)
        d.pop("dup", None)
        k = model_key(d)
        if not k or not d.get("active", True) or not d.get("km") or not d.get("price_clp"):
            continue
        groups[(*k, d["year"], round(d["km"] / 1000), round(d["price_clp"] / 100_000))].append(d)
    for gk, ds in groups.items():
        sources = {d["source"] for d in ds}
        if len(sources) < 2 or len(ds) > 2 * len(sources):
            continue
        for d in ds:
            others, seen = [], set()
            for o in ds:
                if o["source"] != d["source"] and o["source"] not in seen:
                    seen.add(o["source"])
                    others.append({"source": o["source"], "url": o["url"]})
            d["also_in"] = others
            d["dup"] = "-".join(map(str, gk))


def publishable(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in NOT_PUBLISHED}


def write_all(state: list[dict], meta: dict) -> None:
    mark_duplicates(state)
    reference_prices(state)
    state.sort(key=lambda d: (not d.get("active", True), d.get("price_clp") or 10**12))
    STATE.parent.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    page = [publishable(d) for d in state if d.get("active", True) and d.get("price_clp")]
    CARS.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta["total"], meta["active"] = len(state), len(page)
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Escrito %s (%s autos, %.1f MB)", CARS, len(page), CARS.stat().st_size / 1e6)
    from ..historico import registrar_seguro
    registrar_seguro("autos", state, meta)


def load_previous() -> dict[str, dict]:
    return {d["key"]: d for d in _read_json(STATE, []) if isinstance(d, dict) and d.get("key")}


FILL_FIELDS = ["price_clp", "brand", "model", "year", "km", "fuel", "transmission", "body", "seller_type",
               "region", "images", "single_owner", "maintenance_ok"]


def fill_report(items: list[dict]) -> dict:
    """% de avisos con cada dato: sirve para ver si un portal cambió su página."""
    n = max(len(items), 1)
    return {f: round(100 * sum(1 for d in items if d.get(f) not in (None, "", [])) / n) for f in FILL_FIELDS}


def scrape(args):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = date.today().isoformat()
    client = PoliteClient(min_delay=args.delay, max_delay=args.delay * 1.8)
    previous = load_previous()
    previous_meta = _read_json(META, {})
    fresh, report = [], {}
    ok_sources = set()
    for name in args.sources:
        cls = SOURCES[name]
        known = {k for k, v in previous.items() if v["source"] == name and v.get("detail_fetched")}
        src = cls(client, known=known)
        if args.max_pages:
            src.max_pages = args.max_pages
        if args.max_details is not None:
            src.max_details = args.max_details
        if args.detail_minutes:
            src.detail_budget_s = args.detail_minutes * 60
        before = dict(client.stats)
        try:
            cars = src.run()
        except Exception as e:  # noqa: BLE001
            log.exception("[%s] falló: %s", name, e)
            report[name] = {"ok": False, "label": cls.label, "error": str(e)[:300], "date": today}
            continue
        rows = [c.to_dict() for c in cars if c.price_clp and (c.brand or c.title)]
        fresh.extend(rows)
        prev_active = sum(1 for v in previous.values() if v["source"] == name and v.get("active", True))
        ok = len(rows) > 0
        if ok and len(rows) >= 0.6 * prev_active:
            ok_sources.add(name)
        if not ok:
            log.warning("[%s] sin avisos: el portal bloquea esta conexión o cambió su página "
                        "(revisa con SAVE_HTML_DIR=snapshots)", name)
        report[name] = {"ok": ok, "label": src.label, "listings": len(rows), "date": today,
                        "with_detail": sum(1 for r in rows if r.get("detail_fetched") or r["key"] in known),
                        "fill": fill_report(rows),
                        **{k: client.stats[k] - before[k] for k in client.stats}}
        log.info("[%s] %s autos con precio. Datos completos (%%): %s", name, len(rows), report[name]["fill"])
    client.close()

    merged = [compact(d) for d in merge(previous, fresh, ok_sources, today)]
    uf = current_uf(previous_meta)
    reprice(merged, uf)
    sources_report = {**previous_meta.get("sources", {}),
                      **{k: v for k, v in report.items() if v.get("ok") or k not in previous_meta.get("sources", {})}}
    LAST_RUN.parent.mkdir(parents=True, exist_ok=True)
    LAST_RUN.write_text(json.dumps({"date": today, "sources_ok": sorted(k for k, v in report.items() if v.get("ok"))}),
                        encoding="utf-8")
    write_all(merged, {"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "uf": uf, "sources": sources_report})


def combine_cmd(args):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    mine = set(args.mine or _read_json(LAST_RUN, {}).get("sources_ok", []))
    remote_rows = _read_json(Path(args.remote_state), [])
    remote_meta = _read_json(Path(args.remote_meta), {})
    rows, meta = combine(load_previous(), _read_json(META, {}), remote_rows, remote_meta, mine)
    log.info("Autos combinados: %s de esta corrida (%s) + %s de GitHub",
             sum(1 for d in rows if d["source"] in mine), ", ".join(sorted(mine)) or "ninguno",
             sum(1 for d in rows if d["source"] not in mine))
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
    ap.add_argument("--max-details", type=int)
    ap.add_argument("--detail-minutes", type=float)
    ap.add_argument("--delay", type=float, default=2.0)
    args = ap.parse_args(argv)
    (combine_cmd if args.cmd == "combine" else scrape)(args)


if __name__ == "__main__":
    main()
