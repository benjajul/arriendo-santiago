"""Estaciones del Metro de Santiago y distancia de cada aviso a la más cercana.

Las estaciones salen de OpenStreetMap (Overpass API): las rutas `route=subway`
de la red "Metro de Santiago" y sus paradas, más los nodos `station=subway`.
Se guardan en docs/data/metro.json y se refrescan cada 30 días (las líneas
nuevas, como la L7, aparecen solas cuando OSM las registre).

Datos © colaboradores de OpenStreetMap (ODbL).

Uso manual:  python -m scraper.metro          # refresca metro.json
"""
from __future__ import annotations

import json
import logging
import math
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx

log = logging.getLogger(__name__)

METRO_JSON = Path(__file__).resolve().parent.parent / "docs" / "data" / "metro.json"
MAX_AGE_DAYS = 30
BBOX = "-33.75,-70.95,-33.25,-70.40"
OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
]
QUERY = f"""[out:json][timeout:90];
rel["route"="subway"]["network"="Metro de Santiago"]({BBOX})->.r;
.r out body;
node(r.r)[name];
out body;
node["railway"="station"]["station"="subway"]({BBOX});
out body;"""


def _key(name: str) -> str:
    t = unicodedata.normalize("NFKD", name)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().strip()
    for prefix in ("estacion ", "metro "):
        if t.startswith(prefix):
            t = t[len(prefix):]
    return " ".join(t.split())


def parse_overpass(data: dict) -> dict:
    """Convierte la respuesta de Overpass en {lines: {ref: color}, stations: [...]}."""
    nodes = {e["id"]: e for e in data["elements"] if e["type"] == "node"}
    stations: dict[str, dict] = {}
    for e in nodes.values():
        tags = e.get("tags", {})
        if tags.get("station") == "subway" and tags.get("name"):
            stations.setdefault(_key(tags["name"]), {
                "name": tags["name"], "lat": e["lat"], "lon": e["lon"], "lines": set()})
    lines: dict[str, str] = {}
    future: dict[str, str] = {}
    for rel in (e for e in data["elements"] if e["type"] == "relation"):
        ref = rel.get("tags", {}).get("ref") or ""
        if not ref:
            continue
        lines.setdefault(ref, rel["tags"].get("colour", "#666666"))
        if _is_future(rel["tags"]):
            future[ref] = rel["tags"].get("start_date", "en construcción")
        for m in rel.get("members", []):
            n = nodes.get(m["ref"]) if m["type"] == "node" else None
            if not n or not n.get("tags", {}).get("name") or not any(r in m.get("role", "") for r in ("stop", "platform")):
                continue
            st = stations.setdefault(_key(n["tags"]["name"]), {
                "name": n["tags"]["name"], "lat": n["lat"], "lon": n["lon"], "lines": set()})
            st["lines"].add(ref)
    out = [
        {"name": s["name"], "lat": round(s["lat"], 5), "lon": round(s["lon"], 5),
         "lines": sorted(s["lines"], key=_line_order)}
        for s in stations.values() if s["lines"]  # sin línea = estación en construcción/fuera de la red
    ]
    out.sort(key=lambda s: s["name"])
    return {"lines": dict(sorted(lines.items(), key=lambda kv: _line_order(kv[0]))),
            "future_lines": future, "stations": out}


def _is_future(tags: dict) -> bool:
    """Línea en construcción (ej. L7, apertura 2028): no cuenta para 'metro más cercano'."""
    if any(k.startswith("construction") for k in tags) or tags.get("state") in {"construction", "proposed"}:
        return True
    year = "".join(c for c in tags.get("start_date", "")[:4] if c.isdigit())
    return len(year) == 4 and int(year) > datetime.now().year


def operational(metro: dict) -> list[dict]:
    """Estaciones con al menos una línea en servicio, con solo sus líneas en servicio."""
    fut = set(metro.get("future_lines") or {})
    out = []
    for s in metro.get("stations") or []:
        live = [l for l in s["lines"] if l not in fut]
        if live:
            out.append({**s, "lines": live})
    return out


def _line_order(ref: str):
    digits = "".join(c for c in ref if c.isdigit())
    return (int(digits) if digits else 99, ref)


def fetch() -> Optional[dict]:
    for attempt, url in enumerate(OVERPASS * 2):
        try:
            r = httpx.post(url, data={"data": QUERY}, timeout=120,
                           headers={"User-Agent": "arriendos-santiago (github)"})
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                parsed = parse_overpass(r.json())
                if len(parsed["stations"]) > 50:
                    return parsed
            log.warning("Overpass %s respondió %s", url, r.status_code)
        except (httpx.HTTPError, ValueError) as e:
            log.warning("Overpass %s falló: %s", url, e)
        time.sleep(15 * (attempt + 1))
    return None


def load(refresh: bool = True) -> dict:
    """Lee metro.json; lo refresca desde OSM si tiene más de 30 días."""
    current = None
    if METRO_JSON.exists():
        current = json.loads(METRO_JSON.read_text(encoding="utf-8"))
        age = datetime.now(timezone.utc) - datetime.fromisoformat(current["updated_at"])
        if age < timedelta(days=MAX_AGE_DAYS) or not refresh:
            return current
    if refresh:
        fresh = fetch()
        if fresh:
            fresh["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            fresh["attribution"] = "© colaboradores de OpenStreetMap (ODbL)"
            METRO_JSON.parent.mkdir(parents=True, exist_ok=True)
            METRO_JSON.write_text(json.dumps(fresh, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            log.info("metro.json actualizado: %s estaciones", len(fresh["stations"]))
            return fresh
    if current:
        log.warning("No pude refrescar el Metro; uso metro.json existente")
        return current
    return {"lines": {}, "stations": []}


# ------------------------------------------------------------------ distancias

def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest(lat: float, lon: float, stations: list[dict]) -> tuple[Optional[dict], Optional[float]]:
    best, best_d = None, None
    for s in stations:
        d = haversine_m(lat, lon, s["lat"], s["lon"])
        if best_d is None or d < best_d:
            best, best_d = s, d
    return best, best_d


def match_name(text: Optional[str], stations: list[dict]) -> Optional[dict]:
    """'Santa Lucia' -> estación Santa Lucía (para avisos sin coordenadas que mencionan el metro)."""
    if not text:
        return None
    k = _key(text)
    by_key = {_key(s["name"]): s for s in stations}
    if k in by_key:
        return by_key[k]
    # la mención puede traer palabras de más: "los leones y providencia"
    for sk in sorted(by_key, key=len, reverse=True):
        if k.startswith(sk + " ") or k == sk:
            return by_key[sk]
    return None


def annotate(items: list[dict], metro: dict) -> None:
    """Agrega metro_station / metro_lines / metro_dist_m / metro_source a cada aviso."""
    stations = operational(metro)
    if not stations:
        return
    for d in items:
        if d.get("lat") is not None and d.get("lon") is not None:
            s, dist = nearest(d["lat"], d["lon"], stations)
            d.update(metro_station=s["name"], metro_lines=s["lines"],
                     metro_dist_m=int(round(dist)), metro_source="coordenadas")
        else:
            s = match_name(d.get("near_metro"), stations)
            if s:  # distancia desconocida: solo sabemos que el aviso dice estar cerca
                d.update(metro_station=s["name"], metro_lines=s["lines"], metro_dist_m=None, metro_source="texto")
            # si no hay mención nueva, se conserva la estación detectada en una corrida anterior


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    data = load(refresh=True)
    print(len(data["stations"]), "estaciones;", ", ".join(data["lines"]))
