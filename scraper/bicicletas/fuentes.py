"""Portales de bicicletas.

- Yapo: /anuncios-clasificados-deportes-y-ocio-bicicletas/<region-metropolitana|valparaiso>[.N]
  (14.200 y 1.890 avisos el 29-dic-2026, 20 por página). Tarjeta `a.item-card-link` igual a la de
  propiedades: precio, "Región, Comuna", título, descripción corta y `.card_spec` "Usado" / "Nuevo".
  Incluye repuestos y accesorios: se separan con leer.es_parte().

Mercado Libre queda fuera: su robots.txt no permite este tipo de lectura.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Optional
from urllib.parse import urljoin

from ..htmlparse import HTMLParser
from ..normalize import comuna_from_text, parse_price
from ..sources.base import Source, img_url
from . import leer as L


@dataclass
class Bici:
    source: str
    source_id: str
    url: str
    title: str = ""
    price: Optional[float] = None
    currency: Optional[str] = None
    price_clp: Optional[int] = None
    region: Optional[str] = None          # "RM" | "V"
    city: Optional[str] = None            # comuna
    condition: Optional[str] = None       # "nueva" | "usada"
    bike_type: Optional[str] = None       # montaña, ruta, urbana, gravel, bmx, eléctrica, infantil, plegable
    brand: Optional[str] = None
    wheel: Optional[str] = None           # "29", "27.5", "26", "700c", "20", "16"...
    size: Optional[str] = None            # XS..XL o "54 cm"
    material: Optional[str] = None        # carbono, aluminio, acero, titanio
    suspension: Optional[str] = None      # rígida, delantera, doble
    electric: Optional[bool] = None
    year: Optional[int] = None
    images: list[str] = field(default_factory=list)
    description: str = ""
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    active: bool = True
    detail_fetched: bool = False
    fingerprint: Optional[str] = None

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"

    def compute_fingerprint(self) -> str:
        parts = [(self.brand or "").lower(), self.bike_type or "", self.wheel or "", self.size or "",
                 str(round((self.price_clp or 0) / 5_000)), (self.city or "").lower()]
        self.fingerprint = hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]
        return self.fingerprint

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        return d


REGIONES = {"region metropolitana": "RM", "metropolitana": "RM", "valparaiso": "V"}


class YapoBicicletas(Source):
    name = "yapo"
    label = "Yapo"
    base_url = "https://www.yapo.cl"
    detail_link_re = re.compile(r"yapo\.cl/anuncios-clasificados-deportes-y-ocio-bicicletas/[^/?#]+/\d{6,}$")
    max_pages = 720
    max_details = 0             # la tarjeta trae lo necesario: no se piden fichas
    listing_budget_s = 70 * 60
    STREAMS = ("region-metropolitana", "valparaiso")

    def search_streams(self):
        regs = list(self.STREAMS)
        k = date.today().isocalendar()[1] % len(regs)   # cada semana empieza por otra región
        for reg in regs[k:] + regs[:k]:
            path = f"/anuncios-clasificados-deportes-y-ocio-bicicletas/{reg}"
            def pages(path=path):
                yield self.base_url + path
                for n in range(2, self.max_pages + 1):
                    yield f"{self.base_url}{path}.{n}"
            yield pages()

    def parse_search(self, html: str, page_url: str) -> list[Bici]:
        from ..extract import norm
        tree = HTMLParser(html)
        out, seen = [], set()
        for card in tree.css("a.item-card-link"):
            url = urljoin(page_url, card.attributes.get("href") or "").split("?")[0].split("#")[0]
            if not self.detail_link_re.search(url) or url in seen:
                continue
            seen.add(url)
            b = Bici(source=self.name, source_id=self.id_from_url(url), url=url)
            t = card.css_first(".card_title")
            b.title = t.text(strip=True) if t else ""
            if L.es_parte(b.title):
                continue
            p = card.css_first(".card_price")
            if p:
                b.price, b.currency = parse_price(p.text(strip=True))
            sub = card.css_first(".card_subtitle")
            if sub:
                reg, _, com = sub.text(strip=True).partition(",")
                b.region = REGIONES.get(norm(reg).strip())
                b.city = com.strip() or None
            d = card.css_first(".card_description")
            b.description = d.text(strip=True) if d else ""
            specs = [norm(s.text(strip=True)) for s in card.css(".card_spec")]
            b.condition = "nueva" if "nuevo" in specs else "usada" if "usado" in specs else None
            src = img_url(card.css_first("img"))
            if src:
                b.images = [src]
            L.leer(b, f"{b.title} {b.description}")
            out.append(b)
        return out

    def _finish(self, item):
        if item.price_clp is None and item.price and (item.currency or "CLP") == "CLP":
            item.price_clp = int(item.price)
        item.compute_fingerprint()
        return item


SOURCES = {YapoBicicletas.name: YapoBicicletas}
