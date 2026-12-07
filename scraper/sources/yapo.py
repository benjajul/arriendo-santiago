"""Yapo.cl — Inmuebles > Arriendo > Departamentos > Región Metropolitana.

- Resultados: https://www.yapo.cl/bienes-raices-alquiler-apartamentos/region-metropolitana.N
  (N = número de página).
- Avisos: muchos son de operadores multifamily (Assetplan, Toledo Rent...) que
  también publican en Portal Inmobiliario: la huella (fingerprint) ayuda a
  detectarlos.

Yapo muestra precios en formato '$ 450,000' (coma de miles) y gastos comunes
como '+ $ 80,000 Gastos comunes'.

⚠️ Selectores a calibrar con HTML real (ver tests/fixtures/README.md). Mientras
tanto se usa el descubrimiento genérico de links + parser genérico de detalle.
"""
from __future__ import annotations

import json
import re

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Listing
from ..normalize import comuna_from_text, parse_price, to_clp
from .base import Source


class Yapo(Source):
    name = "yapo"
    base_url = "https://www.yapo.cl"
    path = "/bienes-raices-alquiler-apartamentos/region-metropolitana"
    # avisos: /bienes-raices-.../<slug>/<id> o terminan en un id numérico largo
    detail_link_re = re.compile(r"yapo\.cl/bienes-raices-[^?#]*?/[^/?#]*\d{6,}")
    max_pages = 40

    def search_urls(self):
        yield self.base_url + self.path
        for n in range(2, self.max_pages + 1):
            yield f"{self.base_url}{self.path}.{n}"

    def parse_search(self, html: str, page_url: str) -> list[Listing]:
        items = super().parse_search(html, page_url)
        # Si el sitio es Next.js, el listado completo suele venir en __NEXT_DATA__
        tree = HTMLParser(html)
        nd = tree.css_first("script#__NEXT_DATA__")
        if nd and not items:
            try:
                data = json.loads(nd.text())
            except json.JSONDecodeError:
                data = None
            for obj in self._walk(data or {}):
                if isinstance(obj, dict) and obj.get("url") and obj.get("id") and "bienes-raices" in str(obj.get("url")):
                    url = obj["url"] if str(obj["url"]).startswith("http") else self.base_url + obj["url"]
                    items.append(Listing(source=self.name, source_id=str(obj["id"]), url=url,
                                         title=str(obj.get("subject") or obj.get("title") or "")))
        return items

    def parse_detail(self, html: str, item: Listing) -> Listing:
        tree = HTMLParser(html)
        body = tree.body.text(separator=" ", strip=True) if tree.body else ""
        m = re.search(r"\+\s*\$\s*([\d.,]+)\s*gastos\s+comunes", body, re.I)
        if m and item.common_expenses_clp is None:
            p, _ = parse_price(m.group(1))
            item.common_expenses_clp = to_clp(p, "CLP")
        if item.price is None:
            m = re.search(r"(UF\s*[\d.,]+|\$\s*[\d.,]{5,})", body)
            if m:
                item.price, item.currency = parse_price(m.group(1))
        super().parse_detail(html, item)
        if not item.comuna:
            item.comuna = comuna_from_text(body[:3000])
        return item
