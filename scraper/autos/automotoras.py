"""Sitios propios de automotoras y marcas.

La mayoría de las automotoras grandes (Kovacs, Salfa, Pompeyo, Ditec, Derco Usados,
Astara, Yusic...) publica su stock en Mercado Libre (tiendas oficiales), Chileautos
(páginas /automotoras/...) y Yapo, y eso ya se lee en sources.py. Aquí van las que
tienen además un sitio propio que se puede leer sin JavaScript y cuyo robots.txt lo
permite (revisado dic. 2026).

Para agregar una automotora basta sumar una entrada a AUTOS_DEALERS:
    name      identificador corto (va en los datos)
    label     nombre visible
    base      dominio
    start     páginas donde aparece el stock (opcional)
    sitemaps  sitemaps con las fichas (opcional; se leen los que robots.txt permite)
    detail    expresión regular de la URL de la ficha de un auto
    condition "nuevo" | "seminuevo" | "usado" | None (se deduce)
    catalog   True si son modelos 0 km de catálogo (precio "desde"), no autos puntuales
    seller    nombre del vendedor
La ficha se lee con el parser genérico (JSON-LD, JSON de la aplicación, tabla de
características y texto). Además se siguen los links a otras fichas que aparecen en
cada una, porque varios sitios no listan todo su stock en el sitemap.

Revisados y descartados por ahora:
- pompeyousados.cl: arma el listado con JavaScript (el HTML no trae autos). Su stock
  llega por Mercado Libre, Yapo y Chileautos.
- salfa.cl, yusic.cl: sus sitemaps solo tienen páginas y noticias; el stock está en
  Mercado Libre y Chileautos.
"""
from __future__ import annotations

import re

from .base import CarSource
from .sitemaps import crawl

AUTOS_DEALERS = [
    dict(name="autocorp", label="Autocorp Seminuevos", base="https://www.autocorp.cl",
         start=["https://www.autocorp.cl/vehicles"], sitemaps=["https://www.autocorp.cl/sitemap.xml"],
         detail=r"autocorp\.cl/vehicles/\d+", condition=None, seller="Autocorp Seminuevos"),
    dict(name="derco", label="Derco (0 km)", base="https://www.derco.cl",
         sitemaps=["https://www.derco.cl/sitemap-vehicles.xml"],
         detail=r"derco\.cl/auto/[\w-]+/[\w-]+/?$", condition="nuevo", catalog=True, seller="Derco"),
]

PRICE_RANGE = re.compile(r"\$\s*([\d.]{7,})\s*[–\-a]+\s*\$\s*([\d.]{7,})")


class DealerSite(CarSource):
    """Sitio de una automotora: listado inicial + sitemap + links entre fichas."""
    cfg: dict = {}
    max_pages = 1
    detail_budget_s = 20 * 60
    max_details = 1500

    def search_streams(self):
        for url in self.cfg.get("start", []):
            yield [url]

    def id_from_url(self, url):
        tail = url.rstrip("/").split("/")
        return "-".join(tail[-2:]) if self.cfg.get("catalog") else super().id_from_url(url)

    def run(self):
        found = {c.key: c for c in super().run()}
        queue = [u for u in crawl(self.client, self.cfg.get("sitemaps", []), max_sitemaps=5) if self.is_detail(u)]
        rounds = 0
        while rounds < 6:   # sigue los links a otras fichas, unas pocas vueltas
            rounds += 1
            queue += self.discovered
            self.discovered = []
            batch = {}
            for u in queue:
                c = self.new_car(u)
                if c.key not in found:
                    batch[c.key] = c
            if not batch:
                break
            self.read_details(batch)
            for k, c in batch.items():
                if c.detail_fetched:
                    found[k] = self.finish(c)
            queue = []
        return [c for c in found.values() if c.detail_fetched or c.price is not None]

    def __init__(self, client, known=None):
        super().__init__(client, known=set())   # sitios chicos: siempre se lee la ficha (precio y stock cambian)
        self.discovered: list[str] = []

    def parse_detail(self, html, car):
        from urllib.parse import urljoin
        from ..htmlparse import HTMLParser
        for a in HTMLParser(html).css("a[href]"):
            u = urljoin(car.url, a.attributes.get("href") or "")
            if self.is_detail(u) and self.normalize_url(u) != car.url:
                self.discovered.append(self.normalize_url(u))
        car = super().parse_detail(html, car)
        if self.cfg.get("catalog"):
            text = f"{car.description} {html[:20000]}"
            m = PRICE_RANGE.search(text)
            if m:
                lo, hi = (int(re.sub(r"\D", "", g)) for g in m.groups())
                car.price, car.currency = float(min(lo, hi)), "CLP"
                car.price_max_clp = max(lo, hi)
        return car

    def finish(self, car):
        car.seller = car.seller or self.cfg.get("seller")
        car.seller_type = "automotora"
        if self.cfg.get("condition"):
            car.condition = self.cfg["condition"]
        if self.cfg.get("catalog"):
            car.catalog = True
            car.km = 0
            car.year = None   # el catálogo no dice el año del modelo
        return super().finish(car)


def make(cfg: dict) -> type:
    return type(f"Dealer_{cfg['name']}", (DealerSite,), {
        "name": cfg["name"], "label": cfg["label"], "base_url": cfg["base"], "cfg": cfg,
        "detail_link_re": re.compile(cfg["detail"]),
    })


AUTOMOTORAS = [make(c) for c in AUTOS_DEALERS]
