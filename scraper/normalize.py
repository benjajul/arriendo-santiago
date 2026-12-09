"""Normalización: precios (CLP/UF), comunas del Gran Santiago, números."""
from __future__ import annotations

import logging
import re
from typing import Optional

import httpx

from .extract import norm

log = logging.getLogger(__name__)

# Comunas de la Región Metropolitana (52). Se usa para reconocer la comuna dentro
# de una dirección libre y para filtrar avisos fuera de la RM.
COMUNAS_RM = [
    "Santiago", "Cerrillos", "Cerro Navia", "Conchalí", "El Bosque", "Estación Central",
    "Huechuraba", "Independencia", "La Cisterna", "La Florida", "La Granja", "La Pintana",
    "La Reina", "Las Condes", "Lo Barnechea", "Lo Espejo", "Lo Prado", "Macul", "Maipú",
    "Ñuñoa", "Pedro Aguirre Cerda", "Peñalolén", "Providencia", "Pudahuel", "Quilicura",
    "Quinta Normal", "Recoleta", "Renca", "San Joaquín", "San Miguel", "San Ramón",
    "Vitacura", "Puente Alto", "Pirque", "San José de Maipo", "Colina", "Lampa", "Tiltil",
    "San Bernardo", "Buin", "Calera de Tango", "Paine", "Melipilla", "Alhué", "Curacaví",
    "María Pinto", "San Pedro", "Talagante", "El Monte", "Isla de Maipo",
    "Padre Hurtado", "Peñaflor",
]
_COMUNA_NORM = {norm(c): c for c in COMUNAS_RM}
_ALIAS = {
    "stgo": "Santiago", "santiago centro": "Santiago", "stgo centro": "Santiago",
    "nunoa": "Ñuñoa", "penalolen": "Peñalolén", "pac": "Pedro Aguirre Cerda",
    "estacion central": "Estación Central", "til til": "Tiltil", "chicureo": "Colina",
    "la dehesa": "Lo Barnechea",
}


def comuna_from_text(text: str) -> Optional[str]:
    """Busca una comuna de la RM dentro de un texto (la más larga primero)."""
    t = norm(text)
    for alias, c in _ALIAS.items():
        if re.search(rf"\b{re.escape(alias)}\b", t):
            return c
    for key in sorted(_COMUNA_NORM, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", t):
            return _COMUNA_NORM[key]
    return None


def parse_number(s) -> Optional[float]:
    """'$ 450.000' -> 450000 ; 'UF 14,56' -> 14.56 ; '1.083.000' -> 1083000."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s)
    m = re.search(r"\d[\d.,]*", s)
    if not m:
        return None
    num = m.group(0).rstrip(".,")
    if "," in num and "." not in num and all(len(p) == 3 for p in num.split(",")[1:]):
        num = num.replace(",", "")  # '450,000' (formato en-US que usa Yapo)
    elif "," in num:  # formato chileno: miles con punto, decimales con coma
        num = num.replace(".", "").replace(",", ".")
    elif num.count(".") >= 1 and len(num.split(".")[-1]) == 3:
        num = num.replace(".", "")
    try:
        return float(num)
    except ValueError:
        return None


def parse_price(text: str) -> tuple[Optional[float], Optional[str]]:
    t = (text or "").upper()
    cur = "UF" if "UF" in t else "CLP"
    return parse_number(text), cur


_UF_CACHE: dict[str, float] = {}


def uf_value() -> float:
    """Valor de la UF del día desde mindicador.cl (API pública del Banco Central)."""
    if "uf" in _UF_CACHE:
        return _UF_CACHE["uf"]
    try:
        r = httpx.get("https://mindicador.cl/api/uf", timeout=20)
        val = float(r.json()["serie"][0]["valor"])
    except Exception as e:  # noqa: BLE001
        log.warning("No pude obtener la UF (%s); uso valor de respaldo", e)
        val = 41_500.0  # respaldo aproximado (dic. 2026); run.py prefiere la última UF guardada
        _UF_CACHE["fallback"] = 1.0
    _UF_CACHE["uf"] = val
    return val


def to_clp(price: Optional[float], currency: Optional[str]) -> Optional[int]:
    if price is None:
        return None
    if currency == "UF":
        return int(round(price * uf_value()))
    return int(round(price))
