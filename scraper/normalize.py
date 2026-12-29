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
# Región de Valparaíso (38). Solo se reconocen cuando la sección lo pide (venta, arriendos V Región):
# en los arriendos de Santiago, "Av. Viña del Mar, Las Condes" debe seguir siendo Las Condes.
COMUNAS_V = [
    "Valparaíso", "Viña del Mar", "Concón", "Quintero", "Puchuncaví", "Casablanca", "Juan Fernández",
    "Quilpué", "Villa Alemana", "Limache", "Olmué", "Quillota", "La Calera", "Hijuelas", "La Cruz",
    "Nogales", "San Antonio", "Cartagena", "El Tabo", "El Quisco", "Algarrobo", "Santo Domingo",
    "Los Andes", "Calle Larga", "Rinconada", "San Esteban", "San Felipe", "Llay-Llay", "Catemu",
    "Panquehue", "Putaendo", "Santa María", "La Ligua", "Cabildo", "Papudo", "Zapallar", "Petorca",
    "Isla de Pascua",
]
# VI Región: solo la costa (vacaciones en el litoral central llega hasta Pichilemu y Bucalemu)
COMUNAS_VI = ["Navidad", "Litueche", "La Estrella", "Pichilemu", "Paredones"]
REGION_DE_COMUNA = {**{c: "RM" for c in COMUNAS_RM}, **{c: "V" for c in COMUNAS_V}, **{c: "VI" for c in COMUNAS_VI}}
REGIONES = {"RM"}   # regiones que reconoce comuna_from_text (run.py la amplía según la sección)
_COMUNA_NORM = {norm(c): c for c in COMUNAS_RM}
_COMUNA_NORM_V = {norm(c): c for c in COMUNAS_V}
_COMUNA_NORM_VI = {norm(c): c for c in COMUNAS_VI}
_ALIAS = {
    "stgo": "Santiago", "santiago centro": "Santiago", "stgo centro": "Santiago",
    "nunoa": "Ñuñoa", "penalolen": "Peñalolén", "pac": "Pedro Aguirre Cerda",
    "estacion central": "Estación Central", "til til": "Tiltil", "chicureo": "Colina",
    "la dehesa": "Lo Barnechea",
}
_ALIAS_V = {
    "vina": "Viña del Mar", "renaca": "Viña del Mar", "con con": "Concón", "calera": "La Calera",
    "llayllay": "Llay-Llay", "llay llay": "Llay-Llay", "pascua": "Isla de Pascua", "rapa nui": "Isla de Pascua",
    "maitencillo": "Puchuncaví", "las cruces": "El Tabo", "isla negra": "El Quisco", "rocas de santo domingo": "Santo Domingo",
    "quintay": "Casablanca", "tunquen": "Casablanca", "cachagua": "Zapallar", "horcon": "Puchuncaví",
    "ritoque": "Quintero", "mirasol": "Algarrobo", "punta de tralca": "El Quisco", "llolleo": "San Antonio",
}
_ALIAS_VI = {
    "matanzas": "Navidad", "pupuya": "Navidad", "la boca": "Navidad", "puertecillo": "Litueche",
    "topocalma": "Litueche", "punta de lobos": "Pichilemu", "cahuil": "Pichilemu", "bucalemu": "Paredones",
}


def comuna_from_text(text: str) -> Optional[str]:
    """Busca una comuna de la RM dentro de un texto (la más larga primero)."""
    t = norm(text).replace("-", " ")
    names, alias = dict(_COMUNA_NORM), dict(_ALIAS)
    if "V" in REGIONES:
        names.update({k.replace("-", " "): v for k, v in _COMUNA_NORM_V.items()})
        alias.update(_ALIAS_V)
    if "VI" in REGIONES:
        names.update(_COMUNA_NORM_VI)
        alias.update(_ALIAS_VI)
    if "RM" not in REGIONES:
        names = {k: v for k, v in names.items() if REGION_DE_COMUNA[v] != "RM"}
    for a, c in alias.items():
        if REGION_DE_COMUNA[c] in REGIONES and re.search(rf"\b{re.escape(a)}\b", t):
            return c
    for key in sorted(names, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", t):
            return names[key]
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
