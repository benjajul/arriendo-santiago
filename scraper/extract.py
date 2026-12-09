"""Extracción de atributos desde texto libre (título + descripción + ficha técnica).

Los portales informan dormitorios/baños/m² de forma estructurada, pero cosas como
terraza, conexión de lavadora, calefacción, refrigerador o tipo de cocina casi
siempre vienen solo en la descripción. Estas funciones las detectan con reglas.

Reglas generales:
- Se trabaja sobre texto en minúsculas y sin tildes.
- Una mención negada ("sin terraza", "no incluye refrigerador") devuelve False.
- Si no hay mención, se devuelve None (no informado).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

# ---------------------------------------------------------------- utilidades


def norm(text: str) -> str:
    """minúsculas, sin tildes, espacios simples."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower().replace("²", "2")  # m² -> m2
    return re.sub(r"\s+", " ", t)


NEG = r"(?:sin|no\s+(?:tiene|cuenta\s+con|incluye|posee|hay|se\s+incluye)|no)"


def _mention(text: str, pattern: str) -> Optional[bool]:
    """True si se menciona, False si se menciona negado, None si no aparece."""
    neg = re.search(rf"\b{NEG}\s+(?:\w+\s+){{0,2}}?(?:{pattern})", text)
    if neg:
        return False
    if re.search(rf"(?:{pattern})", text):
        return True
    return None


def _to_int(s: str) -> Optional[int]:
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


WORD_NUM = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
}

# ---------------------------------------------------------------- atributos


def bedrooms(t: str) -> Optional[int]:
    t = norm(t)
    if re.search(r"\b(estudio|studio|monoambiente|loft)\b", t) and not re.search(r"\d\s*(d|h|dorm)(?![a-z])", t):
        return 0
    m = re.search(r"\b(\d{1,2})\s*(?:dormitorios?|dorms?\.?|habitaciones?|hab\.?|piezas?)\b", t)
    if m:
        return _to_int(m.group(1))
    m = re.search(r"\b(\d)\s*[dh]\s*[+/\-y,]?\s*\d\s*b(?![a-z])", t)  # 2d2b, 2d/1b, 2h-2b
    if m:
        return _to_int(m.group(1))
    m = re.search(r"\b(un|una|dos|tres|cuatro|cinco)\s+(?:dormitorios?|habitaciones?|piezas?)\b", t)
    if m:
        return WORD_NUM[m.group(1)]
    return None


def bathrooms(t: str) -> Optional[int]:
    t = norm(t)
    m = re.search(r"\b(\d{1,2})\s*(?:banos?|bathrooms?)\b", t)
    if m:
        return _to_int(m.group(1))
    m = re.search(r"\b\d\s*[dh]\s*[+/\-y,]?\s*(\d)\s*b(?![a-z])", t)
    if m:
        return _to_int(m.group(1))
    m = re.search(r"\b(un|uno|dos|tres|cuatro)\s+banos?\b", t)
    if m:
        return WORD_NUM[m.group(1)]
    return None


def area_m2(t: str) -> Optional[float]:
    """Superficie útil. Prefiere 'útiles' si aparece; si no, el primer 'NN m2'."""
    t = norm(t)
    m = re.search(r"(\d{2,4}(?:[.,]\d{1,2})?)\s*(?:m2|mts2?|metros(?:\s+cuadrados)?|mt2)\s*(?:utiles|util)", t)
    if not m:
        m = re.search(r"(?:superficie\s+util|m2\s+utiles)\D{0,5}(\d{2,4}(?:[.,]\d{1,2})?)", t)
    if not m:
        m = re.search(r"(\d{2,4}(?:[.,]\d{1,2})?)\s*(?:m2|mts2?|mt2|metros\s+cuadrados)\b", t)
    if m:
        v = float(m.group(1).replace(",", "."))
        return v if 10 <= v <= 1000 else None
    return None


