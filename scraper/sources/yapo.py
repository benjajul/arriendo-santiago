"""Yapo.cl — Inmuebles > Arriendo > Departamentos > Región Metropolitana.

Revisado con el sitio real (dic. 2026):
- robots.txt permite todo salvo /captcha/, /ajax/ y similares.
- Listado: https://www.yapo.cl/bienes-raices-alquiler-apartamentos/region-metropolitana(.N)
  20 avisos por página (más de 12.000 en total), HTML renderizado en el servidor.
  Tarjeta `a.item-card-link` con `.card_price` ("$ 260.000"), `.card_commonExpenses`
  ("+ $ 100.000 Gastos comunes"), `.card_subtitle` ("Región Metropolitana, Independencia"),
  `.card_title`, `.card_description`.
- Aviso: /bienes-raices-alquiler-apartamentos/<slug>/<id>
  JSON-LD Product (precio, descripción, dirección en offers.availableAtOrFrom),
  ficha en pares <span>etiqueta</span><span>valor</span> ("dormitorios", "baños",
  "área construida", "estacionamiento"), y mapa en un iframe "Mapa de la propiedad"
  con q=lat,lon.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .. import extract
from ..models import Listing
from ..normalize import comuna_from_text, parse_price, to_clp
from .base import Source

PATH = "/bienes-raices-alquiler-apartamentos/region-metropolitana"


class Yapo(Source):
    name = "yapo"
    label = "Yapo"
    base_url = "https://www.yapo.cl"
    detail_link_re = re.compile(r"yapo\.cl/bienes-raices-alquiler-apartamentos/[^/?#]+/\d{6,}$")
    detail_budget_s = 45 * 60   # minutos de fichas por corrida (las siguientes completan el resto)
    max_pages = 650   # ~12.000 avisos / 20 por página

    def search_streams(self):
        def pages():
            yield self.base_url + PATH
            for n in range(2, self.max_pages + 1):
                yield f"{self.base_url}{PATH}.{n}"
        yield pages()

    def parse_search(self, html: str, page_url: str) -> list[Listing]:
        tree = HTMLParser(html)
        out, seen = [], set()
        for card in tree.css("a.item-card-link"):
            url = urljoin(page_url, card.attributes.get("href") or "").split("?")[0].split("#")[0]
            if not self.detail_link_re.search(url) or url in seen:
                continue
            seen.add(url)
            it = Listing(source=self.name, source_id=self.id_from_url(url), url=url, property_type="departamento")
            title = card.css_first(".card_title")
            it.title = title.text(strip=True) if title else ""
            price = card.css_first(".card_price")
            if price:
                it.price, it.currency = parse_price(price.text(strip=True))
            gc = card.css_first(".card_commonExpenses")
            if gc:
                p, _ = parse_price(gc.text(strip=True))
                it.common_expenses_clp = to_clp(p, "CLP") if p else None
            sub = card.css_first(".card_subtitle")
            if sub:
                it.comuna = comuna_from_text(sub.text(strip=True).split(",")[-1])
            desc = card.css_first(".card_description")
            if desc:
                it.description = desc.text(strip=True).capitalize()
            img = card.css_first("img")
            if img:
                src = img.attributes.get("src") or ""
                if src.startswith("http"):
                    it.images = [src]
            extract.enrich(it, f"{it.title} {it.description}")
            out.append(it)
        return out or super().parse_search(html, page_url)

    def spec_pairs(self, tree: HTMLParser) -> dict[str, str]:
        pairs = super().spec_pairs(tree)
        # <div><span>dormitorios</span><span>2</span></div>
        for div in tree.css("div"):
            spans = [c for c in div.iter() if c.tag == "span"]
            if len(spans) == 2 and len(list(div.iter())) == 2:
                k, v = spans[0].text(strip=True), spans[1].text(strip=True)
                if k and v and len(k) < 40:
                    pairs.setdefault(extract.norm(k), v)
        return pairs

    def parse_detail(self, html: str, item: Listing, extra_text: str = "") -> Listing:
        tree = HTMLParser(html)
        iframe = tree.css_first('iframe[title*="Mapa"]')
        if iframe and item.lat is None:
            m = re.search(r"[?&]q=(-3[2-4]\.\d+)(?:%2C|,)\s*(-7[0-1]\.\d+)", iframe.attributes.get("src") or "")
            if m:
                item.lat, item.lon, item.geo_source = float(m.group(1)), float(m.group(2)), "fuente"
        # la descripción de la tarjeta viene cortada: la de la ficha (JSON-LD) es la completa
        item.description = ""
        super().parse_detail(html, item, extra_text)
        if item.address and item.address.endswith(", Chile"):
            item.address = item.address[: -len(", Chile")]
        return item
