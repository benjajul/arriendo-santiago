"""Reglas para sacar datos de autos desde texto libre (título, descripción y ficha).

Los portales informan año, km, transmisión y combustible de forma ordenada, pero
lo que más pesa al comprar (único dueño, mantenciones, papeles al día, si recibe
auto en parte de pago...) casi siempre viene solo en la descripción.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

from ..extract import NEG, _mention, norm

THIS_YEAR = date.today().year

# Marcas que se venden en Chile (para reconocer la marca en un título).
BRANDS = [
    "Alfa Romeo", "Aston Martin", "Audi", "BAIC", "BMW", "BYD", "Changan", "Chery", "Chevrolet", "Chrysler",
    "Citroën", "Cupra", "Dodge", "DFSK", "DS", "Deepal", "Dongfeng", "Exeed", "Ferrari", "Fiat", "Ford", "Foton",
    "GAC", "Geely", "Great Wall", "Haval", "Honda", "Hyundai", "Infiniti", "Isuzu", "JAC", "Jaecoo", "Jaguar", "Jeep",
    "Jetour", "JMC", "Kaiyi", "Karry", "Kia", "KGM", "Land Rover", "Lexus", "Lifan", "Mahindra", "Maserati", "Maxus",
    "Mazda", "Mercedes-Benz", "MG", "Mini", "Mitsubishi", "Nissan", "Omoda", "Opel", "Peugeot", "Porsche", "Ram",
    "Renault", "Riddara", "Skoda", "SsangYong", "Subaru", "Suzuki", "Tesla", "Toyota", "Volkswagen", "Volvo", "Zotye",
]
ALIASES = {"vw": "Volkswagen", "mercedes": "Mercedes-Benz", "mercedes benz": "Mercedes-Benz", "chevy": "Chevrolet",
           "citroen": "Citroën", "great-wall": "Great Wall", "land-rover": "Land Rover", "ssang yong": "SsangYong",
           "mini cooper": "Mini", "range rover": "Land Rover"}
_BRAND_KEYS = sorted([(norm(b), b) for b in BRANDS] + [(k, v) for k, v in ALIASES.items()], key=lambda x: -len(x[0]))


def brand_from_text(text: str) -> Optional[str]:
    t = " " + norm(text).replace("-", " ") + " "
    for key, brand in _BRAND_KEYS:
        if f" {key.replace('-', ' ')} " in t:
            return brand
    return None


def split_title(title: str, brand: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """'Toyota Yaris 1.5 GLi Sport 2019' -> ('Yaris', '1.5 GLi Sport')."""
    if not title or not brand:
        return None, None
    t = re.sub(r"\b(19[5-9]\d|20[0-4]\d)\b", " ", title)          # sin el año
    t = re.sub(r"(?i)\b(se vende|vendo|venta|oportunidad|impecable|full|unico dueño|único dueño)\b", " ", t)
    words = t.split()
    nb = norm(brand).split()
    i = 0
    while i < len(words) and norm(words[i]) not in nb[:1] and i < 3:
        i += 1
    rest = words[i + len(nb):] if i < len(words) else words
    if not rest:
        return None, None
    model = rest[0].strip(",.-").title() if not rest[0].isupper() or len(rest[0]) > 3 else rest[0]
    version = " ".join(rest[1:]).strip(" ,.-") or None
    return model or None, (version[:60] if version else None)


def year(t: str) -> Optional[int]:
    for m in re.finditer(r"\b(19[6-9]\d|20[0-4]\d)\b", t):
        y = int(m.group(1))
        if 1960 <= y <= THIS_YEAR + 1:
            return y
    return None


def km(t: str) -> Optional[int]:
    t = norm(t)
    if re.search(r"\b0\s*km\b|\bcero kilometro", t):
        return 0
    m = re.search(r"(\d{1,3}(?:[.,\s]\d{3})+|\d{1,7})\s*(?:km|kms|kilometros)\b", t)
    if m:
        n = int(re.sub(r"\D", "", m.group(1)))
        return n if n < 2_000_000 else None
    m = re.search(r"\b(\d{2,3})\s*mil\s*(?:km|kms|kilometros)\b", t)
    if m:
        return int(m.group(1)) * 1000
    return None


def transmission(t: str) -> Optional[str]:
    t = norm(t)
    if re.search(r"\b(automatica|automatico|automatic|aut\.?|at|cvt|dct|tiptronic|dsg|steptronic)\b", t):
        return "automática"
    if re.search(r"\b(manual|mecanica|mecanico|mt)\b", t):
        return "manual"
    return None


FUELS = [
    ("híbrido enchufable", r"\bphev\b|hibrido enchufable|plug.?in"),
    ("eléctrico", r"\belectrico\b|\bev\b|100\s*% electrico|\bbev\b"),
    ("híbrido", r"\bhibrido\b|\bhybrid\b|\bhev\b|\bmhev\b|mild hybrid"),
    ("diésel", r"\bdiesel\b|\bdisel\b|\bpetrolero\b|\bcrdi\b|\btdi\b|\bhdi\b|\bdci\b|\bd-4d\b"),
    ("gas", r"\bglp\b|\bgnc\b|\ba gas\b|gas licuado"),
    ("bencina", r"\bbencina\b|\bnafta\b|\bgasolina\b|\bbencinero\b"),
]


def fuel(t: str) -> Optional[str]:
    t = norm(t)
    for name, pat in FUELS:
        if re.search(pat, t):
            return name
    return None


BODIES = [
    ("pick-up", r"pick\s*-?\s*up|camioneta doble cabina|doble cabina|cabina simple"),
    ("suv", r"\bsuv\b|todo terreno|\bjeep\b(?! [a-z]+ (?:cherokee|wrangler))|crossover"),
    ("station wagon", r"station\s*wagon|\bsw\b|\bfamiliar\b"),
    ("hatchback", r"hatch\s*back|\bhb\b|\b5p\b|5 puertas"),
    ("sedán", r"\bsedan\b|\b4p\b|4 puertas"),
    ("coupé", r"\bcoupe\b|\bcupe\b"),
    ("convertible", r"convertible|cabriolet|descapotable|roadster"),
    ("minivan", r"minivan|\bvan\b(?! cargo)|7 asientos|7 pasajeros|monovolumen"),
    ("furgón", r"furgon|\bcargo\b|utilitario"),
]


def body(t: str) -> Optional[str]:
    t = norm(t)
    for name, pat in BODIES:
        if re.search(pat, t):
            return name
    return None


def traction(t: str) -> Optional[str]:
    t = norm(t)
    if re.search(r"\b4x4\b|\b4wd\b|traccion (?:integral|total|4x4)", t):
        return "4x4"
    if re.search(r"\bawd\b|all wheel|quattro|4motion|xdrive|4matic|symmetrical", t):
        return "awd"
    if re.search(r"\b4x2\b|\b2wd\b|\bfwd\b|\brwd\b", t):
        return "4x2"
    return None


def engine_l(t: str) -> Optional[float]:
    t = norm(t)
    m = re.search(r"\b([0-6][.,]\d)\s*(?:l\b|lts?\b|litros|cc\b|t\b|tsi|tfsi|turbo|vvt|i-vtec|skyactiv|mpi|gdi|crdi|tdi|hdi|dci|cvt|at\b|mt\b|\s|$)", t)
    if m:
        v = float(m.group(1).replace(",", "."))
        return v if 0.6 <= v <= 7.0 else None
    m = re.search(r"\b(\d{3,4})\s*cc\b", t)
    if m:
        v = round(int(m.group(1)) / 1000, 1)
        return v if 0.6 <= v <= 7.0 else None
    return None


def power_hp(t: str) -> Optional[int]:
    m = re.search(r"\b(\d{2,3})\s*(?:hp|cv|caballos)\b", norm(t))
    if m:
        v = int(m.group(1))
        return v if 40 <= v <= 900 else None
    return None


def doors(t: str) -> Optional[int]:
    m = re.search(r"\b([2-5])\s*(?:p\b|puertas)", norm(t))
    return int(m.group(1)) if m else None


def condition(t: str, km_value: Optional[int], year_value: Optional[int]) -> Optional[str]:
    t = norm(t)
    if km_value == 0 or re.search(r"\b0\s*km\b|\bnuevo sin uso\b|\bauto nuevo\b|\b0km\b", t):
        return "nuevo"
    if re.search(r"semi\s*-?\s*nuevo|seminuevo|certificado", t):
        return "seminuevo"
    if km_value is not None or year_value is not None or re.search(r"\busado\b", t):
        return "usado"
    return None


def owners(t: str) -> tuple[Optional[bool], Optional[int]]:
    t = norm(t)
    if re.search(r"(?:unico|1er|primer|un solo|1)\s+(?:y unico\s+)?(?:duen|propietari)", t):
        return True, 1
    m = re.search(r"\b([2-5])\s*(?:duenos|propietarios)\b", t)
    if m:
        return False, int(m.group(1))
    m = re.search(r"\b(segundo|tercer)\s+dueno\b", t)
    if m:
        return False, {"segundo": 2, "tercer": 3}[m.group(1)]
    return None, None


def seller_type(t: str) -> Optional[str]:
    t = norm(t)
    if re.search(r"\bautomotora\b|\bconcesionari|\bseminuevos\b|\bdealer\b|\bconsignacion\b|\busados\s+[a-z]+\b(?=.*\bsucursal)", t):
        return "automotora"
    if re.search(r"\bparticular\b|\bdueno vende\b|\bvendo mi\b|\bsin intermediarios\b", t):
        return "particular"
    return None


def enrich(car, text: str) -> None:
    """Completa solo lo que la fuente dejó en None."""
    raw = text or ""
    t = norm(raw)
    simple = {
        "year": lambda: year(raw),
        "km": lambda: km(raw),
        "transmission": lambda: transmission(raw),
        "fuel": lambda: fuel(raw),
        "body": lambda: body(raw),
        "traction": lambda: traction(raw),
        "engine_l": lambda: engine_l(raw),
        "power_hp": lambda: power_hp(raw),
        "doors": lambda: doors(raw),
        "seller_type": lambda: seller_type(raw),
        "maintenance_ok": lambda: _mention(t, r"mantenciones? (?:al dia|en (?:la )?(?:marca|concesionari\w*|servicio oficial))|mantencion(?:es)? (?:realizadas|completas|oficiales)|libro de mantenciones"),
        "papers_ok": lambda: _mention(t, r"(?:papeles|documentos|documentacion) al dia|revision tecnica (?:al dia|vigente)|permiso de circulacion (?:al dia|vigente|pagado)"),
        "warranty": lambda: _mention(t, r"garantia"),
        "financing": lambda: _mention(t, r"financiamiento|credito automotriz|financiable|cuotas|pie desde"),
        "trade_in": lambda: _mention(t, r"(?:recibo|recibe|recibimos|acepto|aceptamos) (?:tu |su |auto |vehiculo |vehiculos )*(?:en )?parte de pago|parte de pago"),
        "negotiable": lambda: _mention(t, r"conversable|negociable|escucho ofertas|precio a tratar"),
        "crashed": lambda: (False if re.search(r"\bsin (?:choques|detalles|golpes)\b|\bnunca chocado\b|\bcero choques\b", t)
                            else True if re.search(r"\b(?:chocado|choque frontal|siniestrado|perdida total)\b", t) else None),
        "air_conditioning": lambda: _mention(t, r"aire acondicionado|climatizador|\ba/?c\b"),
        "rear_camera": lambda: _mention(t, r"camara (?:de )?(?:retroceso|trasera|reversa|360)"),
        "parking_sensors": lambda: _mention(t, r"sensor(?:es)? (?:de )?(?:retroceso|estacionamiento|proximidad)"),
        "carplay": lambda: _mention(t, r"car\s*play|android auto"),
        "leather": lambda: _mention(t, r"(?:asientos|tapiz|tapiceria) (?:de )?cuero|\bcuero\b"),
        "sunroof": lambda: _mention(t, r"sunroof|sun roof|techo (?:solar|panoramico|corredizo)"),
        "alloy_wheels": lambda: _mention(t, r"llantas (?:de )?(?:aleacion|aro)"),
        "abs": lambda: _mention(t, r"frenos? abs|\babs\b"),
    }
    for attr, fn in simple.items():
        if getattr(car, attr) is None:
            try:
                setattr(car, attr, fn())
            except Exception:  # una regla rota no debe botar el scraping
                pass
    if car.single_owner is None:
        car.single_owner, n = owners(raw)
        car.owners = car.owners or n
    if car.airbags is None:
        m = re.search(r"\b(\d{1,2})\s*(?:airbags?|bolsas de aire)", t)
        car.airbags = int(m.group(1)) if m and 1 <= int(m.group(1)) <= 12 else None
    if car.brand is None:
        car.brand = brand_from_text(f"{car.title} {raw[:300]}")
    if car.model is None and car.brand:
        car.model, v = split_title(car.title, car.brand)
        car.version = car.version or v
    if car.condition is None:
        car.condition = condition(f"{car.title} {raw[:500]}", car.km, car.year)
