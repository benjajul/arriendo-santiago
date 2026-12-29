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
        versiones.csv.gz                  cambios en las características de un aviso (antes → después)
      autos/, venta/, terrenos/, …        misma estructura, una carpeta por sección
      series/semanal.csv                  serie semanal por sección, comuna y tipo (mediana, altas, bajas)
      esquema.sql                         esquema de la base SQLite que arma este módulo

Reglas
- Una observación = un aviso que el portal mostró ese día (su `last_seen`). Si un
  portal falló, sus avisos no tienen observación ese día (y corridas.csv lo dice).
- Es acumulativo e idempotente: registrar dos veces el mismo día no duplica nada;
  si GitHub y tu computador registran el mismo día, se juntan por aviso.
- avisos.csv.gz guarda la última versión conocida de cada aviso y su primera y
  última fecha vista. Los avisos que se dan de baja NO se borran del histórico.

Uso
    python -m scraper.historico registrar            # arriendos y autos, desde data/*.json
    python -m scraper.historico sqlite               # arma historico/historico.sqlite (tipada, con vistas)
    python -m scraper.historico series               # rehace historico/series/semanal.csv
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
import statistics
from collections import defaultdict
from datetime import date, timedelta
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
    "venta": {
        "state": ROOT / "data" / "venta_estado.json",
        "meta": ROOT / "docs" / "venta" / "data" / "meta.json",
        "avisos": [
            "key", "source", "url", "title", "property_type", "region", "comuna", "address", "lat", "lon",
            "bedrooms", "bathrooms", "area_useful_m2", "area_total_m2", "floor", "parking", "storage",
            "terrace", "heating", "kitchen_type", "orientation", "elevator", "pool", "gym", "concierge",
            "bbq", "direct_owner", "publisher", "project_units", "metro_station", "metro_dist_m",
            "fingerprint", "first_seen", "last_seen",
        ],
        "obs": ["fecha", "key", "source", "comuna", "property_type", "bedrooms", "price", "currency",
                "price_clp", "common_expenses_clp"],
    },
    "arriendos_v": {
        "state": ROOT / "data" / "arriendos_v_estado.json",
        "meta": ROOT / "docs" / "arriendos-v" / "data" / "meta.json",
        "avisos": [
            "key", "source", "url", "title", "property_type", "region", "comuna", "address", "lat", "lon",
            "bedrooms", "bathrooms", "area_useful_m2", "area_total_m2", "floor", "parking", "storage",
            "terrace", "heating", "kitchen_type", "orientation", "elevator", "pool", "gym", "concierge",
            "bbq", "furnished", "pets_allowed", "washer_connection", "direct_owner", "publisher", "project_units", "metro_station", "metro_dist_m",
            "fingerprint", "first_seen", "last_seen",
        ],
        "obs": ["fecha", "key", "source", "comuna", "property_type", "bedrooms", "price", "currency",
                "price_clp", "common_expenses_clp"],
    },
    "terrenos": {
        "state": ROOT / "data" / "terrenos_estado.json",
        "meta": ROOT / "docs" / "terrenos" / "data" / "meta.json",
        "avisos": [
            "key", "source", "url", "title", "property_type", "region", "comuna", "address", "lat", "lon",
            "area_total_m2", "area_useful_m2", "bedrooms", "bathrooms", "direct_owner", "publisher",
            "fingerprint", "first_seen", "last_seen",
        ],
        "obs": ["fecha", "key", "source", "comuna", "property_type", "area_total_m2", "price", "currency",
                "price_clp"],
    },
    "vacaciones": {
        "state": ROOT / "data" / "vacaciones_estado.json",
        "meta": ROOT / "docs" / "vacaciones" / "data" / "meta.json",
        "avisos": [
            "key", "source", "url", "title", "property_type", "region", "comuna", "address", "lat", "lon",
            "bedrooms", "bathrooms", "guests", "area_useful_m2", "price_period", "sea_view", "pool", "bbq",
            "parking", "pets_allowed", "direct_owner", "publisher", "fingerprint", "first_seen", "last_seen",
        ],
        "obs": ["fecha", "key", "source", "comuna", "property_type", "bedrooms", "guests", "price_period",
                "price", "currency", "price_clp"],
    },
    "bicicletas": {
        "state": ROOT / "data" / "bicicletas_estado.json",
        "meta": ROOT / "docs" / "bicicletas" / "data" / "meta.json",
        "avisos": [
            "key", "source", "url", "title", "region", "city", "condition", "bike_type", "brand", "wheel", "size",
            "material", "suspension", "electric", "year", "fingerprint", "first_seen", "last_seen",
        ],
        "obs": ["fecha", "key", "source", "bike_type", "condition", "brand", "price", "currency", "price_clp"],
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

# Núcleo común: las mismas columnas para todas las secciones, para comparar y agregar
# sin escribir SQL distinto por sección. Cada valor es el nombre de una columna del
# aviso o una función que recibe el aviso (dict de texto) y devuelve el valor.
def _dorm(a):
    b = a.get("bedrooms", "")
    return f"{b}D" if b not in ("", None) else ""


NUCLEO = {
    "arriendos": {"region": lambda a: "Metropolitana", "comuna": "comuna", "tipo": _dorm,
                  "superficie_m2": "area_useful_m2", "segmento": _dorm},
    "arriendos_v": {"region": lambda a: "Valparaíso", "comuna": "comuna", "tipo": "property_type",
                    "superficie_m2": "area_useful_m2",
                    "segmento": lambda a: " ".join(x for x in (a.get("property_type", ""), _dorm(a)) if x)},
    "venta": {"region": lambda a: {"RM": "Metropolitana", "V": "Valparaíso"}.get(a.get("region", ""), ""),
              "comuna": "comuna", "tipo": "property_type", "superficie_m2": "area_useful_m2",
              "segmento": lambda a: " ".join(x for x in (a.get("property_type", ""), _dorm(a)) if x)},
    "terrenos": {"region": lambda a: {"RM": "Metropolitana", "V": "Valparaíso"}.get(a.get("region", ""), ""),
                 "comuna": "comuna", "tipo": "property_type", "superficie_m2": "area_total_m2",
                 "segmento": "property_type"},
    "vacaciones": {"region": lambda a: {"V": "Valparaíso", "VI": "O'Higgins"}.get(a.get("region", ""), ""),
                   "comuna": "comuna", "tipo": "property_type", "superficie_m2": "area_useful_m2",
                   "segmento": lambda a: " ".join(x for x in (a.get("property_type", ""), a.get("price_period", "")) if x)},
    "bicicletas": {"region": lambda a: {"RM": "Metropolitana", "V": "Valparaíso"}.get(a.get("region", ""), ""),
                   "comuna": "city", "tipo": "bike_type", "superficie_m2": None,
                   "segmento": lambda a: " ".join(x for x in (a.get("bike_type", ""), a.get("condition", "")) if x)},
    "autos": {"region": "region", "comuna": "city", "tipo": "body", "superficie_m2": None,
              "segmento": lambda a: " ".join(x for x in (a.get("brand", ""), a.get("model", "")) if x)},
}
# Secciones nuevas (venta de viviendas, terrenos, arriendos V Región, vacaciones): basta
# sumar su entrada en DATASETS y NUCLEO; las tablas, vistas y series se arman solas.

# Columnas que no cuentan como "cambio de características" (cambian en cada corrida)
NO_VERSIONAR = {"key", "first_seen", "last_seen", "metro_dist_m", "metro_station", "fingerprint"}
VERSION_FIELDS = ["fecha", "key", "campo", "antes", "despues"]
RUN_FIELDS = ["fecha", "portal", "ok", "avisos", "con_ficha", "pedidos", "errores", "bloqueos", "uf",
              "lectura_completa"]   # 0 = el tiempo máximo cortó los listados (no sirve para dar bajas)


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
    cambios = []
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
            # un dato que cambia de un valor a otro (no el que aparece por primera vez) queda registrado
            for k in cfg["avisos"]:
                if k not in NO_VERSIONAR and old.get(k, "") not in ("", new.get(k, "")) and new.get(k, "") != "":
                    cambios.append({"fecha": new.get("last_seen") or "", "key": d["key"], "campo": k,
                                    "antes": old[k], "despues": new[k]})
        avisos[d["key"]] = new
    write_csv(apath, cfg["avisos"], sorted(avisos.values(), key=lambda r: r["key"]))
    if cambios:
        vpath = base / "versiones.csv.gz"
        prev = read_csv(vpath)
        seen = {(r["fecha"], r["key"], r["campo"]) for r in prev}
        prev += [c for c in cambios if (c["fecha"], c["key"], c["campo"]) not in seen]
        write_csv(vpath, VERSION_FIELDS, sorted(prev, key=lambda r: (r["fecha"], r["key"], r["campo"])))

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
            "lectura_completa": cell(s.get("complete")) if "complete" in s else "",
        }
    write_csv(rpath, RUN_FIELDS, sorted(runs.values(), key=lambda r: (r["fecha"], r["portal"])))
    log.info("Histórico %s: %s avisos en total, observaciones de %s", name, len(avisos), ", ".join(fechas))
    return {"dataset": name, "avisos": len(avisos), "fechas": fechas}


