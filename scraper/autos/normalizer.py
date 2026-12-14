"""Identidad del vehículo: marca + modelo completo normalizado (+ versión aparte).

Antes el modelo era "la primera palabra después de la marca", y eso partía nombres
("Grand Vitara" -> "Grand", "Santa Fe" -> "Santa") o tomaba basura ("Kia Motors").
Ahora se busca el nombre más largo del catálogo curado (con sus alias) en el campo
modelo del portal, la versión y el título. Si el modelo no está en el catálogo se
conserva el del portal completo, nunca una palabra suelta de relleno.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ..extract import norm

CATALOG = Path(__file__).with_name("catalogo_modelos.csv")
CATALOG_VERSION = "curado-v1-2026-12"

# Palabras que nunca son un modelo por sí solas
STOP = {"motors", "motor", "new", "nuevo", "nueva", "all", "the", "pick", "doble", "truck", "grand", "santa",
        "land", "range", "serie", "series", "clase", "class", "vendo", "se", "venta", "oportunidad", "full",
        "impecable", "unico", "dueno", "automatico", "automatica", "mecanico", "diesel", "bencina", "4x4", "4x2",
        "sport", "cross", "plus", "max"}


def key(text: str) -> str:
    """Forma comparable: sin tildes, minúsculas, solo letras y números separados por un espacio."""
    t = norm(text or "").replace("-", " ").replace("_", " ")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


@lru_cache(maxsize=1)
def catalog() -> dict[str, list[tuple[str, str, tuple[str, ...]]]]:
    """{marca_key: [(alias_key, modelo canónico, carrocerías), ...]} del más largo al más corto."""
    out: dict[str, list] = {}
    with open(CATALOG, encoding="utf-8") as f:
        rows = [r for r in csv.reader(f) if r and not r[0].startswith("#")]
    for marca, modelo, alias, bodies in rows[1:]:
        names = [modelo] + [a for a in alias.split("|") if a]
        for n in names:
            out.setdefault(key(marca), []).append((key(n), modelo, tuple(b for b in bodies.split("|") if b)))
    for k in out:
        out[k].sort(key=lambda x: -len(x[0]))
    return out


def _find(brand: Optional[str], text: str):
    entries = catalog().get(key(brand or ""), [])
    t = f" {key(text)} "
    best = None   # el que aparece primero; si empatan, el nombre más largo ("Spark GT" antes que "Spark")
    for alias, modelo, bodies in entries:
        i = t.find(f" {alias} ") if alias else -1
        if i >= 0 and (best is None or (i, -len(alias)) < best[0]):
            best = ((i, -len(alias)), modelo, bodies)
    return (best[1], best[2]) if best else (None, ())


def identify(brand: Optional[str], model: Optional[str], version: Optional[str], title: Optional[str]):
    """-> (modelo canónico o None, carrocerías del catálogo, origen: 'catalogo' | 'portal' | None)."""
    if not brand:
        return None, (), None
    bk = key(brand)
    # 1) en el modelo + versión del portal; 2) en el título sin la marca
    m1 = _find(brand, f"{model or ''} {version or ''}")
    m2 = _find(brand, re.sub(rf"\b{re.escape(bk)}\b", " ", key(title or "")))
    # el título puede precisar el campo del portal: modelo "Tiggo" + título "Tiggo 7 Pro" -> "Tiggo 7"
    if m1[0] and m2[0] and key(m2[0]).startswith(key(m1[0]) + " "):
        return m2[0], m2[1], "catalogo"
    for m, bodies in (m1, m2):
        if m:
            return m, bodies, "catalogo"
    # 3) fuera del catálogo: el modelo del portal, sin palabras de relleno
    if model:
        words = [w for w in key(model).split() if w not in STOP or w.isdigit()]
        if words:
            return " ".join(words[:2]).title() if not words[0].isdigit() else words[0], (), "portal"
    return None, (), None


def model_key(brand: Optional[str], model: Optional[str]) -> Optional[str]:
    """Clave para agrupar autos comparables (precio de referencia, duplicados): marca|modelo completo."""
    if not brand or not model:
        return None
    return f"{key(brand)}|{key(model)}"
