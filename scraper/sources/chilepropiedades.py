"""Chilepropiedades.cl — Arriendo mensual > Departamento > Región Metropolitana.

Revisado con el sitio real (dic. 2026):
- robots.txt permite los listados y las fichas, y pide `Crawl-delay: 2`
  (el cliente lo respeta). No se tocan /contactar/ ni "revelar-datos-contacto".
- Listado: /propiedades/arriendo-mensual/departamento/region-metropolitana-de-santiago-rm/<n>
  con n = 0, 1, 2... (10 avisos por página, ~5.700 en total).
- Aviso: /ver-publicacion/arriendo-mensual/<comuna>/departamento/<slug>/<id>
  JSON-LD RealEstateListing muy completo: precio, dirección, superficie y una
  lista PropertyValue (Dormitorios, Baños, Gastos comunes...). Coordenadas en
  `publicationLocation = [lat, lon]`.
"""
from __future__ import annotations

import re

from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .. import extract
from ..models import Listing
from ..normalize import comuna_from_text, parse_price
from .base import Source

PATH = "/propiedades/arriendo-mensual/departamento/region-metropolitana-de-santiago-rm"


class Chilepropiedades(Source):
    name = "chilepropiedades"
    label = "Chilepropiedades"
    base_url = "https://chilepropiedades.cl"
    detail_link_re = re.compile(r"chilepropiedades\.cl/ver-publicacion/arriendo-mensual/[^/]+/departamento/[^/]+/\d{5,}$")
    detail_budget_s = 40 * 60   # minutos de fichas por corrida (las siguientes completan el resto)
    max_pages = 600
    max_details = 900   # con crawl-delay, las fichas se completan en varias semanas

    def search_streams(self):
        yield (f"{self.base_url}{PATH}/{n}" for n in range(self.max_pages))

    def parse_search(self, html: str, page_url: str) -> list[Listing]:
        """Tarjeta `.clp-list-search-card-layout`: precio, "Comuna, Dirección" y
        pares `.clp-feature-description` / `.clp-feature-value`."""
        tree = HTMLParser(html)
        out, seen = [], set()
        for card in tree.css(".clp-list-search-card-layout"):
            url = None
            for a in card.css('a[href*="/ver-publicacion/"]'):
                u = urljoin(page_url, a.attributes.get("href") or "").split("?")[0].split("#")[0]
                if self.detail_link_re.search(u):
                    url = u
                    break
            if not url or url in seen:
                continue
            seen.add(url)
            it = Listing(source=self.name, source_id=self.id_from_url(url), url=url, property_type="departamento")
            comuna_slug = url.split("/arriendo-mensual/")[1].split("/")[0]
            it.comuna = comuna_from_text(comuna_slug.replace("-", " "))
            price = card.css_first(".clp-value-container")
            if price:
                it.price, it.currency = parse_price(price.parent.text(separator=" ", strip=True))
            for a in card.css('a[href*="/ver-publicacion/"] span'):
                t = a.text(strip=True)
                if "," in t and not t.startswith(("$", "UF")):
                    it.address = t.split(",", 1)[1].strip()
                    it.comuna = comuna_from_text(t.split(",")[0]) or it.comuna
                    break
            specs = {}
            for d, v in zip(card.css(".clp-feature-description"), card.css(".clp-feature-value")):
                specs[extract.norm(d.text(strip=True)).rstrip(":")] = v.text(strip=True)
            specs.pop("terreno", None)  # en deptos "terreno" no es la superficie útil
            self._apply_specs(specs, it)
            summary = card.css_first(".clp-publication-summary")
            it.description = summary.text(strip=True).capitalize() if summary else ""
            it.title = f"Departamento en arriendo{', ' + it.address if it.address else ''}"
            img = card.css_first("img")
            if img and (img.attributes.get("src") or "").startswith("http"):
                it.images = [img.attributes["src"]]
            extract.enrich(it, it.description)
            out.append(it)
        return out or super().parse_search(html, page_url)

    def parse_detail(self, html: str, item, extra_text: str = ""):
        tree = HTMLParser(html)
        main = tree.css_first(".clp-publication-detail-main")
        text = main.text(separator=" ", strip=True) if main else ""
        item.title = ""        # el JSON-LD trae el título real del aviso
        item.description = ""  # y la descripción completa
        return super().parse_detail(html, item, extra_text=text[:4000])
