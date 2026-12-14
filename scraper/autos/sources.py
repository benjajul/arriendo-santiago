"""Portales de autos que se leen.

Criterio (el mismo de arriendos): solo portales cuyo robots.txt permite a un robot
genérico leer los avisos, respetando su Crawl-delay, y siempre guardando el link
original del aviso.

Incluidos
- Yapo (autos usados, particulares y automotoras). robots.txt abierto.
  Bloquea a los servidores de GitHub -> se lee desde tu computador.
- Mercado Libre Autos (nuevos, usados, automotoras). robots.txt permite los
  listados con paginación `_Desde_` y las fichas `_JM`; no se usan filtros
  bloqueados. Muestra hasta ~2.000 avisos por búsqueda, así que se busca marca
  por marca. Igual que Portal Inmobiliario, conviene correrlo desde tu computador.
- Chileautos (el portal más grande, ~90.000 avisos). Su buscador está bloqueado
  para robots; se usa el sitemap de avisos que publica en su robots.txt, y cada
  URL se revisa contra robots.txt antes de pedirla.

Además, los sitios propios de automotoras y marcas (scraper/autos/automotoras.py).

Descartados
- Kavak: su robots.txt bloquea a todo robot que se presente como "mozilla/5",
  que es como empieza nuestro User-Agent. Ante la duda, no se lee.
- Autosusados.cl: robots.txt abierto, pero hoy no muestra stock (0 avisos).
- Autocosmos y Economicos (El Mercurio): su robots.txt bloquea expresamente a
  los asistentes de IA y exige 20 s entre páginas; no se leen.
- Facebook Marketplace: sus términos prohíben la lectura automática.
"""
from __future__ import annotations

import re

from ..extract import norm
from . import extract as ax
from .base import CarSource, price_from_text
from ..sources.base import img_url
from .extract import BRANDS
from .sitemaps import crawl


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(text)).strip("-")


class YapoAutos(CarSource):
    name = "yapo"
    label = "Yapo"
    base_url = "https://www.yapo.cl"
    detail_link_re = re.compile(r"yapo\.cl/(?:autos|camionetas|vehiculos|motos)[\w-]*/[^/?#]+/\d{5,}")
    max_pages = 1800           # ~35.000 avisos, 20 por página (revisado dic. 2026)
    detail_budget_s = 45 * 60
    condition_default = "usado"

    SECTIONS = ["autos-usados", "autos-nuevos"]   # Yapo agregó una sección de autos nuevos en 2024

    def search_streams(self):
        def dotted(section):
            yield f"{self.base_url}/{section}"
            for n in range(2, self.max_pages + 1):
                yield f"{self.base_url}/{section}.{n}"
        for section in self.SECTIONS:
            yield dotted(section)

    def parse_card(self, box, a, car):
        """Tarjeta de Yapo: a.item-card-link > .card_companyName, .card_price, .card_subtitle
        ("Región Metropolitana, Providencia"), .card_spec (año, km, transmisión), .card_title, .card_description."""
        card = a if a.css_first(".card_title") else box
        get = lambda sel: (card.css_first(sel).text(separator=" ", strip=True) if card.css_first(sel) else "")
        car.title = re.sub(r"\s+", " ", car.title if car.title and len(car.title) < 120 else get(".card_title"))
        company = get(".card_companyName")
        if company:
            car.seller, car.seller_type = company[:60], "automotora"
        if car.price is None:
            car.price, car.currency = price_from_text(get(".card_price"))
        loc = get(".card_subtitle")
        if loc:
            parts = [x.strip() for x in loc.split(",")]
            car.region = car.region or parts[0]
            car.city = car.city or (parts[1] if len(parts) > 1 else None)
        specs = " | ".join(x.text(strip=True) for x in card.css(".card_spec"))
        if not car.images:
            src = img_url(card.css_first("img"))
            car.images = [src] if src else []
        ax.enrich(car, f"{car.title} | {specs} | {get('.card_description')}")
        if not car.title:   # estructura distinta: lectura genérica
            super().parse_card(box, a, car)

    def finish(self, car):
        if "/autos-nuevos/" in car.url and car.condition is None:
            car.condition = "nuevo"
        return super().finish(car)

    def id_from_url(self, url):
        m = re.search(r"/(\d{5,})(?:[/?#]|$)", url)
        return m.group(1) if m else super().id_from_url(url)