def registrar_seguro(name: str, state=None, meta=None) -> None:
    """Para llamar desde el scraper: un problema con el histórico nunca debe frenar la publicación."""
    try:
        registrar(name, state, meta)
        escribir_series()
    except Exception as e:  # noqa: BLE001
        log.warning("No se pudo actualizar el histórico de %s: %s", name, e)


# ------------------------------------------------------------------ análisis
def _num(v):
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def _get(row: dict, spec):
    if spec is None:
        return ""
    return spec(row) if callable(spec) else row.get(spec, "")


def _lunes(fecha: str) -> str:
    d = date.fromisoformat(fecha)
    return (d - timedelta(days=d.weekday())).isoformat()


def cargar(name: str) -> dict:
    """Lee una sección completa del histórico y calcula fechas de alta y baja de cada aviso.

    Baja = primera corrida *completa* del mismo portal posterior a la última vez que se vio
    el aviso. Si el portal falló o se leyó solo una parte, no se cuenta como baja.
    """
    base = HIST / name
    avisos = {r["key"]: r for r in read_csv(base / "avisos.csv.gz")}
    obs = []
    for p in sorted((base / "observaciones").glob("*/*.csv.gz")):
        obs.extend(read_csv(p))
    runs = read_csv(base / "corridas.csv")
    marcar_completas(runs)
    ok_by_portal = defaultdict(list)
    for r in runs:
        if r["completa"] == "1":
            ok_by_portal[r["portal"]].append(r["fecha"])
    for v in ok_by_portal.values():
        v.sort()
    seen = defaultdict(list)
    for o in obs:
        seen[o["key"]].append(o["fecha"])
    vida = {}
    for k, fechas in seen.items():
        alta, ultima = min(fechas), max(fechas)
        portal = (avisos.get(k) or {}).get("source") or k.split(":")[0]
        baja = next((f for f in ok_by_portal.get(portal, []) if f > ultima), "")
        vida[k] = (alta, ultima, baja)
    return {"avisos": avisos, "obs": obs, "runs": runs, "vida": vida,
            "versiones": read_csv(base / "versiones.csv.gz")}


