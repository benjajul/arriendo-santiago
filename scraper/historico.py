"""Base de datos histórica de avisos (arriendos y autos).

Cada corrida del scraper deja una "foto" de lo que se vio ese día, para después
analizar cómo cambian los precios, la oferta por comuna, los tipos de aviso, etc.
Todo es CSV comprimido (se abre con Excel, pandas, R o el SQLite que arma este
mismo módulo) y solo usa la biblioteca estándar de Python.

    historico/
      arriendos/
        avisos.csv.gz                     una fila por aviso visto alguna vez (sus características)
        observaciones/2026/2026-12-07.csv.gz   una fila por aviso visto ese día (precio de ese día)
        corridas.csv                      una fila por portal y corrida (cuántos avisos, UF, bloqueos)
      autos/                              misma estructura

Reglas
- Una observación = un aviso que el portal mostró ese día (su `last_seen`). Si un
  portal falló, sus avisos no tienen observación ese día (y corridas.csv lo dice).
- Es acumulativo e idempotente: registrar dos veces el mismo día no duplica nada;
  si GitHub y tu computador registran el mismo día, se juntan por aviso.
- avisos.csv.gz guarda la última versión conocida de cada aviso y su primera y
  última fecha vista. Los avisos que se dan de baja NO se borran del histórico.

Uso
    python -m scraper.historico registrar            # arriendos y autos, desde data/*.json
    python -m scraper.historico sqlite               # arma historico/historico.sqlite para analizar
    python -m scraper.historico resumen              # cuántos avisos y fechas hay
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import logging
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HIST = ROOT / "historico"
log = logging.getLogger("scraper")

# ------------------------------------------------------------------ qué se guarda
DATASETS = {
    "arriendos": {
        "state": ROOT / "data" / "estado.json",
        "meta": ROOT / "docs" / "data" / "meta.json",
        # características del aviso (cambian poco): avisos.csv.gz
        "avisos": [
            "key", "source", "url", "title", "comuna", "address", "lat", "lon",
            "bedrooms", "bathrooms", "area_useful_m2", "area_total_m2", "floor",
            "parking", "storage", "terrace", "washer_connection", "heating", "fridge",
            "kitchen_type", "stove_type", "furnished", "pets_allowed", "orientation",
            "elevator", "pool", "gym", "concierge", "bbq", "laundry", "direct_owner",
            "publisher", "project_units", "metro_station", "metro_dist_m", "fingerprint",
            "first_seen", "last_seen",
        ],
        # lo que se mira semana a semana: observaciones/<fecha>.csv.gz
        "obs": ["fecha", "key", "source", "comuna", "bedrooms", "price", "currency", "price_clp",
                "common_expenses_clp"],
    },
    "autos": {
        "state": ROOT / "data" / "autos_estado.json",
        "meta": ROOT / "docs" / "autos" / "data" / "meta.json",
        "avisos": [
            "key", "source", "url", "title", "brand", "model", "version", "year", "condition",
            "body", "body_original", "body_status", "body_source", "fuel", "transmission", "traction", "engine_l", "power_hp", "doors", "seats",
            "color", "seller_type", "seller", "region", "city", "single_owner", "owners",
            "maintenance_ok", "papers_ok", "warranty", "financing", "trade_in", "negotiable",
            "crashed", "catalog", "first_seen", "last_seen",
        ],
        "obs": ["fecha", "key", "source", "brand", "model", "year", "km", "price", "currency", "price_clp",
                "price_max_clp", "ref_price"],
    },
}
RUN_FIELDS = ["fecha", "portal", "ok", "avisos", "con_ficha", "pedidos", "errores", "bloqueos", "uf"]


# ------------------------------------------------------------------ CSV
def cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"        # 1 = sí, 0 = el aviso dice que no, vacío = no informa
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    data = buf.getvalue().encode("utf-8")
    if path.suffix == ".gz":
        # mtime=0: el mismo contenido da el mismo archivo (git no ve cambios falsos)
        # mtime=0 y sin nombre: el mismo contenido da el mismo archivo en cualquier computador
        with open(path, "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
            gz.write(data)
    else:
        path.write_bytes(data)


# ------------------------------------------------------------------ registrar
def observations(state: list[dict], fields: list[str]) -> dict[str, list[dict]]:
    """Observaciones por fecha: cada aviso en su última fecha vista y en sus cambios de precio previos."""
    by_date: dict[str, dict[str, dict]] = defaultdict(dict)
    for d in state:
        if not d.get("last_seen") or not d.get("key"):
            continue
        row = {k: cell(d.get(k)) for k in fields if k != "fecha"}
        by_date[d["last_seen"]][d["key"]] = {**row, "fecha": d["last_seen"]}
        # cambios de precio anteriores (price_history: [[fecha, precio_clp], ...])
        for fecha, precio in d.get("price_history") or []:
            if fecha and fecha < d["last_seen"]:
                by_date[fecha].setdefault(d["key"], {**row, "fecha": fecha, "price": "", "currency": "CLP",
                                                     "price_clp": cell(precio), "_previo": True})
    return by_date


def registrar(name: str, state: list[dict] | None = None, meta: dict | None = None) -> dict:
    cfg = DATASETS[name]
    if state is None:
        state = json.loads(cfg["state"].read_text(encoding="utf-8")) if cfg["state"].exists() else []
    if meta is None:
        meta = json.loads(cfg["meta"].read_text(encoding="utf-8")) if cfg["meta"].exists() else {}
    base = HIST / name
    if not state:
        return {"dataset": name, "avisos": 0, "fechas": []}

    # 1) observaciones por fecha (se juntan con lo ya registrado ese día)
    fechas = []
    for fecha, rows in sorted(observations(state, cfg["obs"]).items()):
        path = base / "observaciones" / fecha[:4] / f"{fecha}.csv.gz"
        merged = {r["key"]: r for r in read_csv(path)}
        for k, r in rows.items():
            if r.pop("_previo", False) and k in merged:
                continue   # un precio anterior reconstruido no pisa lo que se registró ese día
            merged[k] = r
        write_csv(path, cfg["obs"], sorted(merged.values(), key=lambda r: r["key"]))  # mismo contenido = mismo archivo
        fechas.append(fecha)

    # 2) avisos: última versión conocida, sin perder los que ya no están
    apath = base / "avisos.csv.gz"
    avisos = {r["key"]: r for r in read_csv(apath)}
    for d in state:
        if not d.get("key"):
            continue
        new = {k: cell(d.get(k)) for k in cfg["avisos"]}
        old = avisos.get(d["key"])
        if old:
            for k, v in old.items():           # lo que hoy no se informa se conserva
                if new.get(k, "") == "" and v != "":
                    new[k] = v
            new["first_seen"] = min(x for x in (old.get("first_seen"), new.get("first_seen")) if x) if (old.get("first_seen") or new.get("first_seen")) else ""
            new["last_seen"] = max(old.get("last_seen", ""), new.get("last_seen", ""))
        avisos[d["key"]] = new
    write_csv(apath, cfg["avisos"], sorted(avisos.values(), key=lambda r: r["key"]))

    # 3) corridas: una fila por portal y fecha
    rpath = base / "corridas.csv"
    runs = {(r["fecha"], r["portal"]): r for r in read_csv(rpath)}
    for portal, s in (meta.get("sources") or {}).items():
        if not s.get("date"):
            continue
        runs[(s["date"], portal)] = {
            "fecha": s["date"], "portal": portal, "ok": cell(bool(s.get("ok"))),
            "avisos": cell(s.get("listings")), "con_ficha": cell(s.get("with_detail")),
            "pedidos": cell(s.get("requests")), "errores": cell(s.get("errors")),
            "bloqueos": cell(s.get("blocked")), "uf": cell(meta.get("uf")),
        }
    write_csv(rpath, RUN_FIELDS, sorted(runs.values(), key=lambda r: (r["fecha"], r["portal"])))
    log.info("Histórico %s: %s avisos en total, observaciones de %s", name, len(avisos), ", ".join(fechas))
    return {"dataset": name, "avisos": len(avisos), "fechas": fechas}


def registrar_seguro(name: str, state=None, meta=None) -> None:
    """Para llamar desde el scraper: un problema con el histórico nunca debe frenar la publicación."""
    try:
        registrar(name, state, meta)
    except Exception as e:  # noqa: BLE001
        log.warning("No se pudo actualizar el histórico de %s: %s", name, e)


# ------------------------------------------------------------------ análisis
SQL_VIEWS = """
CREATE VIEW IF NOT EXISTS arriendos_semana AS
SELECT o.fecha, a.comuna, o.bedrooms AS dormitorios, a.source AS portal,
       COUNT(*) AS avisos,
       AVG(CAST(o.price_clp AS REAL)) AS precio_promedio,
       AVG(CAST(o.price_clp AS REAL) / NULLIF(CAST(a.area_useful_m2 AS REAL), 0)) AS precio_m2_promedio
