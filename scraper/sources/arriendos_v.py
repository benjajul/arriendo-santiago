"""Arriendos en la V Región: piezas, departamentos y casas (Valparaíso, Viña, Quilpué, Villa Alemana…).

Mismas tarjetas que los arriendos de Santiago (revisado el 29-dic-2026):

- Yapo: /bienes-raices-alquiler-<apartamentos|casas|cuartos>/valparaiso, 20 por página (.N).
  Hoy 1.658 deptos, 673 casas y 291 piezas. Tarjetas `a.item-card-link` con `.card_spec`.
- Chilepropiedades: /propiedades/arriendo-mensual/<departamento|casa>/v-region-de-valparaiso/<n>
  (1.245 deptos y 396 casas, 10 por página, Crawl-delay 2). No tiene categoría de piezas.
- Portal Inmobiliario: /arriendo/<departamento|casa>/<comuna>-valparaiso. Para que no bloquee,
  se turna con la venta: arriendos V Región las semanas pares, venta las impares.
"""
from __future__ import annotations

import re

from ..htmlparse import HTMLParser
from ..normalize import parse_number
from .base import bedrooms_value
from .chilepropiedades import Chilepropiedades
from .portalinmobiliario import PAGE_SIZE, PortalInmobiliario, slug
from .venta import PortalInmobiliarioVenta, rotar, semana_par
from .yapo import Yapo

TIPOS_YAPO = {"apartamentos": "departamento", "casas": "casa", "cuartos": "pieza"}


class YapoArriendosV(Yapo):
    detail_link_re = re.compile(r"yapo\.cl/bienes-raices-alquiler-(?:apartamentos|casas|cuartos)/[^/?#]+/\d{6,}$")
    max_pages = 120

    def search_streams(self):
        for cat in rotar(list(TIPOS_YAPO)):
            path = f"/bienes-raices-alquiler-{cat}/valparaiso"
            yield (self.base_url + path if n == 1 else f"{self.base_url}{path}.{n}" for n in range(1, self.max_pages + 1))

    def parse_search(self, html, page_url):
        items = super().parse_search(html, page_url)
        specs = {}
        for card in HTMLParser(html).css("a.item-card-link"):
            href = (card.attributes.get("href") or "").split("?")[0]
            specs[href.rsplit("/", 1)[-1]] = [s.text(strip=True).lower() for s in card.css(".card_spec")]
        for it in items:
            sp = specs.get(it.source_id, [])
            cat = re.search(r"alquiler-(apartamentos|casas|cuartos)/", it.url)
            it.property_type = TIPOS_YAPO[cat.group(1)] if cat else "departamento"
            for t in sp:
                if "dormitorio" in t:
                    it.bedrooms = bedrooms_value(t)
                elif "baño" in t:
                    n = parse_number(t)
                    it.bathrooms = int(n) if n is not None else it.bathrooms
                elif "m²" in t or "m2" in t:
                    it.area_useful_m2 = parse_number(t)
            if it.property_type == "pieza" and not it.bedrooms:   # una pieza es un dormitorio, aunque diga "loft"
                it.bedrooms = 1
        return items


_CP_DEPTO_O_CASA = re.compile(r"chilepropiedades\.cl/ver-publicacion/arriendo-mensual/[^/]+/(?:departamento|casa)/[^/]+/\d{5,}$")


class ChilepropiedadesArriendosV(Chilepropiedades):
    detail_link_re = _CP_DEPTO_O_CASA
    max_pages = 200

    def search_streams(self):
        for tipo in rotar(["departamento", "casa"]):
            path = f"/propiedades/arriendo-mensual/{tipo}/v-region-de-valparaiso"
            yield (f"{self.base_url}{path}/{n}" for n in range(self.max_pages))

    def parse_search(self, html, page_url):
        items = super().parse_search(html, page_url)
        for it in items:
            it.property_type = "casa" if "/casa/" in it.url else "departamento"
            if it.property_type == "casa":
                it.title = "Casa en arriendo" + (f", {it.address}" if it.address else "")
        return items


class PortalInmobiliarioArriendosV(PortalInmobiliario):
    max_pages = 42
    listing_budget_s = 60 * 60
    COMUNAS = PortalInmobiliarioVenta.COMUNAS_V_DEPTOS

    def run(self):
        if not semana_par():
            self.listings_complete = False
            self.turno = "le toca la próxima semana (se turna con la venta para no recargar el portal)"
            return []
        return super().run()

    def search_streams(self):
        streams = [(t, c) for t in ("departamento", "casa") for c in self.COMUNAS]
        for tipo, comuna in rotar(streams):
            path = f"/arriendo/{tipo}/{slug(comuna)}-valparaiso"
            yield (self.base_url + path if k == 0 else f"{self.base_url}{path}/_Desde_{k * PAGE_SIZE + 1}"
                   for k in range(self.max_pages))

    def parse_search(self, html, page_url):
        items = super().parse_search(html, page_url)
        tipo = "casa" if "/arriendo/casa/" in page_url else "departamento"
        for it in items:
            it.property_type = tipo
        return items


ARRIENDOS_V_SOURCES = {
    PortalInmobiliarioArriendosV.name: PortalInmobiliarioArriendosV,
    YapoArriendosV.name: YapoArriendosV,
    ChilepropiedadesArriendosV.name: ChilepropiedadesArriendosV,
}