# Portales que se leen por muestra (una parte distinta cada semana): que un aviso no
# aparezca no dice nada, así que nunca se infieren bajas de ellos.
MUESTREO = {"chileautos"}


def marcar_completas(runs: list[dict], umbral: float = 0.7) -> None:
    """Una corrida es completa si se leyó bien y trajo al menos el 70 % de los avisos de la
    mediana de las corridas exitosas de ese portal. Una lectura parcial (tiempo máximo,
    bloqueo a mitad de camino) no debe hacer pensar que miles de avisos se dieron de baja."""
    por_portal = defaultdict(list)
    for r in runs:
        if r.get("ok") == "1" and _num(r.get("avisos")):
            por_portal[r["portal"]].append(_num(r["avisos"]))
    for r in runs:
        n, ref = _num(r.get("avisos")), por_portal.get(r["portal"])
        r["completa"] = "1" if r["portal"] not in MUESTREO and r.get("lectura_completa") != "0" and r.get("ok") == "1" and n and ref and n >= umbral * statistics.median(ref) else "0"


SERIE_FIELDS = ["vertical", "semana", "nivel", "region", "comuna", "tipo", "portales", "avisos",
                "p25_clp", "mediana_clp", "p75_clp", "mediana_m2_clp", "altas", "bajas"]


