"""Región de Chile a partir del texto que trae cada aviso ("Providencia - RM", "Viña del Mar, V Región"...)."""
from __future__ import annotations

import re
from typing import Optional

from ..extract import norm
from ..normalize import comuna_from_text

REGIONS = [
    ("Arica y Parinacota", r"arica|parinacota|\bxv\b"),
    ("Tarapacá", r"tarapaca|iquique|alto hospicio|\bi region"),
    ("Antofagasta", r"antofagasta|calama|tocopilla|\bii region"),
    ("Atacama", r"atacama|copiapo|vallenar|\biii region"),
    ("Coquimbo", r"coquimbo|la serena|ovalle|illapel|\biv region"),
    ("Valparaíso", r"valparaiso|vina del mar|quilpue|villa alemana|san antonio|los andes|quillota|concon|\bv region"),
    ("Metropolitana", r"metropolitana|\brm\b|santiago|region de santiago|\bxiii\b"),
    ("O'Higgins", r"o.?higgins|rancagua|libertador|san fernando|machali|\bvi region"),
    ("Maule", r"maule|talca|curico|linares|\bvii region"),
    ("Ñuble", r"nuble|chillan|\bxvi\b"),
    ("Biobío", r"bio.?bio|concepcion|talcahuano|los angeles|coronel|san pedro de la paz|chiguayante|\bviii region"),
    ("Araucanía", r"araucania|temuco|padre las casas|villarrica|angol|\bix region"),
    ("Los Ríos", r"los rios|valdivia|\bxiv\b"),
    ("Los Lagos", r"los lagos|puerto montt|osorno|castro|puerto varas|\bx region"),
    ("Aysén", r"aysen|aisen|coyhaique|\bxi region"),
    ("Magallanes", r"magallanes|punta arenas|\bxii region"),
]


def region_of(*texts: Optional[str]) -> Optional[str]:
    t = norm(" ".join(x for x in texts if x))
    if not t:
        return None
    for name, pat in REGIONS:
        if re.search(pat, t):
            return name
    if comuna_from_text(" ".join(x for x in texts if x)):
        return "Metropolitana"
    return None
