"""Qué bicicleta es: tipo, aro, talla, marca, material, suspensión y si es eléctrica,
a partir del título y la descripción corta del aviso. Lo que no se puede saber queda en None.

También separa repuestos y accesorios (pedales, cascos, rodillos, marcos sueltos...),
que se publican en la misma categoría pero no son bicicletas.
"""
from __future__ import annotations

import re
from typing import Optional

from ..extract import norm

MARCAS = [
    "Specialized", "Trek", "Giant", "Liv", "Scott", "Cannondale", "Merida", "Cube", "Orbea", "Santa Cruz", "GT",
    "Haro", "Mongoose", "Kona", "Marin", "BH", "Fuji", "Raleigh", "Bianchi", "Pinarello", "Cervélo", "Canyon",
    "Felt", "Polygon", "Lapierre", "Focus", "Ghost", "Rocky Mountain", "Yeti", "Pivot", "Ibis", "Norco",
    "Commencal", "YT", "Transition", "Devinci", "Ridley", "Colnago", "Look", "Wilier", "De Rosa", "Argon 18",
    "Factor", "Brompton", "Dahon", "Tern", "Oxford", "Lahsen", "Bianchi", "Jafi", "Bauker", "Benotto", "Mobil",
    "Magz", "Trinx", "Twitter", "Sunpeed", "Venzo", "Gw", "Groove", "Volta", "Xiaomi", "Segway", "Nakamura",
    "Zenith", "Shimano", "Kross", "Vairo", "Olmo", "Polygon", "Rali", "Schwinn", "Huffy", "Lankeleisi",
    "Fat Bike", "Monark", "Caloi", "Aro", "Vortex", "Pacific", "Rockrider", "Btwin", "Decathlon", "Tribe",
]
_MARCAS = sorted({(norm(m), m) for m in MARCAS if m not in ("Fat Bike", "Aro", "Shimano", "Decathlon")}, key=lambda x: -len(x[0]))

# primera palabra de un aviso de repuesto o accesorio (aunque después diga "para bicicleta")
_PARTES = re.compile(
    r"^(set |kit |par de |juego de |venta de |vendo |se vende |nuevo |nueva |oferta )?"
    r"(pedal(es)?|casco|cascos|neumatic|cubierta|camara|tubular|llanta|aro de|rueda|ruedas|cadena|manubrio|manillar|"
    r"sillin|asiento|silla|portabebe|horquilla|marco|cuadro|freno|frenos|disco|discos|pastillas|cambio|cambios|"
    r"desviador|shifter|mando|pinon|pinones|cassette|plato|platos|biela|bielas|rodillo|portabicicleta|porta |parrilla|"
    r"luz|luces|foco|candado|bomba|inflador|guante|guantes|zapatilla|zapatillas|calas|jersey|calza|calzas|tricota|"
    r"repuesto|repuestos|grupo|transmision|shock|amortiguador|maza|mazas|rayos|cable|mochila|soporte|base|bolso|"
    r"alforja|timbre|espejo|ciclocomputador|computador|gps|garmin|botella|caramagiola|potencia|tija|eje|rodamiento|"
    r"pata|parador|lubricante|herramienta|cinta|grip|grips|punos|lentes|bateria|cargador|motor|kit electrico|"
    r"conversion|trainer|bicicleta estatica|estatica|spinning|elastica|electrica de spinning)\b")
_ES_BICI = re.compile(r"\b(bicicleta|bici|bike|mtb|bmx|e-?bike|ebike|scooter)\b")

TIPOS = {
    "eléctrica": r"\b(electrica|e-?bike|ebike|e-?mtb|asistida|pedaleo asistido|motor central)\b",
    "infantil": r"\b(nino|nina|ninos|ninas|infantil|kids|aro (12|14|16)|aprendizaje|equilibrio|balance)\b",
    "bmx": r"\bbmx\b",
    "plegable": r"\b(plegable|brompton|dahon|tern)\b",
    "gravel": r"\b(gravel|cyclocross|ciclocross)\b",
    "ruta": r"\b(ruta|rutera|road|carretera|triatlon|contrarreloj|aero|700\s?c|700x\d\d)\b",
    "montaña": r"\b(mtb|montana|mountain|enduro|downhill|dh|trail|xc|cross country|doble suspension|aro (26|27[,.]5|29))\b",
    "urbana": r"\b(urbana|paseo|city|fixie|fixed|single speed|playera|cruiser|vintage|clasica|turismo|hibrida)\b",
}
TALLAS = {"xxs": "XXS", "xs": "XS", "s": "S", "m": "M", "l": "L", "xl": "XL", "xxl": "XXL"}


