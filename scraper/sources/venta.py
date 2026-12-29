"""Venta de viviendas: casas y departamentos en la Región Metropolitana y la V Región.

Mismos portales y mismo HTML que los arriendos (revisado el 26-dic-2026), con otras rutas:

- Yapo: /bienes-raices-venta-de-propiedades-apartamentos/<region> y ...-casas/<region>,
  con region = region-metropolitana | valparaiso. 20 avisos por página (.N), tarjetas
  `a.item-card-link` iguales a las de arriendo y además `.card_spec` ("2 Dormitorios",
  "1 Baños", "56 m²"). Hoy: 21.554 deptos y 13.770 casas en la RM, 3.975 y 3.828 en la V.
- Chilepropiedades: /propiedades/venta/<departamento|casa>/<region-metropolitana-de-santiago-rm |
  region-de-valparaiso-v>/<n>, 10 por página, Crawl-delay 2 (31.800 avisos en total).
- Portal Inmobiliario: /venta/<departamento|casa>/<comuna>-<metropolitana|valparaiso>, igual que
  arriendo (48 por página, máx. 42 páginas por búsqueda). El robots.txt se revisa en cada corrida.

Son muchas páginas, así que cada portal tiene un tiempo máximo para los listados y empieza
cada semana por una búsqueda distinta: en pocas semanas se cubre todo. Como una lectura puede
quedar incompleta, en venta un aviso que no aparece no se da de baja de inmediato: se retira
cuando lleva 30 días sin verse.
"""
from __future__ import annotations

import re
from datetime import date

from ..htmlparse import HTMLParser
from ..normalize import COMUNAS_RM, COMUNAS_V, parse_number
from .base import bedrooms_value
from .chilepropiedades import Chilepropiedades
from .portalinmobiliario import COMUNAS as COMUNAS_RM_DEPTOS, PAGE_SIZE, PortalInmobiliario, slug
from .yapo import Yapo

TIPOS = {"departamento": "apartamentos", "casa": "casas"}


def semana_par() -> bool:
    """Portal Inmobiliario bloquea si se le pide mucho: venta y arriendos V Región se turnan."""
    return date.today().isocalendar()[1] % 2 == 0


def rotar(streams: list) -> list:
    """Empieza cada semana por una búsqueda distinta (el tiempo máximo corta las últimas)."""
    if not streams:
        return streams
    k = date.today().isocalendar()[1] % len(streams)
    return streams[k:] + streams[:k]


class YapoVenta(Yapo):
    detail_link_re = re.compile(r"yapo\.cl/bienes-raices-venta-de-propiedades-(?:apartamentos|casas)/[^/?#]+/\d{6,}$")
    max_pages = 1150
    listing_budget_s = 110 * 60
    detail_budget_s = 30 * 60
    REGIONES = ("region-metropolitana", "valparaiso")

    def search_streams(self):
        streams = []
        for tipo, cat in TIPOS.items():
            for reg in self.REGIONES:
                path = f"/bienes-raices-venta-de-propiedades-{cat}/{reg}"
                streams.append((tipo, path))
        for tipo, path in rotar(streams):
            yield self._pages(path)

    def _pages(self, path):
        yield self.base_url + path
        for n in range(2, self.max_pages + 1):
            yield f"{self.base_url}{path}.{n}"

    def parse_search(self, html, page_url):
        items = super().parse_search(html, page_url)
        tree = HTMLParser(html)
        specs = {}
        for card in tree.css("a.item-card-link"):
            href = (card.attributes.get("href") or "").split("?")[0]
            specs[href.rsplit("/", 1)[-1]] = [s.text(strip=True).lower() for s in card.css(".card_spec")]
        for it in items:
            it.property_type = "casa" if "-casas/" in it.url else "departamento"
            for t in specs.get(it.source_id, []):
                if "dormitorio" in t:
                    it.bedrooms = bedrooms_value(t)
                elif "baño" in t:
                    n = parse_number(t)
                    it.bathrooms = int(n) if n is not None else it.bathrooms
                elif "m²" in t or "m2" in t:
                    it.area_useful_m2 = parse_number(t)
        return items


_CP_ARRIENDO_LIKE = re.compile(r"chilepropiedades\.cl/ver-publicacion/arriendo-mensual/[^/]+/(?:departamento|casa)/[^/]+/\d{5,}$")