def floor(t: str) -> Optional[int]:
    """Piso de la unidad: 'piso 12', '12° piso', 'en el 5to piso', 'piso n° 3'."""
    t = norm(t)
    # evita "piso flotante", "piso de madera", "piso laminado", "piso cerámico"
    m = re.search(r"\bpiso\s*(?:n[°o.]?\s*)?(\d{1,2})\b(?!\s*(?:m2|mts|metros))", t)
    if m:
        return _to_int(m.group(1))
    m = re.search(r"\b(\d{1,2})\s*(?:°|º|o|er|ro|do|to|vo|mo|no|avo)?\s*piso\b", t)
    if m:
        return _to_int(m.group(1))
    ordinals = {
        "primer": 1, "segundo": 2, "tercer": 3, "cuarto": 4, "quinto": 5, "sexto": 6,
        "septimo": 7, "octavo": 8, "noveno": 9, "decimo": 10,
    }
    m = re.search(r"\b(" + "|".join(ordinals) + r")\s+piso\b", t)
    if m:
        return ordinals[m.group(1)]
    if re.search(r"\bpiso\s+bajo\b|\bprimer\s+nivel\b", t):
        return 1
    return None


def terrace(t: str) -> Optional[bool]:
    return _mention(norm(t), r"terrazas?|balcon(?:es)?|logia\s+y\s+terraza")


def washer_connection(t: str) -> Optional[bool]:
    t = norm(t)
    pat = (
        r"conexion(?:es)?\s+(?:para\s+|de\s+|a\s+)?(?:la\s+)?(?:lavadora|lavarropas?)"
        r"|logia|lavadero|espacio\s+(?:para\s+)?(?:la\s+)?lavadora"
        r"|lavadora(?:\s*-?\s*secadora)?"
    )
    return _mention(t, pat)


HEATING = [
    ("losa radiante", r"losa\s+radiante|piso\s+radiante"),
    ("central", r"calefaccion\s+central|caldera\s+central"),
    ("radiadores", r"radiadores?|termopanel(?:es)?\s+y\s+radiadores"),
    ("bomba de calor / aire acondicionado", r"bomba\s+de\s+calor|aire\s+acondicionado|split|climatizacion"),
    ("gas", r"calefaccion\s+(?:a\s+)?gas|estufa\s+(?:a\s+)?gas"),
    ("eléctrica", r"calefaccion\s+electrica|calefactor(?:es)?\s+electric"),
    ("leña / pellet", r"pellet|lena\b|combustion\s+lenta|chimenea"),
]


def heating(t: str) -> Optional[str]:
    t = norm(t)
    if re.search(rf"\b{NEG}\s+(?:\w+\s+)?calefaccion", t):
        return "sin calefacción"
    found = [name for name, pat in HEATING if re.search(pat, t)]
    if found:
        return ", ".join(dict.fromkeys(found))
    if re.search(r"\bcalefaccion\b", t):
        return "sí (tipo no especificado)"
    return None


def fridge(t: str) -> Optional[bool]:
    return _mention(norm(t), r"refrigerador|refri\b|nevera|frigobar")


def kitchen_type(t: str) -> Optional[str]:
    t = norm(t)
    if re.search(r"cocina\s+(?:tipo\s+|estilo\s+)?americana|cocina\s+abierta|cocina\s+integrada\s+al\s+living", t):
        return "americana"
    if re.search(r"cocina\s+(?:tipo\s+)?cerrada|cocina\s+independiente|cocina\s+separada", t):
        return "cerrada"
    if re.search(r"cocina\s+(?:con\s+)?isla", t):
        return "isla"
    if re.search(r"cocina\s+integrada|kitchenette", t):
        return "integrada"
    return None


STOVES = [
    ("inducción", r"induccion"),
    ("vitrocerámica", r"vitroceramica|vitro\b"),
    ("encimera eléctrica", r"encimera\s+electrica|cocina\s+electrica"),
    ("gas", r"encimera\s+(?:a\s+)?gas|cocina\s+(?:a\s+)?gas|cocina\s+gas"),
]


def stove_type(t: str) -> Optional[str]:
    t = norm(t)
    found = [name for name, pat in STOVES if re.search(pat, t)]
    return ", ".join(found) if found else None


def furnished(t: str) -> Optional[bool]:
    t = norm(t)
    if re.search(r"\bsemi\s*-?\s*amoblad|\bsemiamoblad", t):
        return True
    return _mention(t, r"amoblad[oa]s?|amueblad[oa]s?|full\s+equipad[oa]")