class MercadoLibreAutos(CarSource):
    name = "mercadolibre"
    label = "Mercado Libre"
    base_url = "https://autos.mercadolibre.cl"
    detail_link_re = re.compile(r"(?:auto|articulo|autos)\.mercadolibre\.cl/MLC-?\d+")
    max_pages = 42             # el portal no muestra más allá de ~2.000 avisos por búsqueda
    detail_budget_s = 40 * 60
    PAGE = 48

    def search_streams(self):
        for brand in BRANDS:
            yield self._pages(f"/{slug(brand)}/")
        # Tiendas oficiales (automotoras como Kovacs, Salfa, Pompeyo, Ditec...): su stock
        # completo, que en la búsqueda por marca queda cortado en ~2.000 avisos.
        for brand in BRANDS:
            yield self._pages(f"/{slug(brand)}/_Tienda_all")

    def _pages(self, path):
        yield self.base_url + path
        for k in range(1, self.max_pages):
            yield f"{self.base_url}{path}_Desde_{k * self.PAGE + 1}"

    def id_from_url(self, url):
        m = re.search(r"MLC-?(\d+)", url)
        return f"MLC{m.group(1)}" if m else super().id_from_url(url)

    def _pages(self, path):
        base = path.split("_Tienda_")[0]
        tienda = path[len(base):]
        yield self.base_url + path
        for k in range(1, self.max_pages):
            yield f"{self.base_url}{base}_Desde_{k * self.PAGE + 1}{tienda and '_' + tienda.lstrip('_')}"

    def parse_search(self, html, page_url):
        cars = super().parse_search(html, page_url)
        from ..htmlparse import HTMLParser
        sellers = {}
        for card in HTMLParser(html).css("li.ui-search-layout__item, .poly-card"):
            a = card.css_first("a.poly-component__title") or card.css_first("a[href*='MLC']")
            sel = card.css_first(".poly-component__seller")
            if a and sel and sel.text(strip=True):
                sellers[self.normalize_url(a.attributes.get("href") or "")] = sel.text(strip=True)
        for c in cars:
            if c.condition is None and "0 km" in (c.title or "").lower():
                c.condition = "nuevo"
            if c.url in sellers:
                c.seller = sellers[c.url][:60]
                c.seller_type = "automotora"   # en Mercado Libre el nombre solo aparece en tiendas y automotoras
            elif "_Tienda_" in page_url:
                c.seller_type = "automotora"
        return cars


class Chileautos(CarSource):
    name = "chileautos"
    label = "Chileautos"
    base_url = "https://www.chileautos.cl"
    detail_link_re = re.compile(r"chileautos\.cl/vehiculos/detalles/[^?#\s]+")
    # Índice de páginas de listado permitidas (marca, tipo, región, vendedor...; ~5.500, dic. 2026).
    # La paginación usa parámetros que robots.txt bloquea, así que de cada una se lee la
    # primera página (~23 autos en JSON-LD) y se recorren de la más específica a la más general.
    SITEMAPS = ["https://www.chileautos.cl/sitemaps/chileautos/stock-listings.xml"]
    max_pages = 1              # cada página del sitemap es una búsqueda aparte
    max_listing_pages = 1500
    detail_budget_s = 60 * 60

    def normalize_url(self, url):
        return url.split("#")[0].split("?")[0].rstrip("/") + "/"

    def id_from_url(self, url):
        m = re.search(r"/(CL-[A-Z]+-\d+|[A-Z]{2}-[A-Z]+-\d+)", url, re.I)
        return m.group(1).upper() if m else super().id_from_url(url)

    def search_streams(self):
        self.sitemap_details = []
        pages = []
        for url in crawl(self.client, self.SITEMAPS):
            if self.is_detail(url):
                self.sitemap_details.append(url)   # fichas sueltas: se leen en el paso 2
            elif "/vehiculos/" in url:
                pages.append(url)
        pages.sort(key=lambda u: -u.rstrip("/").count("/"))
        for url in pages[: self.max_listing_pages]:
            yield [url]

    def finish(self, car):
        # las fotos de Chileautos dicen quién publica: .../cars/dealer/... o .../cars/private/...
        img = car.images[0] if car.images else ""
        if car.seller_type is None and "/cars/dealer/" in img:
            car.seller_type = "automotora"
        elif car.seller_type is None and "/private/" in img:
            car.seller_type = "particular"
        if car.year is None:
            car.year = ax.year(car.title[:5])   # "2021 BMW 220 2.0 AUT"
        return super().finish(car)

    def run(self):
        cars = {c.key: c for c in super().run()}
        extra = [self.new_car(u) for u in getattr(self, "sitemap_details", [])]
        extra = {c.key: c for c in extra if c.key not in cars}
        if extra:
            self.read_details(extra)
            cars.update({k: self.finish(c) for k, c in extra.items() if c.detail_fetched})
        return list(cars.values())


class Kavak(CarSource):
    name = "kavak"
    label = "Kavak"
    base_url = "https://www.kavak.com"
    detail_link_re = re.compile(r"kavak\.com/cl/(?:usados?|seminuevos?|venta|compra-de-autos)/[^?#\s\"']*\d{4,}")
    max_pages = 60
    detail_budget_s = 25 * 60   # con 20 s entre páginas son ~75 fichas por corrida
    condition_default = "seminuevo"

    def search_streams(self):
        def listing():
            yield f"{self.base_url}/cl/seminuevos"
            for n in range(2, self.max_pages + 1):
                yield f"{self.base_url}/cl/seminuevos?page={n}"
        yield listing()
        roots = [s for s in self.client.robots(self.base_url).sitemaps if "/cl" in s.lower() or "-cl" in s.lower()]
        urls = list(crawl(self.client, roots, keep_sitemap=lambda u: "/cl" in u.lower() or "-cl" in u.lower(), max_sitemaps=8))
        self.sitemap_details = [u for u in urls if self.is_detail(u)]

    def run(self):
        cars = {c.key: c for c in super().run()}
        extra = {c.key: c for c in (self.new_car(u) for u in getattr(self, "sitemap_details", [])) if c.key not in cars}
        if extra:
            self.read_details(extra)
            cars.update({k: self.finish(c) for k, c in extra.items() if c.detail_fetched})
        return list(cars.values())


from .automotoras import AUTOMOTORAS  # noqa: E402  (sitios propios de automotoras y marcas)

SOURCES = {cls.name: cls for cls in (YapoAutos, MercadoLibreAutos, Chileautos, *AUTOMOTORAS)}
LABELS = {k: v.label for k, v in SOURCES.items()}
