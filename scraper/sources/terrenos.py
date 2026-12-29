"""Terrenos: sitios, parcelas y terrenos en venta en la Región Metropolitana y la V Región.

Rutas revisadas el 29-dic-2026 (mismas tarjetas que la venta de viviendas):

- Yapo: /bienes-raices-venta-de-propiedades-lotes-y-terrenos/<region-metropolitana|valparaiso>
  (unos 4.000 y 2.540 avisos) y ...-fincas/<region> (parcelas con casa, unos 300 en la RM).
  `.card_spec` trae "5.000 m²"; si trae dos superficies, la primera es lo construido y la
  segunda el terreno.
- Chilepropiedades: /propiedades/venta/<terreno|parcela|sitio>/<region-metropolitana-de-santiago-rm |
  v-region-de-valparaiso>/<n> (unas 100 páginas de 10 por tipo y región). La tarjeta trae
  "Terreno: 5.000 m²" o "4 ha"; la ficha va a /ver-publicacion/venta/<comuna>/<tipo>/…, con
  tipo terreno, terreno-agricola, terreno-industrial, parcela o sitio.
- Portal Inmobiliario (/venta/terreno/…) queda para más adelante: ya se turna entre venta
  y arriendos V Región para no bloquear.

Tipo que se muestra: "parcela" (rural o de agrado), "sitio" (lote urbano) o "terreno" (el resto,
incluidos agrícolas e industriales).
"""
from __future__ import annotations

import re

from ..htmlparse import HTMLParser
from ..extract import norm
from ..normalize import parse_number
from .base import bedrooms_value
from .venta import ChilepropiedadesVenta, YapoVenta, rotar

TIPOS = ("sitio", "parcela", "terreno")


def tipo_terreno(texto: str, categoria: str = "") -> str:
    """Parcela, sitio o terreno, según la categoría del portal y el título."""
    t = norm(f"{categoria} {texto}")
    if "parcela" in t or "finca" in t or "agrado" in t:
        return "parcela"
    if "sitio" in t or re.search(r"\blotes?\b", t):
        return "sitio"
    return "terreno"


def superficie_m2(texto: str):
    """'5.000 m²' -> 5000; '4 ha' o '1,5 hectáreas' -> m²."""
    t = norm(texto)
    n = parse_number(t)
    if n is None:
        return None
    if re.search(r"\b(ha|has|hectareas?|hás?)\b", t):
        return n * 10_000
    return n


class YapoTerrenos(YapoVenta):
    detail_link_re = re.compile(r"yapo\.cl/bienes-raices-venta-de-propiedades-(?:lotes-y-terrenos|fincas)/[^/?#]+/\d{6,}$")
    max_pages = 210
    listing_budget_s = 60 * 60
    detail_budget_s = 15 * 60
    CATEGORIAS = ("lotes-y-terrenos", "fincas")

    def search_streams(self):
        streams = [f"/bienes-raices-venta-de-propiedades-{c}/{r}" for c in self.CATEGORIAS for r in self.REGIONES]
        for path in rotar(streams):
            yield self._pages(path)

    def parse_search(self, html, page_url):
        items = super(YapoVenta, self).parse_search(html, page_url)
        specs = {}
        for card in HTMLParser(html).css("a.item-card-link"):
            href = (card.attributes.get("href") or "").split("?")[0]
            specs[href.rsplit("/", 1)[-1]] = [s.text(strip=True).lower() for s in card.css(".card_spec")]
        for it in items:
            sup = []
            for t in specs.get(it.source_id, []):
                if "dormitorio" in t:
                    it.bedrooms = bedrooms_value(t)
                elif "baño" in t:
                    n = parse_number(t)
                    it.bathrooms = int(n) if n is not None else None
                elif "m²" in t or "m2" in t or " ha" in t:
                    sup.append(superficie_m2(t))
            sup = [s for s in sup if s]
            if sup:
                it.area_total_m2 = sup[-1]
                if len(sup) > 1 and 10 <= sup[0] < sup[-1]:   # "1 m²" construido es un relleno del aviso
                    it.area_useful_m2 = sup[0]
            cat = "fincas" if "-fincas/" in it.url else ""
            it.property_type = tipo_terreno(it.title, cat)
        return items


class ChilepropiedadesTerrenos(ChilepropiedadesVenta):
    detail_link_re = re.compile(
        r"chilepropiedades\.cl/ver-publicacion/venta/[^/]+/(?:terreno(?:-[a-z]+)?|parcela|sitio)/[^/]+/\d{5,}$")
    max_pages = 120
    listing_budget_s = 90 * 60
    REGIONES = ("region-metropolitana-de-santiago-rm", "v-region-de-valparaiso")
    _COMO_ARRIENDO = re.compile(
        r"chilepropiedades\.cl/ver-publicacion/arriendo-mensual/[^/]+/(?:terreno(?:-[a-z]+)?|parcela|sitio)/[^/]+/\d{5,}$")

    def search_streams(self):
        streams = [(t, r) for t in TIPOS for r in self.REGIONES]
        for tipo, reg in rotar(streams):
            path = f"/propiedades/venta/{tipo}/{reg}"
            yield (f"{self.base_url}{path}/{n}" for n in range(self.max_pages))

    def parse_search(self, html, page_url):
        # misma tarjeta que el arriendo: se lee con la ruta de arriendo y se devuelve a la de venta
        html_a = html.replace("/ver-publicacion/venta/", "/ver-publicacion/arriendo-mensual/")
        self.detail_link_re, original = self._COMO_ARRIENDO, self.detail_link_re
        try:
            items = super(ChilepropiedadesVenta, self).parse_search(html_a, page_url)
        finally:
            self.detail_link_re = original
        feats = {}
        for card in HTMLParser(html).css(".clp-list-search-card-layout"):
            a = card.css_first('a[href*="/ver-publicacion/"]')
            if not a:
                continue
            f = {norm(d.text(strip=True)).rstrip(":"): v.text(strip=True)
                 for d, v in zip(card.css(".clp-feature-description"), card.css(".clp-feature-value"))}
            h2 = card.css_first(".publication-title-list span")
            f["_titulo"] = h2.text(strip=True) if h2 else ""
            feats[(a.attributes.get("href") or "").rsplit("/", 1)[-1]] = f
        out = []
        for it in items:
            it.url = it.url.replace("/ver-publicacion/arriendo-mensual/", "/ver-publicacion/venta/")
            cat = it.url.split("/ver-publicacion/venta/")[1].split("/")[1]
            f = feats.get(it.source_id, {})
            it.area_total_m2 = superficie_m2(f.get("terreno", "")) if f.get("terreno") else None
            built = superficie_m2(f.get("superficie construida", "")) if f.get("superficie construida") else None
            it.area_useful_m2 = built if built and 10 <= built < (it.area_total_m2 or 1e12) else None
            titulo = f.get("_titulo", "")
            # "Casablanca, Melosilla" es comuna y dirección, no un título
            propio = titulo and not (it.comuna and norm(titulo).startswith(norm(it.comuna) + ","))
            it.property_type = tipo_terreno(titulo if propio else "", cat)
            if propio:
                it.title = titulo
            else:
                uso = {"terreno-agricola": " agrícola", "terreno-industrial": " industrial"}.get(cat, "")
                nombre = {"parcela": "Parcela", "sitio": "Sitio"}.get(it.property_type, "Terreno") + uso
                it.title = f"{nombre} en venta{', ' + it.address if it.address else ''}"
            out.append(it)
        return out


TERRENOS_SOURCES = {cls.name: cls for cls in (YapoTerrenos, ChilepropiedadesTerrenos)}
