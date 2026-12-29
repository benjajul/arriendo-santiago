"""Portal Inmobiliario (plataforma Mercado Libre).

Revisado con el sitio real (dic. 2026):
- robots.txt permite los listados (/arriendo/...), la paginación (`_Desde_`) y
  las fichas que terminan en `_JM`. No se usan filtros bloqueados (_PriceRange_,
  _OrderId_, _NoIndex_...).
- Listado: 48 tarjetas `li.ui-search-layout__item` por página, máximo 42 páginas
  (~2.000 avisos) por búsqueda. Como la RM tiene más de 17.000 avisos, se busca
  comuna por comuna: /arriendo/departamento/<comuna>-metropolitana
- Tarjeta: título y link en `a.poly-component__title`, precio en
  `.andes-money-amount__fraction` (+ `__cents`, símbolo "$" o "UF"),
  atributos en `.poly-attributes_list__item` ("2 dormitorios", "1 a 2 baños",
  "71 - 88 m² útiles"), ubicación en `.poly-component__location`
  ("calle, comuna, barrio, comuna"). Los edificios multifamily dicen "Desde"
  y "N unidades disponibles".
- Ficha: tabla de características (th/td) muy completa, JSON-LD Product con
  precio, coordenadas en `"latitude":"-33.4","longitude":"-70.6"` y en el mapa.

La API pública de Mercado Libre exige token OAuth desde 2025: se lee el HTML público.
"""
from __future__ import annotations

import re

from ..htmlparse import HTMLParser

from ..extract import norm
from ..models import Listing
from ..normalize import COMUNAS_RM, comuna_from_text, parse_number
from .base import Source, img_url, bedrooms_value

PAGE_SIZE = 48
MAX_PAGES = 42  # el portal no muestra más allá de la página 42

# Comunas del Gran Santiago donde hay oferta de departamentos (las rurales casi no tienen)
COMUNAS = [c for c in COMUNAS_RM if c not in {
    "Alhué", "María Pinto", "San Pedro", "Pirque", "Tiltil", "Curacaví", "Isla de Maipo",
    "El Monte", "Calera de Tango", "San José de Maipo", "Paine", "Melipilla"}]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(name)).strip("-")


class PortalInmobiliario(Source):
    name = "portalinmobiliario"
    label = "Portal Inmobiliario"
    base_url = "https://www.portalinmobiliario.com"
    detail_link_re = re.compile(r"portalinmobiliario\.com/MLC-?\d+")
    detail_budget_s = 70 * 60   # minutos de fichas por corrida (las siguientes completan el resto)
    # Desde dic-2026 bloquea si se le pide rápido (5.060 avisos en vez de 14.000 el 27-dic):
    # entre página y página se esperan 6 a 11 segundos.
    pacing = (6.0, 11.0)
    max_pages = MAX_PAGES

    def search_streams(self):
        for comuna in COMUNAS:
            path = f"/arriendo/departamento/{slug(comuna)}-metropolitana"
            yield self._pages(path)

    def _pages(self, path: str):
        yield self.base_url + path
        for k in range(1, MAX_PAGES):
            yield f"{self.base_url}{path}/_Desde_{k * PAGE_SIZE + 1}"

    def id_from_url(self, url: str) -> str:
        m = re.search(r"MLC-?(\d+)", url)
        return f"MLC{m.group(1)}" if m else super().id_from_url(url)

    def parse_search(self, html: str, page_url: str) -> list[Listing]:
        tree = HTMLParser(html)
        out = []
        for card in tree.css("li.ui-search-layout__item"):
            a = card.css_first("a.poly-component__title") or card.css_first("a[href*='MLC']")
            if not a:
                continue
            url = (a.attributes.get("href") or "").split("#")[0].split("?")[0]
            if not self.detail_link_re.search(url):
                continue
            url = url.replace("://portalinmobiliario.com", "://www.portalinmobiliario.com")
            it = Listing(source=self.name, source_id=self.id_from_url(url), url=url,
                         title=a.text(strip=True), property_type="departamento")
            frac = card.css_first(".andes-money-amount__fraction")
            if frac:
                cents = card.css_first(".andes-money-amount__cents")
                raw = frac.text(strip=True) + ("," + cents.text(strip=True) if cents else "")
                it.price = parse_number(raw)
                sym = card.css_first(".andes-money-amount__currency-symbol")
                it.currency = "UF" if sym and "UF" in sym.text() else "CLP"
            for li in card.css(".poly-attributes_list__item"):
                t = li.text(strip=True).lower()
                if "dormitorio" in t:
                    it.bedrooms = bedrooms_value(t)
                elif "baño" in t:
                    n = parse_number(t)
                    it.bathrooms = int(n) if n is not None else None
                elif "m²" in t or "m2" in t:
                    it.area_useful_m2 = parse_number(t)
            loc = card.css_first(".poly-component__location")
            if loc:
                it.address = loc.text(strip=True)
                parts = [p.strip() for p in it.address.split(",")]
                it.comuna = comuna_from_text(parts[-1]) or comuna_from_text(it.address)
                it.address = parts[0] if len(parts) > 1 else it.address
            units = card.css_first(".poly-component__available-units")
            if units:
                n = parse_number(units.text())
                it.project_units = int(n) if n else None
            seller = card.css_first(".poly-component__seller")
            if seller:
                it.publisher = seller.text(strip=True) or None
            src = img_url(card.css_first("img.poly-component__picture") or card.css_first("img"))
            if src:
                it.images = [src]
            out.append(it)
        return out

    def description(self, tree: HTMLParser) -> str:
        node = tree.css_first(".ui-pdp-description__content")
        return node.text(separator=" ", strip=True) if node else super().description(tree)

    def parse_detail(self, html: str, item: Listing, extra_text: str = "") -> Listing:
        tree = HTMLParser(html)
        if not item.description:
            item.description = self.description(tree)
        seller = tree.css_first(".ui-vip-profile-info__info-link h3, .ui-pdp-seller__header__title")
        if seller and not item.publisher:
            item.publisher = seller.text(strip=True) or None
        return super().parse_detail(html, item, extra_text)