def _cuartiles(xs):
    xs = sorted(xs)
    if len(xs) < 4:
        m = statistics.median(xs) if xs else None
        return m, m, m
    q = statistics.quantiles(xs, n=4, method="inclusive")
    return q[0], q[1], q[2]


def series_semanales(name: str, data: dict | None = None) -> list[dict]:
    """Oferta semanal: por semana (lunes), el último precio de cada aviso visto esa semana.

    Niveles: total de la sección, por comuna y por comuna + tipo (dormitorios, carrocería…).
    Solo se publican grupos con 5 avisos o más.
    """
    data = data or cargar(name)
    core = NUCLEO.get(name, {})
    ultimo = {}
    for o in data["obs"]:
        if o.get("price_clp") in ("", None):
            continue
        k = (_lunes(o["fecha"]), o["key"])
        if k not in ultimo or o["fecha"] >= ultimo[k]["fecha"]:
            ultimo[k] = o
    altas, bajas = defaultdict(set), defaultdict(set)
    for key, (alta, _, baja) in data["vida"].items():
        altas[_lunes(alta)].add(key)
        if baja:
            bajas[_lunes(baja)].add(key)
    grupos = defaultdict(list)
    for (semana, key), o in ultimo.items():
        a = data["avisos"].get(key, {})
        reg, com, tip = _get(a, core.get("region")), _get(a, core.get("comuna")), _get(a, core.get("tipo"))
        precio = _num(o["price_clp"])
        m2 = _num(_get(a, core.get("superficie_m2")))
        fila = (key, precio, precio / m2 if precio and m2 and m2 > 10 else None, a.get("source") or key.split(":")[0])
        grupos[(semana, "total", "", "", "")].append(fila)
        if com:
            grupos[(semana, "comuna", reg, com, "")].append(fila)
            if tip:
                grupos[(semana, "comuna_tipo", reg, com, tip)].append(fila)
    out = []
    for (semana, nivel, reg, com, tip), filas in sorted(grupos.items()):
        if len(filas) < 5:
            continue
        keys = {f[0] for f in filas}
        portales = " ".join(sorted({f[3] for f in filas}))
        p25, med, p75 = _cuartiles([f[1] for f in filas if f[1]])
        m2s = [f[2] for f in filas if f[2]]
        out.append({"vertical": name, "semana": semana, "nivel": nivel, "region": reg, "comuna": com, "tipo": tip,
                    "portales": portales, "avisos": len(filas), "p25_clp": cell(round(p25) if p25 else None),
                    "mediana_clp": cell(round(med) if med else None), "p75_clp": cell(round(p75) if p75 else None),
                    "mediana_m2_clp": cell(round(statistics.median(m2s)) if len(m2s) >= 5 else None),
                    "altas": len(keys & altas[semana]), "bajas": len(bajas[semana]) if nivel == "total" else ""})
    return out


def escribir_series() -> Path:
    rows = []
    for name in DATASETS:
        if (HIST / name).exists():
            rows += series_semanales(name)
    out = HIST / "series" / "semanal.csv"
    write_csv(out, SERIE_FIELDS, rows)
    return out


