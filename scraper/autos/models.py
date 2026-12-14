"""Esquema común de un aviso de auto (nuevo, seminuevo o usado).

Igual que en arriendos: `None` = el aviso no lo informa; `False` = informa que no.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Car:
    # --- identificación
    source: str
    source_id: str
    url: str
    title: str = ""

    # --- precio
    price: Optional[float] = None
    currency: Optional[str] = None          # "CLP" | "UF" | "USD"
    price_clp: Optional[int] = None
    price_before_clp: Optional[int] = None  # precio tachado (oferta)
    price_max_clp: Optional[int] = None     # catálogo de 0 km: precio de la versión más cara
    catalog: bool = False                   # True = modelo nuevo de un catálogo de marca, no un aviso de un auto puntual

    # --- vehículo
    brand: Optional[str] = None
    model: Optional[str] = None
    version: Optional[str] = None
    year: Optional[int] = None
    km: Optional[int] = None
    condition: Optional[str] = None         # "nuevo" | "seminuevo" | "usado"
    body: Optional[str] = None              # carrocería publicada (solo si la clasificación es verificada o probable)
    body_original: Optional[str] = None     # lo que dice el CAMPO de carrocería del portal, sin tocar
    body_status: Optional[str] = None       # verificado | probable | pendiente | conflicto | sin_datos
    body_source: Optional[str] = None       # de dónde salió la carrocería publicada
    body_evidence: list[str] = field(default_factory=list)  # por qué (para auditar)
    fuel: Optional[str] = None              # bencina, diésel, híbrido, híbrido enchufable, eléctrico, gas
    transmission: Optional[str] = None      # manual | automática
    traction: Optional[str] = None          # 4x2 | 4x4 | awd
    engine_l: Optional[float] = None        # cilindrada en litros (1.6)
    power_hp: Optional[int] = None
    doors: Optional[int] = None
    seats: Optional[int] = None
    color: Optional[str] = None

    # --- vendedor y ubicación
    seller_type: Optional[str] = None       # "automotora" | "particular"
    seller: Optional[str] = None
    region: Optional[str] = None
    city: Optional[str] = None

    # --- historia y condiciones de venta (lo que más pesa al comprar)
    single_owner: Optional[bool] = None
    owners: Optional[int] = None
    maintenance_ok: Optional[bool] = None   # mantenciones al día / en concesionario
    papers_ok: Optional[bool] = None        # permiso, revisión técnica y SOAP al día
    warranty: Optional[bool] = None
    financing: Optional[bool] = None
    trade_in: Optional[bool] = None         # recibe auto en parte de pago
    negotiable: Optional[bool] = None
    crashed: Optional[bool] = None          # el aviso dice si tuvo choques (False = "sin choques")

    # --- equipamiento
    air_conditioning: Optional[bool] = None
    rear_camera: Optional[bool] = None
    parking_sensors: Optional[bool] = None
    carplay: Optional[bool] = None          # Apple CarPlay / Android Auto
    leather: Optional[bool] = None
    sunroof: Optional[bool] = None
    alloy_wheels: Optional[bool] = None
    airbags: Optional[int] = None
    abs: Optional[bool] = None

    images: list[str] = field(default_factory=list)
    description: str = ""

    # --- control
    detail_fetched: bool = False

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        return d
