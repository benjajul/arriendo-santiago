"""Clase base de una fuente + parser genérico de páginas de detalle.

Estrategia en dos pasos para cada portal:
  1. Páginas de resultados  -> todos los avisos con los datos de su tarjeta
     (precio, dormitorios, comuna, foto y, sobre todo, el link original).
  2. Página de cada aviso   -> ficha completa (coordenadas, equipamiento...).
     Solo para avisos que no tienen ficha de una corrida anterior, dentro de
     un tiempo máximo por corrida. Así la primera corrida llena una parte y las
     siguientes completan el resto sin recargar los portales.

El parser de detalle es genérico y se apoya, en este orden, en:
  a) JSON-LD (schema.org) y metadatos OpenGraph,
  b) tablas de "ficha técnica" (th/td, dt/dd, "Etiqueta: valor", PropertyValue),
  c) reglas sobre el texto libre (scraper.extract.enrich).
Cada fuente puede sobreescribir lo que necesite.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Iterable, Iterator, Optional
from urllib.parse import urljoin

from ..htmlparse import HTMLParser

from .. import extract
from ..http import PoliteClient
from ..models import Listing
from ..normalize import comuna_from_text, parse_number, parse_price, to_clp

log = logging.getLogger(__name__)

# Etiquetas de ficha técnica -> campo del Listing (claves normalizadas con extract.norm)
SPEC_MAP = {
    "dormitorios": "bedrooms", "habitaciones": "bedrooms",
    "banos": "bathrooms",
    "superficie util": "area_useful_m2", "m2 utiles": "area_useful_m2",
    "superficie construida": "area_useful_m2", "area construida": "area_useful_m2",
    "superficie total": "area_total_m2", "m2 totales": "area_total_m2",
    "numero de piso de la unidad": "floor", "piso": "floor", "piso de la unidad": "floor",
    "estacionamientos": "parking", "estacionamiento": "parking",
    "bodegas": "storage", "bodega": "storage",
    "orientacion": "orientation",
    "admite mascotas": "pets_allowed", "mascotas": "pets_allowed", "acepta mascotas": "pets_allowed",
    "amoblado": "furnished", "amueblado": "furnished",
    "gastos comunes": "common_expenses_clp", "gasto comun": "common_expenses_clp",
    "terraza": "terrace", "balcon": "terrace", "superficie de terraza": "terrace",
    "calefaccion": "heating", "tipo de calefaccion": "heating",
    "con conexion para lavarropas": "washer_connection", "conexion para lavarropas": "washer_connection",
    "conexion lavadora": "washer_connection", "con logia": "washer_connection", "logia": "washer_connection",
    "refrigerador": "fridge",
    "tipo de cocina": "kitchen_type",
    "ascensor": "elevator", "piscina": "pool", "gimnasio": "gym",
    "conserjeria": "concierge", "quincho": "bbq", "con quincho": "bbq", "lavanderia": "laundry",
    "tipo de inmueble": "property_type", "tipo de propiedad": "property_type",
}
INT_FIELDS = {"bedrooms", "bathrooms", "floor", "parking"}
FLOAT_FIELDS = {"area_useful_m2", "area_total_m2"}
BOOL_FIELDS = {"storage", "pets_allowed", "furnished", "terrace", "washer_connection",
               "fridge", "elevator", "pool", "gym", "concierge", "bbq", "laundry"}
ORIENTATION_ABBR = {
    "n": "norte", "s": "sur", "o": "oriente", "p": "poniente", "e": "oriente",
    "no": "nororiente", "ne": "nororiente", "np": "norponiente",
    "so": "suroriente", "se": "suroriente", "sp": "surponiente",
}

GEO_PATTERNS = [
    re.compile(r'"latitude"\s*:\s*"?(-3[2-4]\.\d+)"?\s*,\s*"longitude"\s*:\s*"?(-7[0-1]\.\d+)'),
    re.compile(r'"lat(?:itude)?"\s*:\s*"?(-3[2-4]\.\d+)"?\s*,\s*"(?:lng|lon|longitude)"\s*:\s*"?(-7[0-1]\.\d+)'),
    re.compile(r"publicationLocation\s*=\s*\[\s*(-3[2-4]\.\d+)\s*,\s*(-7[0-1]\.\d+)"),
    re.compile(r"center=(-3[2-4]\.\d+)(?:%2C|,)\s*(-7[0-1]\.\d+)"),
    re.compile(r"[?&]q=(-3[2-4]\.\d+)(?:%2C|,)\s*(-7[0-1]\.\d+)"),
]


def img_url(img) -> Optional[str]:
    """URL de una foto, aunque venga con carga diferida (data-src, srcset...)."""
    if img is None:
        return None
    attrs = img.attributes
    for key in ("src", "data-src", "data-lazy", "data-original", "data-srcset", "srcset"):
        v = (attrs.get(key) or "").strip().split(" ")[0].split(",")[0]
        if v.startswith("http") and not v.endswith((".gif", ".svg")):
            return v
    return None


def bool_value(v: str) -> Optional[bool]:
    v = extract.norm(v).strip()
    if v in {"si", "yes", "true", "1", "incluido", "incluye"} or v.startswith("si"):
        return True
    if v in {"no", "false", "0", "sin"} or v.startswith("no "):
        return False
    n = parse_number(v)
    if n is not None:
        return n > 0
    return True if v else None


def bedrooms_value(v: str) -> Optional[int]:
    """'2', '1 a 2 dormitorios' -> mínimo; 'Estudio a 2' -> 0."""
    t = extract.norm(v)
    if t.startswith(("estudio", "studio", "monoambiente", "loft")):
        return 0
    n = parse_number(t)
    return int(n) if n is not None else None


class Source:
    name: str = "base"
    label: str = "base"            # nombre visible
    base_url: str = ""
    max_pages: int = 40            # páginas de resultados por búsqueda
    max_details: int = 1500        # fichas completas por corrida
    detail_budget_s: float = 75 * 60  # tiempo máximo en fichas por corrida (run.py --detail-minutes lo cambia)
    listing_budget_s: Optional[float] = None  # tiempo máximo leyendo listados (None = sin límite)
    listings_complete: bool = True   # False si el tiempo máximo cortó los listados
    detail_link_re: Optional[re.Pattern] = None

    def __init__(self, client: PoliteClient, known: Optional[set[str]] = None):
        self.client = client
        self.known = known or set()   # avisos que ya tienen ficha de corridas anteriores
        self.searches_done = 0

    # ----------------------------------------------------- 1) resultados
    def search_streams(self) -> Iterable[Iterable[str]]:
        """Una o varias búsquedas; cada una es una secuencia de páginas."""
        raise NotImplementedError

    def parse_search(self, html: str, page_url: str) -> list[Listing]:
        """Por defecto: toma todos los links que calzan con detail_link_re."""
        tree = HTMLParser(html)
        seen, out = set(), []
        for a in tree.css("a[href]"):
            href = urljoin(page_url, a.attributes.get("href") or "").split("#")[0]
            if self.detail_link_re and self.detail_link_re.search(href) and href not in seen:
                seen.add(href)
                out.append(Listing(source=self.name, source_id=self.id_from_url(href), url=href,
                                   title=a.text(strip=True)[:200]))
        return out

    def id_from_url(self, url: str) -> str:
        m = re.findall(r"\d{5,}", url)
        return m[-1] if m else url.rstrip("/").rsplit("/", 1)[-1]

    # ----------------------------------------------------- 2) detalle
    def parse_detail(self, html: str, item: Listing, extra_text: str = "") -> Listing:
        tree = HTMLParser(html)
        specs = self._from_jsonld(tree, item)
        self._from_meta(tree, item)
        specs.update(self.spec_pairs(tree))
        self._apply_specs(specs, item)
        if not item.description:
            item.description = self.description(tree)
        self._geo(html, item)
        text = " \n ".join([item.title or "", item.description or "", extra_text,
                            " ; ".join(f"{k}: {v}" for k, v in specs.items())])
        extract.enrich(item, text)
        if not item.comuna:
            item.comuna = comuna_from_text(" ".join(filter(None, [item.address, item.title])))
        item.detail_fetched = True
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
            field = SPEC_MAP.get(label.strip().rstrip(":"))
            if not field or getattr(item, field) not in (None, "", []):
                continue
            value = str(value).strip()
            if field == "bedrooms":
                val = bedrooms_value(value)
            elif field in INT_FIELDS:
                n = parse_number(value)
                val = int(n) if n is not None else None
            elif field in FLOAT_FIELDS:
                val = parse_number(value)
            elif field in BOOL_FIELDS:
                val = bool_value(value)
            elif field == "common_expenses_clp":
                p, cur = parse_price(value)
                val = to_clp(p, cur) if p else None
            elif field == "heating":
                b = bool_value(value) if extract.norm(value) in {"si", "no"} else None
                val = "sí (tipo no especificado)" if b else "sin calefacción" if b is False else value.lower()
            elif field == "orientation":
                v = extract.norm(value).replace("-", "").replace(" ", "")
                val = ORIENTATION_ABBR.get(v, v) or None
            else:
                val = value.lower() or None
            setattr(item, field, val)

    def _from_meta(self, tree: HTMLParser, item: Listing):
        def meta(prop):
            n = tree.css_first(f'meta[property="{prop}"]') or tree.css_first(f'meta[name="{prop}"]')
            return n.attributes.get("content") if n else None
        if not item.title:
            h1 = tree.css_first("h1")
            item.title = meta("og:title") or (h1.text(strip=True) if h1 else "")
        if not item.images and meta("og:image"):
            item.images = [meta("og:image")]

    def _from_jsonld(self, tree: HTMLParser, item: Listing) -> dict[str, str]:
        """Lee schema.org. Devuelve los pares PropertyValue (nombre -> valor) como ficha técnica."""
        specs: dict[str, str] = {}
        for s in tree.css('script[type="application/ld+json"]'):
            try:
                data = json.loads(s.text())
            except (json.JSONDecodeError, TypeError):
                continue
            for obj in self._walk(data):
                if not isinstance(obj, dict):
                    continue
                if obj.get("@type") == "PropertyValue" and obj.get("name") is not None:
                    specs[extract.norm(str(obj["name"]))] = str(obj.get("value", ""))
                    continue
                if obj.get("@type") in {"BreadcrumbList", "ListItem"}:
                    continue
                if obj.get("name") and not item.title:
                    item.title = str(obj["name"])[:200]
                if obj.get("description") and not item.description:
                    item.description = str(obj["description"])
                offers = obj.get("offers")
                if isinstance(offers, dict) and item.price is None and offers.get("price") not in (None, ""):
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
                if isinstance(addr, dict) and not item.address and addr.get("streetAddress"):
                    loc = addr.get("addressLocality")
                    street = str(addr.get("streetAddress"))
                    item.address = street if (not loc or loc in street) else f"{street}, {loc}"
                    item.comuna = item.comuna or comuna_from_text(loc or "") or comuna_from_text(street.split(",")[-1])
                if obj.get("numberOfRooms") and item.bedrooms is None:
                    item.bedrooms = bedrooms_value(str(obj["numberOfRooms"]))
                fs = obj.get("floorSize")
                if isinstance(fs, dict) and item.area_useful_m2 is None:
                    item.area_useful_m2 = parse_number(fs.get("value"))
                if obj.get("image") and not item.images:
                    imgs = obj["image"]
                    imgs = imgs if isinstance(imgs, list) else [imgs]
                    item.images = [i.get("contentUrl") if isinstance(i, dict) else i for i in imgs if i][:5]
        return specs

    @staticmethod
    def _walk(data) -> Iterator:
        """Recorre el JSON-LD en orden, sin entrar a datos del vendedor (su dirección no es la del depto)."""
        stack = [data]
        while stack:
            cur = stack.pop(0)
            yield cur
            if isinstance(cur, dict):
                stack.extend(v for k, v in cur.items() if k != "seller" and isinstance(v, (dict, list)))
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
        page_no = 0
        t_list = time.monotonic()
        for stream in self.search_streams():
            if self.listing_budget_s and time.monotonic() - t_list > self.listing_budget_s:
                self.listings_complete = False
                log.info("[%s] tiempo máximo de listados (%s min): el resto queda para la próxima corrida",
                         self.name, int(self.listing_budget_s / 60))
                break
            self.searches_done += 1
            for i, url in enumerate(stream):
                if i >= self.max_pages:
                    break
                if self.listing_budget_s and time.monotonic() - t_list > self.listing_budget_s:
                    self.listings_complete = False
                    break
                r = self.client.get(url)
                if r is None:
                    log.warning("[%s] sin respuesta en %s; paso a la siguiente búsqueda", self.name, url)
                    break
                self._snapshot("search", page_no, r.text)
                page_no += 1
                items = self.parse_search(r.text, url)
                new = [it for it in items if it.key not in found]
                log.info("[%s] %s: %s avisos (%s nuevos)", self.name, url, len(items), len(new))
                for it in new:
                    found[it.key] = it
                if not new:
                    break
        log.info("[%s] %s avisos en los listados", self.name, len(found))

        # Fichas: primero las que nunca se han leído
        pending = [it for it in found.values() if it.key not in self.known]
        log.info("[%s] %s avisos sin ficha; leo hasta %s en %s min",
                 self.name, len(pending), self.max_details, int(self.detail_budget_s / 60))
        start, done, parse_s = time.monotonic(), 0, 0.0
        for item in pending:
            if done >= self.max_details or time.monotonic() - start > self.detail_budget_s:
                break
            r = self.client.get(item.url)
            done += 1
            if r is None:
                continue
            self._snapshot("detail", done - 1, r.text)
            t0 = time.monotonic()
            try:
                self.parse_detail(r.text, item)
            except Exception as e:  # noqa: BLE001
                log.warning("[%s] error parseando %s: %s", self.name, item.url, e)
            parse_s += time.monotonic() - t0
            if done % 50 == 0:
                log.info("[%s] %s fichas (%.1f s por ficha, %.2f s leyendo HTML)", self.name, done,
                         (time.monotonic() - start) / done, parse_s / done)
        log.info("[%s] %s fichas leídas", self.name, done)
        return [self._finish(it) for it in found.values()]

    def _finish(self, item: Listing) -> Listing:
        if item.price_clp is None:
            item.price_clp = to_clp(item.price, item.currency)
        item.compute_fingerprint()
        return item