# Esquema de la base de análisis. Los CSV.gz son la fuente; esta base se rehace desde
# ellos cuando quieras (no se sube a GitHub). Tipos reales, claves primarias e índices.
ESQUEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE vertical (
  vertical      TEXT PRIMARY KEY,           -- arriendos, autos, venta, terrenos, arriendos_v, vacaciones, bicicletas
  nombre        TEXT NOT NULL
);
CREATE TABLE fecha (
  fecha         TEXT PRIMARY KEY,           -- AAAA-MM-DD
  semana        TEXT NOT NULL,              -- lunes de la semana
  mes           TEXT NOT NULL,              -- AAAA-MM
  anio          INTEGER NOT NULL
);
CREATE TABLE corrida (
  fecha         TEXT NOT NULL REFERENCES fecha(fecha),
  vertical      TEXT NOT NULL REFERENCES vertical(vertical),
  portal        TEXT NOT NULL,
  ok            INTEGER NOT NULL,           -- 1 = el portal se leyó bien
  completa      INTEGER NOT NULL,           -- 1 = trajo ≥ 70 % de sus avisos habituales (cuenta para las bajas)
  avisos        INTEGER, con_ficha INTEGER, pedidos INTEGER, errores INTEGER, bloqueos INTEGER,
  uf            REAL,
  PRIMARY KEY (fecha, vertical, portal)
);
CREATE TABLE aviso (
  vertical      TEXT NOT NULL REFERENCES vertical(vertical),
  key           TEXT NOT NULL,              -- portal:id
  portal        TEXT NOT NULL,
  url           TEXT,
  titulo        TEXT,
  region        TEXT, comuna TEXT,
  tipo          TEXT,                       -- dormitorios (2D), carrocería, tipo de propiedad…
  segmento      TEXT,                       -- agrupación fina: dormitorios, marca + modelo…
  superficie_m2 REAL,
  lat REAL, lon REAL,
  alta          TEXT,                       -- primera observación
  ultima        TEXT,                       -- última observación
  baja          TEXT,                       -- primera corrida exitosa del portal sin el aviso (vacío = sigue)
  dias_publicado INTEGER,
  atributos     TEXT NOT NULL,              -- JSON con todas las columnas de avisos.csv.gz de la sección
  PRIMARY KEY (vertical, key)
);
CREATE TABLE observacion (
  fecha         TEXT NOT NULL REFERENCES fecha(fecha),
  vertical      TEXT NOT NULL,
  key           TEXT NOT NULL,
  precio        REAL,                       -- tal como lo publica (CLP o UF)
  moneda        TEXT,
  precio_clp    INTEGER,                    -- en pesos, con la UF de ese día
  extra         TEXT,                       -- JSON con las demás columnas (km, gastos comunes…)
  PRIMARY KEY (fecha, vertical, key),
  FOREIGN KEY (vertical, key) REFERENCES aviso(vertical, key)
);
CREATE TABLE version (                      -- cambios de características (antes → después)
  fecha TEXT NOT NULL, vertical TEXT NOT NULL, key TEXT NOT NULL,
  campo TEXT NOT NULL, antes TEXT, despues TEXT,
  PRIMARY KEY (fecha, vertical, key, campo)
);
CREATE TABLE serie_semanal (
  vertical TEXT, semana TEXT, nivel TEXT, region TEXT, comuna TEXT, tipo TEXT,
  portales TEXT,                            -- portales con avisos esa semana: compara semanas con los mismos
  avisos INTEGER, p25_clp INTEGER, mediana_clp INTEGER, p75_clp INTEGER, mediana_m2_clp INTEGER,
  altas INTEGER, bajas INTEGER,
  PRIMARY KEY (vertical, semana, nivel, region, comuna, tipo)
);
CREATE INDEX ix_obs_key ON observacion (vertical, key, fecha);
CREATE INDEX ix_aviso_lugar ON aviso (vertical, region, comuna, tipo);

-- Precio de cada observación con las características del aviso (punto de partida de casi todo)
CREATE VIEW v_observacion AS
SELECT o.fecha, f.semana, f.mes, o.vertical, o.key, a.portal, a.region, a.comuna, a.tipo, a.segmento,
       a.superficie_m2, o.precio, o.moneda, o.precio_clp,
       o.precio_clp / NULLIF(a.superficie_m2, 0) AS precio_m2_clp
FROM observacion o JOIN aviso a USING (vertical, key) JOIN fecha f USING (fecha);

