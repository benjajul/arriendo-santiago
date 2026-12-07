"""Clase base de una fuente + parser genérico de páginas de detalle.

Estrategia en dos pasos para cada portal:
  1. Páginas de resultados  -> lista de URLs de avisos (y datos parciales si los hay).
  2. Página de cada aviso   -> ficha completa.

El parser de detalle es genérico y se apoya, en este orden, en:
  a) JSON-LD (schema.org) y metadatos OpenGraph,
  b) tablas de "ficha técnica" (th/td, dt/dd, "Etiqueta: valor"),
  c) reglas sobre el texto libre (scraper.extract.enrich).
Cada fuente puede sobreescribir lo que necesite.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Iterable, Iterator, Optional
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .. import extract
from ..http import PoliteClient
from ..models import Listing
from ..normalize import comuna_from_text, parse_number, parse_price, to_clp

log = logging.getLogger(__name__)

# Etiquetas de ficha técnica -> campo del Listing (claves ya normalizadas con extract.norm)
SPEC_MAP = {
    "dormitorios": "bedrooms", "habitaciones": "bedrooms",
    "banos": "bathrooms",
    "superficie util": "area_useful_m2", "m2 utiles": "area_useful_m2", "superficie construida": "area_useful_m2",
    "superficie total": "area_total_m2", "m2 totales": "area_total_m2",
    "numero de piso de la unidad": "floor", "piso": "floor", "piso de la unidad": "floor",
    "estacionamientos": "parking",
    "bodegas": "storage", "bodega": "storage",
    "orientacion": "orientation",
    "admite mascotas": "pets_allowed", "mascotas": "pets_allowed", "acepta mascotas": "pets_allowed",
    "amoblado": "furnished", "amueblado": "furnished",
    "gastos comunes": "common_expenses_clp", "gasto comun": "common_expenses_clp",
    "terraza": "terrace", "balcon": "terrace",
    "calefaccion": "heating", "tipo de calefaccion": "heating",
    "conexion para lavarropas": "washer_connection", "conexion lavadora": "washer_connection",
    "logia": "washer_connection",
    "refrigerador": "fridge",
    "tipo de cocina": "kitchen_type", "cocina": "kitchen_type",
    "ascensor": "elevator", "piscina": "pool", "gimnasio": "gym",
    "tipo de inmueble": "property_type", "tipo de propiedad": "property_type",
}
INT_FIELDS = {"bedrooms", "bathrooms", "floor", "parking"}
FLOAT_FIELDS = {"area_useful_m2", "area_total_m2"}
BOOL_FIELDS = {"storage", "pets_allowed", "furnished", "terrace", "washer_connection",
               "fridge", "elevator", "pool", "gym"}

GEO_PATTERNS = [
    re.compile(r'"latitude"\s*:\s*"?(-3[2-4]\.\d+)"?\s*,\s*"longitude"\s*:\s*"?(-7[0-1]\.\d+)'),
    re.compile(r'"lat(?:itude)?"\s*:\s*"?(-3[2-4]\.\d+)"?\s*,\s*"(?:lng|lon|longitude)"\s*:\s*"?(-7[0-1]\.\d+)'),
    re.compile(r"center=(-3[2-4]\.\d+)(?:%2C|,)\s*(-7[0-1]\.\d+)"),
    re.compile(r"[?&]q=(-3[2-4]\.\d+)(?:%2C|,)\s*(-7[0-1]\.\d+)"),
]


def _bool_value(v: str) -> Optional[bool]:
    v = extract.norm(v)
    if v in {"si", "sí", "yes", "true", "1", "incluido", "incluye"} or v.startswith("si"):
        return True
    if v in {"no", "false", "0", "sin"} or v.startswith("no "):
        return False
    n = parse_number(v)
    if n is not None:
        return n > 0
    return True if v else None


class Source:
    name: str = "base"
    base_url: str = ""
    max_pages: int = 20          # páginas de resultados por corrida
    max_details: int = 600       # avisos con ficha completa por corrida
    detail_link_re: Optional[re.Pattern] = None

    def __init__(self, client: PoliteClient):
        self.client = client

    # ----------------------------------------------------- 1) resultados
    def search_urls(self) -> Iterable[str]:
        raise NotImplementedError

    def parse_search(self, html: str, page_url: str) -> list[Listing]:
        """Por defecto: toma todos los links que calzan con detail_link_re."""
        tree = HTMLParser(html)
        seen, out = set(), []
        for a in tree.css("a[href]"):
            href = urljoin(page_url, a.attributes.get("href") or "")
            href = href.split("#")[0]
            if self.detail_link_re and self.detail_link_re.search(href) and href not in seen:
                seen.add(href)
                out.append(Listing(source=self.name, source_id=self.id_from_url(href), url=href,
                                   title=a.text(strip=True)[:200]))
        return out

    def id_from_url(self, url: str) -> str:
        m = re.findall(r"\d{5,}", url)
        return m[-1] if m else url.rstrip("/").rsplit("/", 1)[-1]

    # ----------------------------------------------------- 2) detalle
    def parse_detail(self, html: str, item: Listing) -> Listing:
        tree = HTMLParser(html)
        self._from_jsonld(tree, item)
        self._from_meta(tree, item)
        specs = self.spec_pairs(tree)
        self._apply_specs(specs, item)
        if not item.description:
            item.description = self.description(tree)
        self._geo(html, item)
        text = " \n ".join([item.title or "", item.description or "",
                            " ; ".join(f"{k}: {v}" for k, v in specs.items())])
        extract.enrich(item, text)
        if not item.comuna:
            item.comuna = comuna_from_text(" ".join(filter(None, [item.address, item.title])))
        return item

    # helpers --------------------------------------------------------
    def description(self, tree: HTMLParser) -> str:
        for sel in ["[class*=description] p", "[class*=description]", "[itemprop=description]",
                    "meta[name=description]"]:
            node = tree.css_first(sel)
            if node:
                txt = node.attributes.get("content") if node.tag == "meta" else node.text(separator=" ", strip=True)
                if txt and len(txt) > 40:
                    return txt
        return ""

    def spec_pairs(self, tree: HTMLParser) -> dict[str, str]:
        pairs: dict[str, str] = {}
        for row in tree.css("tr"):
            th, td = row.css_first("th"), row.css_first("td")
            if th and td:
                pairs[extract.norm(th.text(strip=True))] = td.text(strip=True)
        for dl in tree.css("dl"):
            for dt, dd in zip(dl.css("dt"), dl.css("dd")):
                pairs[extract.norm(dt.text(strip=True))] = dd.text(strip=True)
        for li in tree.css("li"):
            t = li.text(separator=" ", strip=True)
            if 3 < len(t) < 80 and ":" in t:
                k, v = t.split(":", 1)
                pairs.setdefault(extract.norm(k.strip()), v.strip())
        return pairs

    def _apply_specs(self, specs: dict[str, str], item: Listing):
        for label, value in specs.items():
            field = SPEC_MAP.get(label.rstrip(":"))
            if not field or getattr(item, field) not in (None, "", []):
                continue
            if field in INT_FIELDS:
                n = parse_number(value)
                val = int(n) if n is not None else None
            elif field in FLOAT_FIELDS:
                val = parse_number(value)
            elif field in BOOL_FIELDS:
                val = _bool_value(value)
            elif field == "common_expenses_clp":
                p, cur = parse_price(value)
                val = to_clp(p, cur)
            else:
                val = value.strip().lower() or None
            setattr(item, field, val)

    def _from_meta(self, tree: HTMLParser, item: Listing):
        def meta(prop):
            n = tree.css_first(f'meta[property="{prop}"]') or tree.css_first(f'meta[name="{prop}"]')
            return n.attributes.get("content") if n else None
        if not item.title:
            item.title = meta("og:title") or (tree.css_first("h1").text(strip=True) if tree.css_first("h1") else "")
        if not item.images and meta("og:image"):
            item.images = [meta("og:image")]

    def _from_jsonld(self, tree: HTMLParser, item: Listing):
        for s in tree.css('script[type="application/ld+json"]'):
            try:
                data = json.loads(s.text())
            except (json.JSONDecodeError, TypeError):
                continue
            for obj in self._walk(data):
                if not isinstance(obj, dict):
                    continue
                if obj.get("name") and not item.title:
                    item.title = str(obj["name"])[:200]
                if obj.get("description") and not item.description:
                    item.description = str(obj["description"])
                offers = obj.get("offers")
                if isinstance(offers, dict) and item.price is None:
                    item.price = parse_number(offers.get("price"))
                    item.currency = "UF" if str(offers.get("priceCurrency", "")).upper() in {"CLF", "UF"} else "CLP"
                geo = obj.get("geo")
                if isinstance(geo, dict) and item.lat is None:
                    try:
                        item.lat, item.lon = float(geo["latitude"]), float(geo["longitude"])
                        item.geo_source = "fuente"
                    except (KeyError, ValueError, TypeError):
                        pass
                addr = obj.get("address")
                if isinstance(addr, dict) and not item.address:
                    item.address = ", ".join(filter(None, [addr.get("streetAddress"), addr.get("addressLocality")]))
                    item.comuna = item.comuna or comuna_from_text(item.address)
                if obj.get("numberOfRooms") and item.bedrooms is None:
                    item.bedrooms = int(parse_number(obj["numberOfRooms"]) or 0) or None
                fs = obj.get("floorSize")
                if isinstance(fs, dict) and item.area_useful_m2 is None:
                    item.area_useful_m2 = parse_number(fs.get("value"))
                if obj.get("image") and not item.images:
                    imgs = obj["image"]
                    item.images = imgs if isinstance(imgs, list) else [imgs]

    @staticmethod
    def _walk(data) -> Iterator:
        stack = [data]
        while stack:
            cur = stack.pop()
            yield cur
            if isinstance(cur, dict):
                stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
            elif isinstance(cur, list):
                stack.extend(cur)

    def _geo(self, html: str, item: Listing):
        if item.lat is not None:
            return
        for pat in GEO_PATTERNS:
            m = pat.search(html)
            if m:
                item.lat, item.lon = float(m.group(1)), float(m.group(2))
                item.geo_source = "fuente"
                return

    # ----------------------------------------------------- orquestación
    def _snapshot(self, kind: str, n: int, html: str):
        """Si SAVE_HTML_DIR está definido, guarda HTML crudo para calibrar selectores."""
        d = os.environ.get("SAVE_HTML_DIR")
        if d and n < 3:
            p = Path(d) / self.name
            p.mkdir(parents=True, exist_ok=True)
            (p / f"{kind}_{n}.html").write_text(html, encoding="utf-8")

    def run(self) -> list[Listing]:
        found: dict[str, Listing] = {}
        for i, url in enumerate(self.search_urls()):
            if i >= self.max_pages:
                break
            r = self.client.get(url)
            if r is not None:
                self._snapshot("search", i, r.text)
            if r is None:
                log.warning("[%s] sin respuesta en %s; detengo paginación", self.name, url)
                break
            items = self.parse_search(r.text, url)
            new = [it for it in items if it.key not in found]
            log.info("[%s] página %s: %s avisos (%s nuevos)", self.name, i + 1, len(items), len(new))
            if not new:
                break
            for it in new:
                found[it.key] = it

        out = []
        for j, item in enumerate(found.values()):
            if j >= self.max_details:
                out.append(self._finish(item))  # se guarda igual con los datos parciales
                continue
            r = self.client.get(item.url)
            if r is not None:
                self._snapshot("detail", j, r.text)
                try:
                    self.parse_detail(r.text, item)
                except Exception as e:  # noqa: BLE001
                    log.warning("[%s] error parseando %s: %s", self.name, item.url, e)
            out.append(self._finish(item))
        return out

    def _finish(self, item: Listing) -> Listing:
        if item.price_clp is None:
            item.price_clp = to_clp(item.price, item.currency)
        item.compute_fingerprint()
        return item
