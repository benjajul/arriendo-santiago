"""Clasificación de carrocería trazable y basada en evidencia.

Problema que corrige: la carrocería se deducía buscando palabras en toda la
descripción ("familiar" -> station wagon, "4 puertas" -> sedán, "doble cabina" en el
texto de la automotora -> pickup...). Así aparecían Corolla y Swift como pickup.

Ahora se separan tres cosas:
  1. body_original: lo que trae un CAMPO del portal (JSON-LD bodyType, ficha técnica).
  2. el catálogo del modelo: catalogo_modelos.csv (curado) o, si el modelo no está,
     el consenso de los campos de otros avisos del mismo modelo.
  3. el texto del vendedor: solo el TÍTULO y solo palabras inequívocas ("sedán",
     "hatchback", "doble cabina"...). "Camioneta" NUNCA se convierte en pickup:
     en Chile también se les dice así a los SUV.

body_source (de dónde sale lo publicado): portal, catalogo (catálogo curado),
consenso (campos de otros avisos del mismo modelo), titulo, combinados con "+".

Estados (se publican solo "verificado" y "probable"):
  verificado  el campo del portal coincide con el catálogo curado
  probable    una fuente confiable sin contradicción (catálogo de una sola carrocería,
              campo del portal sin catálogo, o catálogo con varias + título que elige una)
  pendiente   solo hay texto, o el catálogo admite varias y nada decide
  conflicto   el campo del portal contradice el catálogo: no se publica
  sin_datos   nada utilizable
La confianza es cualitativa a propósito: no se inventan porcentajes sin calibrar.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Iterable, Optional

from ..extract import norm
from . import normalizer as nz

CLASSIFIER_VERSION = "1.0"

# código interno -> valor publicado (el mismo que ya usaban la página y el histórico)
LABEL = {
    "sedan": "sedán", "hatchback": "hatchback", "suv": "suv", "pickup": "pick-up",
    "station_wagon": "station wagon", "coupe": "coupé", "convertible": "convertible",
    "furgon": "furgón", "minivan": "minivan", "minibus": "minibús", "chasis": "chasis",
}
CODE = {v: k for k, v in LABEL.items()}

# Lo que escriben los portales en su campo de carrocería -> código. Lo ambiguo no se mapea.
ORIGINAL_MAP = [
    (r"^(sedan|sedán|berlina|4 ?p(uertas)?\.? sedan)$", "sedan"),
    (r"^(hatch ?back|hatch|liftback|5 ?p(uertas)?\.? hatch.*)$", "hatchback"),
    (r"^(suv|sport utility.*|todo ?terreno|crossover|cuv|jeep)$", "suv"),
    (r"^(pick ?-?up|pickup|camioneta pick ?-?up|doble cabina|cabina simple|cabina doble|cabina extendida|cabina y media)$", "pickup"),
    (r"^(station ?wagon|wagon|sw|familiar)$", "station_wagon"),
    (r"^(coupe|coupé|cupe)$", "coupe"),
    (r"^(convertible|cabriolet|descapotable|roadster)$", "convertible"),
    (r"^(furgon|furgón|van|van de carga|furgon de carga|cargo)$", "furgon"),
    (r"^(minivan|monovolumen|mpv)$", "minivan"),
    (r"^(minibus|minibús|bus)$", "minibus"),
    (r"^(chasis|chasis cabina|cabina chasis)$", "chasis"),
    # "camioneta", "rural", "4x4 comercial", "comercial", "otro": ambiguos -> sin mapear
]

# Señales del TÍTULO, solo términos inequívocos
TITLE_SIGNALS = [
    (r"\bsedan\b", "sedan"),
    (r"\bhatch ?back\b|\bhatch\b", "hatchback"),
    (r"\bstation ?wagon\b|\bwagon\b|\bsw\b", "station_wagon"),
    (r"\bdoble cabina\b|\bcabina simple\b|\bcabina doble\b|\bpick ?-?up\b", "pickup"),
    (r"\bcoupe\b|\bcupe\b", "coupe"),
    (r"\bconvertible\b|\bcabriolet\b", "convertible"),
    (r"\bfurgon\b", "furgon"),
    (r"\bminibus\b", "minibus"),
    (r"\bsuv\b", "suv"),
]

CONSENSUS_MIN, CONSENSUS_SHARE = 5, 0.8   # avisos con campo del portal y % que coincide


def map_original(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    v = norm(str(value)).strip(" .")
    if v in CODE:                      # ya viene en nuestro formato publicado
        return CODE[v]
    for pat, code in ORIGINAL_MAP:
        if re.search(pat, v):
            return code
    return None


def title_signal(title: Optional[str]) -> Optional[str]:
    t = norm(title or "")
    hits = {code for pat, code in TITLE_SIGNALS if re.search(pat, t)}
    return hits.pop() if len(hits) == 1 else None   # dos señales distintas = no decide


def consensus(rows: Iterable[dict]) -> dict[str, str]:
    """Catálogo de respaldo: carrocería que los campos de los portales le dan a cada modelo."""
    votes: dict[str, Counter] = defaultdict(Counter)
    for d in rows:
        code = map_original(d.get("body_original"))
        mk = nz.model_key(d.get("brand"), d.get("model"))
        if code and mk:
            votes[mk][code] += 1
    out = {}
    for mk, c in votes.items():
        code, n = c.most_common(1)[0]
        total = sum(c.values())
        if total >= CONSENSUS_MIN and n / total >= CONSENSUS_SHARE:
            out[mk] = code
    return out


def classify(d: dict, consensus_map: Optional[dict] = None, today: str = "") -> dict:
    """Clasifica un aviso (dict ya normalizado). Devuelve los campos body_* a guardar."""
    model, cat_bodies, _ = nz.identify(d.get("brand"), d.get("model"), d.get("version"), d.get("title"))
    original = d.get("body_original")
    s = map_original(original)                        # campo del portal
    t = title_signal(d.get("title"))                  # título
    cat = set(cat_bodies)
    cat_source = "catalogo" if cat else None
    if not cat and consensus_map:
        c = consensus_map.get(nz.model_key(d.get("brand"), model or d.get("model")))
        if c:
            cat, cat_source = {c}, "consenso"
    evidence = []
    if cat:
        evidence.append(f"catalogo: {'|'.join(sorted(cat))} ({cat_source}{', ' + model if model else ''})")
    if original:
        evidence.append(f"portal: {original}" + ("" if s else " (ambiguo, sin mapear)"))
    if t:
        evidence.append(f"titulo: {t}")

    status, code, source = "sin_datos", None, None
    if s and cat:
        if s in cat:
            code = s
            status = "verificado" if cat_source == "catalogo" else "probable"
            source = f"portal+{cat_source}"
        elif len(cat) == 1 and cat_source == "catalogo" and _compatible(s, next(iter(cat))):
            code, status, source = next(iter(cat)), "probable", "catalogo"
        else:
            status = "conflicto"
    elif s:
        code, status, source = s, "probable", "portal"
    elif cat:
        if len(cat) == 1:
            code, status, source = next(iter(cat)), "probable", cat_source
        elif t and t in cat:
            code, status, source = t, "probable", f"{cat_source}+titulo"
        else:
            status = "pendiente"
    elif t:
        status = "pendiente"
    if t and code and t != code and status != "conflicto":
        evidence.append(f"contradiccion_titulo: {t}")

    return {
        "body": LABEL[code] if code and status in ("verificado", "probable") else None,
        "body_status": status,
        "body_source": source,
        "body_evidence": evidence,
        "body_checked_at": today or None,
        "body_classifier": CLASSIFIER_VERSION,
        "model": model or d.get("model"),
    }


def _compatible(portal: str, catalog: str) -> bool:
    """Diferencias que no son contradicción real: hay portales que llaman 'station wagon' a un SUV."""
    return {portal, catalog} in ({"station_wagon", "suv"}, {"minivan", "suv"})


def classify_all(rows: list[dict], today: str = "") -> Counter:
    """Clasifica todos los avisos (in situ). Devuelve el conteo por estado."""
    for d in rows:                      # primero la identidad del modelo (el consenso agrupa por ella)
        m, _, _ = nz.identify(d.get("brand"), d.get("model"), d.get("version"), d.get("title"))
        if m:
            d["model"] = m
    cons = consensus(rows)
    stats = Counter()
    for d in rows:
        r = classify(d, cons, today)
        d.update(r)
        stats[r["body_status"]] += 1
    return stats