-- Cambios de precio: cada vez que un aviso cambió de precio respecto de su observación anterior
CREATE VIEW v_cambio_precio AS
SELECT * FROM (
  SELECT vertical, key, fecha, precio_clp,
         LAG(precio_clp) OVER (PARTITION BY vertical, key ORDER BY fecha) AS precio_anterior
  FROM observacion WHERE precio_clp IS NOT NULL)
WHERE precio_anterior IS NOT NULL AND precio_clp <> precio_anterior;

-- Altas y bajas por semana
CREATE VIEW v_movimiento_semanal AS
SELECT vertical, semana, SUM(es_alta) AS altas, SUM(es_baja) AS bajas FROM (
  SELECT a.vertical, f.semana, 1 AS es_alta, 0 AS es_baja FROM aviso a JOIN fecha f ON f.fecha = a.alta
  UNION ALL
  SELECT a.vertical, f.semana, 0, 1 FROM aviso a JOIN fecha f ON f.fecha = a.baja)
GROUP BY vertical, semana;

-- Tiempo publicado de los avisos ya dados de baja (días entre alta y baja)
CREATE VIEW v_tiempo_publicado AS
SELECT vertical, region, comuna, tipo, COUNT(*) AS avisos, AVG(dias_publicado) AS dias_promedio
FROM aviso WHERE baja <> '' GROUP BY vertical, region, comuna, tipo;

-- Compatibilidad con las vistas anteriores
CREATE VIEW arriendos_cambios_precio AS
SELECT key, MIN(fecha) AS desde, MAX(fecha) AS hasta, MIN(precio_clp) AS precio_min, MAX(precio_clp) AS precio_max,
       COUNT(DISTINCT precio_clp) AS precios_distintos
FROM observacion WHERE vertical = 'arriendos' AND precio_clp IS NOT NULL
GROUP BY key HAVING precios_distintos > 1;
CREATE VIEW arriendos_semana AS
SELECT o.fecha, a.comuna, CAST(json_extract(o.extra, '$.bedrooms') AS INTEGER) AS dormitorios, a.portal,
       COUNT(*) AS avisos, AVG(o.precio_clp) AS precio_promedio,
       AVG(o.precio_clp / NULLIF(a.superficie_m2, 0)) AS precio_m2_promedio
FROM observacion o JOIN aviso a USING (vertical, key)
WHERE o.vertical = 'arriendos' AND o.precio_clp IS NOT NULL GROUP BY 1, 2, 3, 4;
CREATE VIEW autos_semana AS
SELECT o.fecha, json_extract(a.atributos, '$.brand') AS marca, json_extract(a.atributos, '$.model') AS modelo,
       json_extract(a.atributos, '$.year') AS anio, json_extract(a.atributos, '$.condition') AS estado,
       COUNT(*) AS avisos, AVG(o.precio_clp) AS precio_promedio, AVG(CAST(json_extract(o.extra, '$.km') AS REAL)) AS km_promedio