def es_parte(titulo: str) -> bool:
    t = norm(titulo).strip()
    return bool(_PARTES.search(t)) and not re.match(r"^(bicicleta|bici|bike)\b", t)


def marca(texto: str) -> Optional[str]:
    t = f" {norm(texto)} "
    for k, m in _MARCAS:
        if re.search(rf"\b{re.escape(k)}\b", t):
            return m
    return None


def tipo(texto: str) -> Optional[str]:
    t = norm(texto)
    for k, pat in TIPOS.items():
        if re.search(pat, t):
            return k
    return None


def aro(texto: str) -> Optional[str]:
    t = norm(texto).replace(",", ".")
    m = re.search(r"\b(?:aro|rodado|rin|r)\s*(12|14|16|18|20|24|26|27\.5|28|29|700)\b", t) \
        or re.search(r"\b(27\.5|29er|650b)\b", t) or re.search(r"\b(700)\s?c\b", t)
    if not m:
        return None
    v = m.group(1)
    return {"29er": "29", "650b": "27.5", "28": "700c", "700": "700c"}.get(v, v)


def talla(texto: str) -> Optional[str]:
    t = norm(texto)
    m = re.search(r"\btalla\s*(xxs|xs|s|m|l|xl|xxl)\b", t) or re.search(r"\b(xxs|xs|xl|xxl)\b", t) \
        or re.search(r"\btalla\s*(\d{2})\b", t)
    if not m:
        return None
    v = m.group(1)
    return TALLAS.get(v, v + " cm" if v.isdigit() else v.upper())


def material(texto: str) -> Optional[str]:
    t = norm(texto)
    if re.search(r"\b(carbono|carbon|fibra de carbono)\b", t):
        return "carbono"
    if re.search(r"\b(aluminio|alu|alloy)\b", t):
        return "aluminio"
    if re.search(r"\b(acero|cromoly|chromoly|cromo)\b", t):
        return "acero"
    if re.search(r"\b(titanio)\b", t):
        return "titanio"
    return None


def suspension(texto: str) -> Optional[str]:
    t = norm(texto)
    if re.search(r"\b(doble suspension|full suspension|dual suspension|suspension total|doble amortiguacion|full)\b", t):
        return "doble"
    if re.search(r"\b(rigida|sin suspension)\b", t):
        return "rígida"
    if re.search(r"\b(hardtail|suspension delantera|horquilla con suspension|horquilla suspension|suspension)\b", t):
        return "delantera"
    return None


def anio(texto: str) -> Optional[int]:
    m = re.search(r"\b(20[0-2]\d)\b", norm(texto))
    return int(m.group(1)) if m and 2005 <= int(m.group(1)) <= 2027 else None


def leer(bici, texto: str) -> None:
    """Completa solo lo que sigue en None."""
    for campo, fn in (("bike_type", tipo), ("brand", marca), ("wheel", aro), ("size", talla),
                      ("material", material), ("suspension", suspension), ("year", anio)):
        if getattr(bici, campo) is None:
            setattr(bici, campo, fn(texto))
    if bici.bike_type is None and bici.wheel in ("12", "14", "16"):
        bici.bike_type = "infantil"
    if bici.bike_type is None and bici.wheel == "700c":
        bici.bike_type = "ruta"
    if bici.bike_type is None and bici.wheel in ("27.5", "29") or (bici.bike_type is None and bici.suspension == "doble"):
        bici.bike_type = "montaña"
    bici.electric = bici.bike_type == "eléctrica" or bool(re.search(TIPOS["eléctrica"], norm(texto)))