def pets(t: str) -> Optional[bool]:
    t = norm(t)
    if re.search(r"no\s+(?:se\s+)?(?:aceptan|acepta|admiten|permiten|permite)\s+(?:\w+\s+)?mascotas|sin\s+mascotas|mascotas\s*:?\s*no\b", t):
        return False
    if re.search(r"(?:se\s+)?(?:aceptan|acepta|admite|permite)n?\s+(?:\w+\s+)?mascotas|pet\s*friendly|mascotas\s*:?\s*si\b", t):
        return True
    return None


def parking(t: str) -> Optional[int]:
    t = norm(t)
    if re.search(rf"\b{NEG}\s+estacionamiento", t):
        return 0
    m = re.search(r"\b(\d)\s*(?:estacionamientos?|estac\.?)(?!\w)", t)
    if m:
        return _to_int(m.group(1))
    m = re.search(r"\b\d\s*d\s*\d\s*b\s*(\d)\s*e\b", t)  # 2d2b1e
    if m:
        return _to_int(m.group(1))
    if re.search(r"(?:\bcon|\bincluye|\+)\s*(?:\w+\s+)?estacionamiento", t):
        return 1
    if re.search(r"\bestacionamiento\b(?!\s+(?:de\s+)?visitas?)(?!\s+(?:es\s+)?(?:opcional|adicional|aparte))", t):
        return 1
    return None


def storage(t: str) -> Optional[bool]:
    return _mention(norm(t), r"bodegas?\b")


ORIENT = r"(nor\s*-?\s*oriente|nor\s*-?\s*poniente|sur\s*-?\s*oriente|sur\s*-?\s*poniente|norte|sur|oriente|poniente)"


def orientation(t: str) -> Optional[str]:
    m = re.search(rf"orientacion\s*:?\s*(?:al\s+|hacia\s+el\s+)?{ORIENT}", norm(t))
    return m.group(1).replace(" ", "").replace("-", "") if m else None


def near_metro(t: str) -> Optional[str]:
    m = re.search(r"\bmetro\s+(?:estacion\s+)?([a-z][a-z' .]{2,30}?)(?=[,.;:)\-/]|\s+(?:y|a|en|con|l\d)\b|$)", norm(t))
    if m:
        name = m.group(1).strip()
        if name not in {"cercano", "cerca", "a pasos", "de", "del", "y"}:
            return name.title()
    return None


def direct_owner(t: str) -> Optional[bool]:
    """Trato directo: el aviso lo dice explícitamente. No se deduce lo contrario."""
    t = norm(t)
    if re.search(r"due[nñ]o directo|trato directo|directo (?:con|del) (?:el )?due|sin comision|sin corredor|"
                 r"no (?:se )?(?:cobra|paga) comision|arriendo directo", t):
        return True
    return None


def amenity(t: str, pattern: str) -> Optional[bool]:
    return _mention(norm(t), pattern)


# ---------------------------------------------------------------- todo junto


def enrich(listing, text: str) -> None:
    """Completa en el Listing solo los campos que la fuente dejó en None."""
    rules = {
        "bedrooms": bedrooms,
        "bathrooms": bathrooms,
        "area_useful_m2": area_m2,
        "floor": floor,
        "terrace": terrace,
        "washer_connection": washer_connection,
        "heating": heating,
        "fridge": fridge,
        "kitchen_type": kitchen_type,
        "stove_type": stove_type,
        "furnished": furnished,
        "pets_allowed": pets,
        "parking": parking,
        "storage": storage,
        "orientation": orientation,
        "near_metro": near_metro,
        "elevator": lambda s: amenity(s, r"ascensor(?:es)?"),
        "pool": lambda s: amenity(s, r"piscinas?"),
        "gym": lambda s: amenity(s, r"gimnasio|\bgym\b"),
        "concierge": lambda s: amenity(s, r"conserjeria|conserje|porteria|recepcion 24"),
        "bbq": lambda s: amenity(s, r"quinchos?|zona de parrillas?|\bbbq\b"),
        "laundry": lambda s: amenity(s, r"lavanderia"),
        "direct_owner": direct_owner,
    }
    for attr, fn in rules.items():
        if getattr(listing, attr) is None:
            try:
                setattr(listing, attr, fn(text))
            except Exception:  # una regla rota no debe botar el scraping
                pass
