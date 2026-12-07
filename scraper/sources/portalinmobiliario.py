"""Portal Inmobiliario (plataforma Mercado Libre).

- Resultados: https://www.portalinmobiliario.com/arriendo/departamento/metropolitana
  paginación estilo ML: ``_Desde_49``, ``_Desde_97`` ... (48 por página).
- Aviso: https://www.portalinmobiliario.com/MLC-123456789-titulo-_JM
  ficha técnica en tablas ``andes-table`` (th/td), descripción en
  ``.ui-pdp-description__content``, mapa con ``center=lat,lon``.

Nota: la API pública de Mercado Libre (/sites/MLC/search) exige token OAuth
desde 2025, por eso se lee el HTML público.

⚠️ Selectores a calibrar con HTML real (ver tests/fixtures/README.md).
"""
from __future__ import annotations

import re

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Listing
from ..normalize import comuna_from_text, parse_number
from .base import Source

PAGE_SIZE = 48


class PortalInmobiliario(Source):
    name = "portalinmobiliario"
    base_url = "https://www.portalinmobiliario.com"
    detail_link_re = re.compile(r"portalinmobiliario\.com/MLC-?\d+")
    # Puedes agregar más búsquedas (casas, comunas específicas) a esta lista.
    searches = ["/arriendo/departamento/metropolitana"]
    max_pages = 40

    def search_urls(self):
        for path in self.searches:
            yield self.base_url + path
            for k in range(1, self.max_pages):
                yield f"{self.base_url}{path}/_Desde_{k * PAGE_SIZE + 1}_NoIndex_True"

    def id_from_url(self, url: str) -> str:
        m = re.search(r"MLC-?(\d+)", url)
        return f"MLC{m.group(1)}" if m else super().id_from_url(url)

    def parse_search(self, html: str, page_url: str) -> list[Listing]:
        tree = HTMLParser(html)
        out = []
        cards = tree.css("li.ui-search-layout__item") or tree.css("div.poly-card")
        for card in cards:
            a = card.css_first("a.poly-component__title") or card.css_first("a[href*='MLC']")
            if not a:
                continue
            url = (a.attributes.get("href") or "").split("#")[0].split("?")[0]
            if not self.detail_link_re.search(url):
                continue
            it = Listing(source=self.name, source_id=self.id_from_url(url), url=url,
                         title=a.text(strip=True))
            sym = card.css_first(".andes-money-amount__currency-symbol")
            frac = card.css_first(".andes-money-amount__fraction")
            if frac:
                cents = card.css_first(".andes-money-amount__cents")
                raw = frac.text(strip=True) + ("," + cents.text(strip=True) if cents else "")
                it.price = parse_number(raw)
                it.currency = "UF" if sym and "UF" in sym.text() else "CLP"
            for li in card.css(".poly-attributes_list__item, .poly-attributes-list__item"):
                t = li.text(strip=True).lower()
                n = parse_number(t)
                if n is None:
                    continue
                if "dormitorio" in t:
                    it.bedrooms = int(n)
                elif "baño" in t:
                    it.bathrooms = int(n)
                elif "m²" in t or "m2" in t:
                    it.area_useful_m2 = n
            loc = card.css_first(".poly-component__location")
            if loc:
                it.address = loc.text(strip=True)
                it.comuna = comuna_from_text(it.address.split(",")[-1]) or comuna_from_text(it.address)
            seller = card.css_first(".poly-component__seller")
            if seller:
                it.publisher = seller.text(strip=True)
            img = card.css_first("img")
            if img:
                src = img.attributes.get("data-src") or img.attributes.get("src")
                if src and src.startswith("http"):
                    it.images = [src]
            out.append(it)
        return out or super().parse_search(html, page_url)

    def description(self, tree: HTMLParser) -> str:
        node = tree.css_first(".ui-pdp-description__content")
        return node.text(separator=" ", strip=True) if node else super().description(tree)

    def parse_detail(self, html: str, item: Listing) -> Listing:
        tree = HTMLParser(html)
        loc = tree.css_first(".ui-vip-location__subtitle p, .ui-pdp-media__title")
        if loc and not item.address:
            item.address = loc.text(strip=True)
        # Atributos destacados con ícono (ej. "Terraza", "Logia", "Calefacción central")
        highlights = [n.text(strip=True) for n in tree.css(".ui-vpp-highlighted-specs__key-value__labels, .ui-pdp-highlighted-specs-res__icon-label")]
        if highlights:
            item.description = (self.description(tree) + " \n " + " ; ".join(highlights)).strip()
        return super().parse_detail(html, item)
