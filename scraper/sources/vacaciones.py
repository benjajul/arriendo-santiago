"""Vacaciones: casas, departamentos y cabañas por noche o por temporada en el litoral central,
de Papudo a Pichilemu y Bucalemu (V Región y la costa de la VI).

Rutas revisadas el 29-dic-2026:

- Yapo: /bienes-raices-alquiler-vacaciones/<valparaiso|ohiggins> (474 y 49 avisos) y
  /bienes-raices-alquiler-casas-de-playa/<region> (unos 10). Mismas tarjetas que el arriendo:
  `.card_spec` con dormitorios, baños y m²; la descripción corta suele decir para cuántas
  personas y si el precio es por noche o por mes.
- Chilepropiedades: /propiedades/arriendo-diario/<departamento|casa>/v-region-de-valparaiso/<n>
  (unas 80 fichas; las cabañas están dentro de "casa"). En la VI Región no publica arriendo diario.

Airbnb y Booking quedan fuera: sus términos prohíben leer los avisos con programas.
"""
from __future__ import annotations

import re

from ..extract import norm
from ..htmlparse import HTMLParser
from ..normalize import COMUNAS_VI, parse_number
from .base import bedrooms_value
from .chilepropiedades import Chilepropiedades
from .yapo import Yapo

# Comunas del litoral central (las del interior, como Quilpué o Los Andes, no son de veraneo)
LITORAL = {"Papudo", "Zapallar", "Puchuncaví", "Quintero", "Concón", "Viña del Mar", "Valparaíso",
           "Casablanca", "Algarrobo", "El Quisco", "El Tabo", "Cartagena", "San Antonio", "Santo Domingo",
           *COMUNAS_VI}

_GUESTS = re.compile(r"(?:hasta|para|capacidad(?: de| maxima| para)?|max(?:imo)?\.?)?\s*(\d{1,2})\s*(?:personas|pax|huespedes|pasajeros)")
_MES = re.compile(r"\b(mensual(?:es)?|por mes|al mes|el mes|x mes|mes completo|temporada completa|"
                  r"(?:enero|febrero|marzo|diciembre) completo|quincena|por temporada)\b")
_SEMANA = re.compile(r"\b(por semana|semanal|la semana|x semana)\b")
_NOCHE = re.compile(r"\b(por noche|la noche|x noche|por dia|diario|diaria|el dia|x dia|noche)\b")
_MAR = re.compile(r"vista al mar|vista mar|frente al mar|frente a la playa|frente a playa|primera linea|vista a la playa|vista panoramica al mar")


def tipo_alojamiento(texto: str, base: str = "") -> str:
    t = norm(texto)
    if re.search(r"\bcabanas?\b", t):
        return "cabaña"
    if re.search(r"\b(depto|dpto|departamento|depa)s?\b", t):
        return "departamento"
    if re.search(r"\bcasas?\b", t):
        return "casa"
    return base or "casa"


def leer_texto(it, texto: str) -> None:
    """Capacidad, a qué corresponde el precio y vista al mar, según título y descripción."""
    t = norm(texto)
    if it.guests is None:
        ns = [int(n) for n in _GUESTS.findall(t) if 1 <= int(n) <= 30]
        it.guests = max(ns) if ns else None
    if it.price_period is None:
        mes, semana, noche = _MES.search(t), _SEMANA.search(t), _NOCHE.search(t)
        p = it.price or 0
        # el precio de la tarjeta suele ser por noche aunque el texto también dé el del mes
        if noche and p < 400_000:
            it.price_period = "noche"
        elif semana and not mes and p < 3_000_000:
            it.price_period = "semana"
        elif mes or p >= 400_000:
            it.price_period = "mes"
        else:
            it.price_period = "noche"
    if it.sea_view is None and _MAR.search(t):
        it.sea_view = True