class ChilepropiedadesVenta(Chilepropiedades):
    detail_link_re = re.compile(r"chilepropiedades\.cl/ver-publicacion/venta/[^/]+/(?:departamento|casa)/[^/]+/\d{5,}$")
    max_pages = 1600
    listing_budget_s = 240 * 60
    REGIONES = ("region-metropolitana-de-santiago-rm", "region-de-valparaiso-v")

    def search_streams(self):
        streams = [(tipo, reg) for tipo in TIPOS for reg in self.REGIONES]
        for tipo, reg in rotar(streams):
            path = f"/propiedades/venta/{tipo}/{reg}"
            yield (f"{self.base_url}{path}/{n}" for n in range(self.max_pages))

    def parse_search(self, html, page_url):
        # la tarjeta de venta es igual a la de arriendo: se reutiliza con la ruta de venta
        html = html.replace("/ver-publicacion/venta/", "/ver-publicacion/arriendo-mensual/")
        self.detail_link_re, original = _CP_ARRIENDO_LIKE, self.detail_link_re
        try:
            items = super().parse_search(html, page_url)
        finally:
            self.detail_link_re = original
        # "Terreno" en la tarjeta de una casa es el tamaño del sitio
        terreno = {}
        for card in HTMLParser(html).css(".clp-list-search-card-layout"):
            a = card.css_first('a[href*="/ver-publicacion/"]')
            for d, v in zip(card.css(".clp-feature-description"), card.css(".clp-feature-value")):
                if a and d.text(strip=True).lower().startswith("terreno"):
                    terreno[(a.attributes.get("href") or "").rsplit("/", 1)[-1]] = parse_number(v.text(strip=True))
        out = []
        for it in items:
            it.url = it.url.replace("/ver-publicacion/arriendo-mensual/", "/ver-publicacion/venta/")
            it.property_type = "casa" if "/casa/" in it.url else "departamento"
            if it.property_type == "casa" and terreno.get(it.source_id):
                it.area_total_m2 = terreno[it.source_id]
            it.title = f"{'Casa' if it.property_type == 'casa' else 'Departamento'} en venta{', ' + it.address if it.address else ''}"
            out.append(it)
        return out


class PortalInmobiliarioVenta(PortalInmobiliario):
    max_pages = 42

    def run(self):
        if semana_par():
            self.listings_complete = False
            self.turno = "le toca la próxima semana (se turna con arriendos V Región para no recargar el portal)"
            return []
        return super().run()

    listing_budget_s = 90 * 60
    detail_budget_s = 30 * 60
    # departamentos: comunas con edificios; casas: todas las comunas de las dos regiones
    COMUNAS_V_DEPTOS = ["Viña del Mar", "Valparaíso", "Concón", "Quilpué", "Villa Alemana", "Quintero",
                        "Puchuncaví", "Zapallar", "Papudo", "Algarrobo", "El Quisco", "El Tabo", "Cartagena",
                        "San Antonio", "Santo Domingo", "Los Andes", "San Felipe", "Quillota", "La Calera",
                        "Limache", "Olmué", "Casablanca", "La Cruz", "La Ligua"]

    def search_streams(self):
        streams = [("departamento", c, "metropolitana") for c in COMUNAS_RM_DEPTOS]
        streams += [("departamento", c, "valparaiso") for c in self.COMUNAS_V_DEPTOS]
        streams += [("casa", c, "metropolitana") for c in COMUNAS_RM]
        streams += [("casa", c, "valparaiso") for c in COMUNAS_V if c not in ("Juan Fernández", "Isla de Pascua")]
        for tipo, comuna, reg in rotar(streams):
            yield self._pages(f"/venta/{tipo}/{slug(comuna)}-{reg}")

    def _pages(self, path):
        yield self.base_url + path
        for k in range(1, self.max_pages):
            yield f"{self.base_url}{path}/_Desde_{k * PAGE_SIZE + 1}"

    def parse_search(self, html, page_url):
        items = super().parse_search(html, page_url)
        tipo = "casa" if "/venta/casa/" in page_url else "departamento"
        for it in items:
            it.property_type = tipo
        return items


VENTA_SOURCES = {
    PortalInmobiliarioVenta.name: PortalInmobiliarioVenta,
    YapoVenta.name: YapoVenta,
    ChilepropiedadesVenta.name: ChilepropiedadesVenta,
}