FROM arriendos_observaciones o JOIN arriendos_avisos a USING (key)
WHERE o.price_clp <> ''
GROUP BY o.fecha, a.comuna, o.bedrooms, a.source;

CREATE VIEW IF NOT EXISTS arriendos_cambios_precio AS
SELECT key, MIN(fecha) AS desde, MAX(fecha) AS hasta,
       MIN(CAST(price_clp AS INTEGER)) AS precio_min, MAX(CAST(price_clp AS INTEGER)) AS precio_max,
       COUNT(DISTINCT price_clp) AS precios_distintos
FROM arriendos_observaciones WHERE price_clp <> ''
GROUP BY key HAVING precios_distintos > 1;

CREATE VIEW IF NOT EXISTS autos_semana AS
SELECT o.fecha, o.brand AS marca, o.model AS modelo, o.year AS anio, a.condition AS estado,
       COUNT(*) AS avisos, AVG(CAST(o.price_clp AS REAL)) AS precio_promedio,
       AVG(CAST(o.km AS REAL)) AS km_promedio
FROM autos_observaciones o JOIN autos_avisos a USING (key)
WHERE o.price_clp <> ''
GROUP BY o.fecha, o.brand, o.model, o.year, a.condition;
"""


def build_sqlite(out: Path = HIST / "historico.sqlite") -> Path:
    """Arma una base SQLite con todo el histórico (no se sube a GitHub: se rehace cuando quieras)."""
    if out.exists():
        out.unlink()
    con = sqlite3.connect(out)
    for name, cfg in DATASETS.items():
        base = HIST / name
        tables = {
            f"{name}_avisos": (cfg["avisos"], read_csv(base / "avisos.csv.gz")),
            f"{name}_corridas": (RUN_FIELDS, read_csv(base / "corridas.csv")),
        }
        obs = []
        for p in sorted((base / "observaciones").glob("*/*.csv.gz")):
            obs.extend(read_csv(p))
        tables[f"{name}_observaciones"] = (cfg["obs"], obs)
        for table, (fields, rows) in tables.items():
            con.execute(f"CREATE TABLE {table} ({', '.join(f'{c} TEXT' for c in fields)})")
            con.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(fields))})",
                            [[r.get(c, "") for c in fields] for r in rows])
        con.execute(f"CREATE INDEX IF NOT EXISTS ix_{name}_obs ON {name}_observaciones (key, fecha)")
        con.execute(f"CREATE INDEX IF NOT EXISTS ix_{name}_av ON {name}_avisos (key)")
    con.executescript(SQL_VIEWS)
    con.commit()
    con.close()
    return out


def resumen() -> dict:
    out = {}
    for name in DATASETS:
        base = HIST / name
        files = sorted((base / "observaciones").glob("*/*.csv.gz"))
        out[name] = {"avisos": len(read_csv(base / "avisos.csv.gz")),
                     "fechas": {p.name[:10]: len(read_csv(p)) for p in files}}
    return out


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["registrar", "sqlite", "resumen"])
    ap.add_argument("--dataset", choices=list(DATASETS), nargs="*", default=list(DATASETS))
    a = ap.parse_args(argv)
    if a.cmd == "registrar":
        for name in a.dataset:
            print(registrar(name))
    elif a.cmd == "sqlite":
        print("Listo:", build_sqlite())
    else:
        print(json.dumps(resumen(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