FROM observacion o JOIN aviso a USING (vertical, key)
WHERE o.vertical = 'autos' AND o.precio_clp IS NOT NULL GROUP BY 1, 2, 3, 4, 5;
"""

NOMBRES = {"arriendos": "Arriendos Santiago", "autos": "Autos", "venta": "Venta de viviendas",
           "terrenos": "Terrenos", "arriendos_v": "Arriendos V Región", "vacaciones": "Vacaciones",
           "bicicletas": "Bicicletas"}


def _int(v):
    n = _num(v)
    return int(round(n)) if n is not None else None


def _fechas(con, fechas) -> None:
    con.executemany("INSERT OR IGNORE INTO fecha VALUES (?,?,?,?)",
                    [(f, _lunes(f), f[:7], int(f[:4])) for f in sorted(fechas) if f])


def build_sqlite(out: Path = HIST / "historico.sqlite") -> Path:
    """Arma la base de análisis (tipada, con claves e índices) desde los CSV del histórico."""
    if out.exists():
        out.unlink()
    con = sqlite3.connect(out)
    con.executescript(ESQUEMA)
    for name, cfg in DATASETS.items():
        if not (HIST / name).exists():
            continue
        data = cargar(name)
        core = NUCLEO.get(name, {})
        con.execute("INSERT INTO vertical VALUES (?, ?)", (name, NOMBRES.get(name, name)))
        filas = []
        for key, a in data["avisos"].items():
            alta, ultima, baja = data["vida"].get(key, (a.get("first_seen", ""), a.get("last_seen", ""), ""))
            dias = (date.fromisoformat(baja) - date.fromisoformat(alta)).days if baja and alta else None
            filas.append((name, key, a.get("source") or key.split(":")[0], a.get("url"), a.get("title"),
                          _get(a, core.get("region")), _get(a, core.get("comuna")), _get(a, core.get("tipo")),
                          _get(a, core.get("segmento")), _num(_get(a, core.get("superficie_m2"))),
                          _num(a.get("lat")), _num(a.get("lon")), alta, ultima, baja, dias,
                          json.dumps(a, ensure_ascii=False)))
        con.executemany(f"INSERT INTO aviso VALUES ({','.join('?' * 17)})", filas)
        conocidos = set(data["avisos"])
        obs = []
        for o in data["obs"]:
            if o["key"] not in conocidos:
                continue
            extra = {k: v for k, v in o.items() if k not in ("fecha", "key", "price", "currency", "price_clp") and v != ""}
            obs.append((o["fecha"], name, o["key"], _num(o.get("price")), o.get("currency") or None,
                        _int(o.get("price_clp")), json.dumps(extra, ensure_ascii=False)))
        _fechas(con, {o[0] for o in obs} | {r["fecha"] for r in data["runs"]})
        con.executemany("INSERT OR REPLACE INTO observacion VALUES (?,?,?,?,?,?,?)", obs)
        runs = []
        for r in data["runs"]:
            runs.append((r["fecha"], name, r["portal"], 1 if r.get("ok") == "1" else 0, int(r["completa"]), _int(r.get("avisos")),
                         _int(r.get("con_ficha")), _int(r.get("pedidos")), _int(r.get("errores")),
                         _int(r.get("bloqueos")), _num(r.get("uf"))))
        con.executemany("INSERT OR REPLACE INTO corrida VALUES (?,?,?,?,?,?,?,?,?,?,?)", runs)
        con.executemany("INSERT OR IGNORE INTO version VALUES (?,?,?,?,?,?)",
                        [(v["fecha"], name, v["key"], v["campo"], v["antes"], v["despues"]) for v in data["versiones"]])
        con.executemany(f"INSERT OR REPLACE INTO serie_semanal VALUES ({','.join('?' * 14)})",
                        [(r["vertical"], r["semana"], r["nivel"], r["region"], r["comuna"], r["tipo"], r["portales"], r["avisos"],
                          _int(r["p25_clp"]), _int(r["mediana_clp"]), _int(r["p75_clp"]), _int(r["mediana_m2_clp"]),
                          r["altas"], _int(r["bajas"])) for r in series_semanales(name, data)])
    con.commit()
    con.close()
    return out


def resumen() -> dict:
    out = {}
    for name in DATASETS:
        base = HIST / name
        files = sorted((base / "observaciones").glob("*/*.csv.gz"))
        if not base.exists():
            continue
        out[name] = {"avisos": len(read_csv(base / "avisos.csv.gz")),
                     "fechas": {p.name[:10]: len(read_csv(p)) for p in files}}
    return out


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["registrar", "sqlite", "series", "esquema", "resumen"])
    ap.add_argument("--dataset", choices=list(DATASETS), nargs="*", default=list(DATASETS))
    a = ap.parse_args(argv)
    if a.cmd == "registrar":
        for name in a.dataset:
            print(registrar(name))
        print("Serie:", escribir_series())
    elif a.cmd == "sqlite":
        print("Listo:", build_sqlite())
    elif a.cmd == "series":
        print("Listo:", escribir_series())
    elif a.cmd == "esquema":
        (HIST / "esquema.sql").write_text(ESQUEMA.lstrip(), encoding="utf-8")
        print("Listo:", HIST / "esquema.sql")
    else:
        print(json.dumps(resumen(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