class YapoVacaciones(Yapo):
    detail_link_re = re.compile(r"yapo\.cl/bienes-raices-alquiler-(?:vacaciones|casas-de-playa)/[^/?#]+/\d{6,}$")
    max_pages = 40
    max_details = 300
    detail_budget_s = 20 * 60
    STREAMS = [f"/bienes-raices-alquiler-{c}/{r}" for c in ("vacaciones", "casas-de-playa") for r in ("valparaiso", "ohiggins")]

    def search_streams(self):
        for path in self.STREAMS:
            def pages(path=path):
                yield self.base_url + path
                for n in range(2, self.max_pages + 1):
                    yield f"{self.base_url}{path}.{n}"
            yield pages()

    def parse_search(self, html, page_url):
        items = super().parse_search(html, page_url)
        specs = {}
        for card in HTMLParser(html).css("a.item-card-link"):
            href = (card.attributes.get("href") or "").split("?")[0]
            specs[href.rsplit("/", 1)[-1]] = [s.text(strip=True).lower() for s in card.css(".card_spec")]
        out = []
        for it in items:
            if it.comuna not in LITORAL:
                continue   # Lago Rapel, Olmué y otros del interior no son del litoral
            for t in specs.get(it.source_id, []):
                if "dormitorio" in t:
                    it.bedrooms = bedrooms_value(t)
                elif "baño" in t:
                    n = parse_number(t)
                    it.bathrooms = int(n) if n is not None else it.bathrooms
                elif "m²" in t or "m2" in t:
                    it.area_useful_m2 = parse_number(t)
            it.property_type = tipo_alojamiento(it.title, "casa" if "casas-de-playa" in it.url else "")
            leer_texto(it, f"{it.title} {it.description}")
            out.append(it)
        return out

    def parse_detail(self, html, item, extra_text=""):
        item = super().parse_detail(html, item, extra_text)
        leer_texto(item, f"{item.title} {item.description}")   # la ficha trae la descripción completa
        return item


class ChilepropiedadesVacaciones(Chilepropiedades):
    detail_link_re = re.compile(r"chilepropiedades\.cl/ver-publicacion/arriendo-diario/[^/]+/(?:departamento|casa)/[^/]+/\d{5,}$")
    max_pages = 15
    max_details = 120
    _COMO_ARRIENDO = re.compile(r"chilepropiedades\.cl/ver-publicacion/arriendo-mensual/[^/]+/(?:departamento|casa)/[^/]+/\d{5,}$")

    def search_streams(self):
        for tipo in ("departamento", "casa"):
            path = f"/propiedades/arriendo-diario/{tipo}/v-region-de-valparaiso"
            yield (f"{self.base_url}{path}/{n}" for n in range(self.max_pages))

    def parse_search(self, html, page_url):
        html_a = html.replace("/ver-publicacion/arriendo-diario/", "/ver-publicacion/arriendo-mensual/")
        self.detail_link_re, original = self._COMO_ARRIENDO, self.detail_link_re
        try:
            items = super().parse_search(html_a, page_url)
        finally:
            self.detail_link_re = original
        titulos = {}
        for card in HTMLParser(html).css(".clp-list-search-card-layout"):
            a = card.css_first('a[href*="/ver-publicacion/"]')
            h2 = card.css_first(".publication-title-list span")
            if a and h2:
                titulos[(a.attributes.get("href") or "").rsplit("/", 1)[-1]] = h2.text(strip=True)
        out = []
        for it in items:
            it.url = it.url.replace("/ver-publicacion/arriendo-mensual/", "/ver-publicacion/arriendo-diario/")
            if it.comuna not in LITORAL:
                continue
            cat = it.url.split("/ver-publicacion/arriendo-diario/")[1].split("/")[1]
            titulo = titulos.get(it.source_id, "")
            propio = titulo and not (it.comuna and norm(titulo).startswith(norm(it.comuna) + ","))
            it.property_type = tipo_alojamiento(titulo if propio else "", cat)
            it.title = titulo if propio else f"{it.property_type.capitalize()} por día{', ' + it.address if it.address else ''}"
            it.price_period = "noche"   # sección "arriendo diario"
            leer_texto(it, f"{it.title} {it.description}")
            out.append(it)
        return out


VACACIONES_SOURCES = {cls.name: cls for cls in (YapoVacaciones, ChilepropiedadesVacaciones)}
