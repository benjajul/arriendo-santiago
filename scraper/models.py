"""Esquema común de un aviso de arriendo.

Todas las fuentes (Portal Inmobiliario, Yapo, TocToc, ...) se normalizan a este
formato. Un campo en ``None`` significa "no informado" (distinto de False = "no tiene").
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Listing:
    # --- identificación ---
    source: str                      # "portalinmobiliario", "yapo", ...
    source_id: str                   # id del aviso en la fuente
    url: str                         # link al aviso original
    title: str = ""

    # --- precio ---
    price: Optional[float] = None    # monto tal como viene publicado
    currency: Optional[str] = None   # "CLP" | "UF"
    price_clp: Optional[int] = None  # normalizado a pesos (UF del día)
    common_expenses_clp: Optional[int] = None  # gastos comunes

    # --- ubicación ---
    address: Optional[str] = None
    comuna: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    geo_source: Optional[str] = None  # "fuente" | "nominatim" | ...

    # --- características principales ---
    property_type: Optional[str] = None  # "departamento" | "casa" | ...
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    area_useful_m2: Optional[float] = None
    area_total_m2: Optional[float] = None
    floor: Optional[int] = None          # piso de la unidad
    parking: Optional[int] = None
    storage: Optional[bool] = None       # bodega

    # --- equipamiento (lo que pediste) ---
    terrace: Optional[bool] = None
    washer_connection: Optional[bool] = None
    heating: Optional[str] = None        # "central", "losa radiante", "eléctrica", "gas", ...
    fridge: Optional[bool] = None
    kitchen_type: Optional[str] = None   # "americana" | "cerrada" | "integrada" | "isla"
    stove_type: Optional[str] = None     # "encimera vitrocerámica", "inducción", "gas", ...

    # --- extras relevantes ---
    furnished: Optional[bool] = None
    pets_allowed: Optional[bool] = None
    orientation: Optional[str] = None    # "norte", "nororiente", ...
    elevator: Optional[bool] = None
    pool: Optional[bool] = None
    gym: Optional[bool] = None
    concierge: Optional[bool] = None     # conserjería
    bbq: Optional[bool] = None           # quincho
    laundry: Optional[bool] = None       # lavandería del edificio
    direct_owner: Optional[bool] = None  # trato directo con el dueño (sin corredora)
    near_metro: Optional[str] = None     # nombre de la estación si se menciona
    publisher: Optional[str] = None      # corredora / particular
    project_units: Optional[int] = None  # edificios multifamily: unidades disponibles ("Desde $...")
    # --- vacaciones ---
    guests: Optional[int] = None         # hasta cuántas personas
    price_period: Optional[str] = None   # "noche" | "semana" | "mes" (a qué corresponde el precio)
    sea_view: Optional[bool] = None      # vista al mar o frente a la playa
    published_at: Optional[str] = None
    images: list[str] = field(default_factory=list)
    description: str = ""

    # --- control (lo llena run.py) ---
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    active: bool = True
    detail_fetched: bool = False         # ya se leyó la ficha completa del aviso
    fingerprint: Optional[str] = None    # para detectar el mismo depto en 2 portales

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"

    def compute_fingerprint(self) -> str:
        """Huella aproximada: comuna + dormitorios + baños + m² redondeado + precio redondeado.

        Sirve para marcar avisos probablemente duplicados entre portales (no para borrar).
        """
        parts = [
            (self.comuna or "").lower(),
            str(self.bedrooms or ""),
            str(self.bathrooms or ""),
            str(round(self.area_useful_m2 or 0)),
            str(round((self.price_clp or 0) / 10_000)),
        ]
        self.fingerprint = hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]
        return self.fingerprint

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        return d
