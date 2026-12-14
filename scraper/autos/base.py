"""Fuente genérica de avisos de autos.

Cada portal arma sus páginas de otra forma, y sus clases CSS cambian seguido.
Para no depender de ellas, cada página se lee en tres capas (la primera que da
datos gana; las siguientes solo completan lo que falta):

  1. JSON-LD de schema.org (Car, Vehicle, Product, ItemList): lo publican los
     portales para Google y trae marca, modelo, año, km, combustible, precio...
  2. JSON embebido de la aplicación (__NEXT_DATA__, application/json): se buscan
     objetos que parezcan un auto (precio + año/km/marca) y tengan link al aviso.
  3. Tarjetas: cada link que calza con el patrón de aviso del portal; se toma el
     bloque que lo contiene y se leen precio, año, km, etc. desde su texto.

En la ficha (paso 2) se suman la tabla de características y la descripción,
donde aparece lo que más importa al comprar (único dueño, mantenciones...).

Como en arriendos: robots.txt manda, se respeta su Crawl-delay, y si el portal
bloquea, se deja para la próxima corrida sin insistir.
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

from ..extract import norm
from ..htmlparse import HTMLParser
from ..http import PoliteClient
from ..normalize import comuna_from_text, parse_number, to_clp
from ..sources.base import bool_value, img_url
from . import extract as ax
from .models import Car
from .regions import region_of

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- precios
PRICE_RE = re.compile(r"(?:\$|clp)[\s|]*(\d{1,3}(?:\.\d{3})+|\d{5,})(?!\d)", re.I)
UF_RE = re.compile(r"\buf\s*([\d.,]+)|([\d.,]+)\s*uf\b", re.I)
MILLONES_RE = re.compile(r"(\d{1,3}(?:[.,]\d{1,3})?)\s*(?:millones|mill\.?|mm)\b", re.I)


def price_from_text(text: str) -> tuple[Optional[float], Optional[str]]:
    m = PRICE_RE.search(text or "")
    if m:
        return float(re.sub(r"\D", "", m.group(1))), "CLP"
    m = MILLONES_RE.search(text or "")
    if m:
        return float(m.group(1).replace(",", ".")) * 1_000_000, "CLP"
    m = UF_RE.search(text or "")
    if m:
        n = parse_number(m.group(1) or m.group(2))
        return (n, "UF") if n else (None, None)
    return None, None


def clean_price(price: Optional[float], currency: Optional[str]) -> Optional[int]:
    """Precio en pesos, descartando valores imposibles para un auto."""
    if price is None:
        return None
    if currency == "USD":
        return None  # muy raro en Chile; no se adivina el tipo de cambio
    clp = to_clp(price, currency or "CLP")
    if clp is None:
        return None
    if 1_000 <= clp < 100_000:      # "$12.990" escrito en miles
        clp *= 1_000
    if clp < 400_000 or clp > 1_500_000_000:
        return None
    return int(clp)


# ---------------------------------------------------------------- ficha técnica
SPEC_MAP = {
    "marca": "brand", "modelo": "model", "version": "version", "año": "year", "ano": "year",
    "ano del modelo": "year", "año del modelo": "year",
    "kilometros": "km", "kilometraje": "km", "km": "km", "recorrido": "km",
    "combustible": "fuel", "tipo de combustible": "fuel",
    "transmision": "transmission", "caja": "transmission", "tipo de transmision": "transmission",
    "carroceria": "body_original", "tipo de carroceria": "body_original", "tipo de vehiculo": "body_original",
    "categoria": "body_original",
    "traccion": "traction", "motor": "engine_l", "cilindrada": "engine_l",
    "potencia": "power_hp", "puertas": "doors", "cantidad de puertas": "doors",
    "asientos": "seats", "pasajeros": "seats", "color": "color", "condicion": "condition",
    "estado": "condition", "unico dueno": "single_owner", "dueños": "owners", "duenos": "owners",
    "numero de duenos": "owners", "region": "region", "ciudad": "city", "comuna": "city",
    "aire acondicionado": "air_conditioning", "camara de retroceso": "rear_camera",
    "sensor de retroceso": "parking_sensors", "sensores de estacionamiento": "parking_sensors",
    "airbags": "airbags", "cantidad de airbags": "airbags", "frenos abs": "abs", "abs": "abs",
    "techo solar": "sunroof", "sunroof": "sunroof", "llantas de aleacion": "alloy_wheels",
    "tapiceria de cuero": "leather", "asientos de cuero": "leather",
    "apple carplay": "carplay", "android auto": "carplay",
    "financiamiento": "financing", "recibe parte de pago": "trade_in", "permuta": "trade_in",
    "garantia": "warranty", "tipo de vendedor": "seller_type", "vendedor": "seller",
}
INT_SPECS = {"year", "km", "power_hp", "doors", "seats", "owners", "airbags"}
BOOL_SPECS = {"single_owner", "air_conditioning", "rear_camera", "parking_sensors", "abs", "sunroof",
              "alloy_wheels", "leather", "carplay", "financing", "trade_in", "warranty"}
TEXT_RULES = {"fuel": ax.fuel, "transmission": ax.transmission, "traction": ax.traction}


def set_spec(car: Car, field: str, value) -> None:
    if value in (None, "") or getattr(car, field) not in (None, "", []):
        return
    v = str(value).strip()
    if field in INT_SPECS:
        if field == "year":
            val = ax.year(v)
        elif field == "km":
            n = parse_number(re.sub(r"(?i)km.*", "", v))
            val = int(n) if n is not None and n < 2_000_000 else None
        else:
            n = parse_number(v)
            val = int(n) if n is not None else None
    elif field in BOOL_SPECS:
        val = bool_value(v)
    elif field == "engine_l":
        val = ax.engine_l(v if re.search(r"[.,]", v) else f"{v} cc")
    elif field in TEXT_RULES:
        val = TEXT_RULES[field](v) or v.lower()[:30]
    elif field == "condition":
        t = norm(v)
        val = "nuevo" if "nuevo" in t and "semi" not in t else "seminuevo" if "semi" in t else "usado" if "usado" in t else None
    elif field == "seller_type":
        val = ax.seller_type(v) or ("automotora" if "profesional" in norm(v) or "empresa" in norm(v) else None)
    elif field == "brand":
        val = ax.brand_from_text(v) or v.title()
    else:
        val = v[:60]
    if val not in (None, ""):
        setattr(car, field, val)


# ---------------------------------------------------------------- JSON
CAR_TYPES = {"car", "vehicle", "product", "motorizedbicycle", "individualproduct", "offer"}
KEYS = {
    "url": ("url", "permalink", "link", "href", "detailUrl", "detail_url", "canonicalUrl", "seoUrl", "slugUrl"),
    "title": ("name", "title", "titulo"),
    "price": ("price", "precio", "amount", "listPrice", "salePrice", "finalPrice", "priceValue"),
    "year": ("year", "anio", "ano", "modelYear", "vehicleModelDate", "modelDate", "productionDate"),
    "km": ("km", "kms", "kilometers", "kilometraje", "mileage", "kilometros", "odometer", "mileageFromOdometer"),
    "brand": ("brand", "make", "marca", "manufacturer"),
    "model": ("model", "modelo"),
    "version": ("version", "trim", "variant"),
    "fuel": ("fuelType", "fuel", "combustible"),
    "transmission": ("vehicleTransmission", "transmission", "transmision", "gearbox"),
    "body_original": ("bodyType", "body", "carroceria", "bodyStyle"),
    "color": ("color",),
    "doors": ("numberOfDoors", "doors", "puertas"),
    "traction": ("driveWheelConfiguration", "traction", "traccion"),
    "region": ("region", "state", "addressRegion"),
    "city": ("city", "commune", "comuna", "addressLocality", "location"),
}


def _first(d: dict, names) -> object:
    for n in names:
        if n in d and d[n] not in (None, "", [], {}):
            return d[n]
    return None


def _scalar(v) -> Optional[str]:
    if isinstance(v, dict):
        v = _first(v, ("name", "value", "label", "text", "amount", "@id"))
    if isinstance(v, list):
        v = v[0] if v else None
        return _scalar(v)
    return None if v is None else str(v)


def walk(data) -> Iterator:
    stack = [data]
    while stack:
        cur = stack.pop()
        yield cur
        if isinstance(cur, dict):
            stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
        elif isinstance(cur, list):
            stack.extend(v for v in cur if isinstance(v, (dict, list)))


def looks_like_car(d: dict) -> bool:
    t = d.get("@type")
    t = (t[0] if isinstance(t, list) and t else t) or ""
    if str(t).lower() in {"car", "vehicle"}:
        return True
    hits = sum(_first(d, KEYS[k]) is not None for k in ("price", "year", "km", "brand", "model"))
    return hits >= 3 or (str(t).lower() in CAR_TYPES and hits >= 2)


def car_from_obj(d: dict, car: Car) -> None:
    """Completa `car` con un objeto JSON (schema.org o de la aplicación)."""
    if not car.title:
        car.title = (_scalar(_first(d, KEYS["title"])) or "")[:160]
    offers = d.get("offers")
    if isinstance(offers, list):
        offers = offers[0] if offers else None
    price_src = offers if isinstance(offers, dict) else d
    if car.price is None:
        p = _first(price_src, KEYS["price"])
        cur = _scalar(_first(price_src, ("priceCurrency", "currency", "currencyId", "moneda"))) or "CLP"
        if isinstance(p, dict):
            cur = _scalar(_first(p, ("currency", "currencyId"))) or cur
            p = _first(p, ("amount", "value", "price"))
        n = parse_number(str(p)) if p not in (None, "") else None
        if n:
            car.price, car.currency = n, ("UF" if cur.upper() in {"CLF", "UF"} else cur.upper()[:3])
    if isinstance(offers, dict):
        cond = norm(_scalar(offers.get("itemCondition")) or "")
        if cond and car.condition is None:
            car.condition = "nuevo" if "new" in cond else "usado" if "used" in cond else None
        seller = offers.get("seller") or d.get("seller")
        if isinstance(seller, dict):
            car.seller = car.seller or _scalar(seller.get("name"))
            st = str(seller.get("@type") or "").lower()
            if car.seller_type is None and st:
                car.seller_type = "automotora" if st in {"autodealer", "organization", "localbusiness", "automotivebusiness"} else \
                                  "particular" if st == "person" else None
    cond = norm(_scalar(d.get("itemCondition")) or "")
    if cond and car.condition is None:
        car.condition = "nuevo" if "new" in cond else "usado" if "used" in cond else None
    for field in ("brand", "model", "version", "year", "km", "fuel", "transmission", "body_original", "color",
                  "doors", "traction", "region", "city"):
        v = _first(d, KEYS[field])
        if v is not None:
            set_spec(car, field, _scalar(v))
    eng = d.get("vehicleEngine")
    if isinstance(eng, dict) and car.engine_l is None:
        disp = eng.get("engineDisplacement")
        val = _scalar(disp)
        unit = str(disp.get("unitCode", "")).upper() if isinstance(disp, dict) else ""
        n = parse_number(val) if val else None
        if n:
            car.engine_l = round(n / 1000, 1) if unit == "CMQ" or n > 50 else n
        car.fuel = car.fuel or ax.fuel(_scalar(eng.get("fuelType")) or "")
    seats = d.get("seatingCapacity") or d.get("vehicleSeatingCapacity")
    if seats and car.seats is None:
        set_spec(car, "seats", _scalar(seats))
    if not car.description and isinstance(d.get("description"), str):
        car.description = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", d["description"])).strip()[:4000]
    img = d.get("image") or d.get("images") or d.get("photos") or d.get("thumbnail")
    if img and not car.images:
        imgs = img if isinstance(img, list) else [img]
        urls = [(_scalar(i) if isinstance(i, dict) else i) for i in imgs[:3]]
        if isinstance(imgs[0], dict):
            urls = [i.get("contentUrl") or i.get("url") or i.get("src") for i in imgs[:3]]
        car.images = [u for u in urls if isinstance(u, str) and u.startswith("http")][:1]
    addr = d.get("address") or (offers.get("availableAtOrFrom") if isinstance(offers, dict) else None)
    if isinstance(addr, dict):
        addr = addr.get("address", addr)
        if isinstance(addr, dict):
            car.region = car.region or _scalar(addr.get("addressRegion"))
            car.city = car.city or _scalar(addr.get("addressLocality"))
    # PropertyValue / additionalProperty: ficha técnica dentro del JSON
    for pv in d.get("additionalProperty") or []:
        if isinstance(pv, dict) and pv.get("name") is not None:
            f = SPEC_MAP.get(norm(str(pv["name"])))
            if f:
                set_spec(car, f, _scalar(pv.get("value")))


def json_blocks(tree: HTMLParser) -> Iterator[tuple[str, object]]:
    """('ld', datos) por cada JSON-LD y ('app', datos) por cada JSON embebido de la aplicación."""
    for s in tree.css("script"):
        typ = (s.attributes.get("type") or "").lower()
        if typ not in {"application/ld+json", "application/json"} and s.attributes.get("id") != "__NEXT_DATA__":
            continue
        try:
            data = json.loads(s.text())
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        yield ("ld" if typ == "application/ld+json" else "app"), data


# ---------------------------------------------------------------- fuente
class CarSource:
    name = "base"
    label = "base"
    base_url = ""
    detail_link_re: Optional[re.Pattern] = None
    max_pages = 60
    max_details = 3000
    detail_budget_s = 40 * 60
    condition_default: Optional[str] = None   # p. ej. "usado" en portales solo de usados

    def __init__(self, client: PoliteClient, known: Optional[set[str]] = None):
        self.client = client
        self.known = known or set()
        self.searches_done = 0
        self.pages_ok = 0

    # ---------------------------------------------------------- a implementar
    def search_streams(self) -> Iterable[Iterable[str]]:
        raise NotImplementedError

    def id_from_url(self, url: str) -> str:
        m = re.findall(r"\d{5,}", url)
        return m[-1] if m else url.rstrip("/").rsplit("/", 1)[-1][:80]

    def normalize_url(self, url: str) -> str:
        return url.split("#")[0].split("?")[0]

    def is_detail(self, url: str) -> bool:
        return bool(self.detail_link_re and self.detail_link_re.search(url))

    def new_car(self, url: str) -> Car:
        url = self.normalize_url(url)
        return Car(source=self.name, source_id=self.id_from_url(url), url=url)

    # ---------------------------------------------------------- 1) listados
    def parse_search(self, html: str, page_url: str) -> list[Car]:
        tree = HTMLParser(html, keep_json=True)
        found: dict[str, Car] = {}

        # capa 1 y 2: JSON
        for kind, data in json_blocks(tree):
            for obj in walk(data):
                if not isinstance(obj, dict) or not looks_like_car(obj):
                    continue
                href = _scalar(_first(obj, KEYS["url"]))
                if isinstance(obj.get("offers"), dict) and not href:
                    href = _scalar(obj["offers"].get("url"))
                if not href:
                    continue
                url = urljoin(page_url, href)
                if not self.is_detail(url):
                    continue
                car = found.get(self.normalize_url(url)) or self.new_car(url)
                car_from_obj(obj, car)
                found[car.url] = car

        # capa 3: tarjetas
        for a in tree.css("a[href]"):
            url = urljoin(page_url, a.attributes.get("href") or "")
            if not self.is_detail(url):
                continue
            key = self.normalize_url(url)
            car = found.get(key) or self.new_car(url)
            box = self.card_node(a)
            self.parse_card(box, a, car)
            found[key] = car
        return list(found.values())

    def card_node(self, a):
        """Sube desde el link hasta el bloque de la tarjeta (el que ya muestra el precio)."""
        node, best = a, a
        for _ in range(7):
            parent = node.parent
            if parent is None or parent.tag in {"body", "html", "main"}:
                break
            text = parent.text(separator=" ", strip=True)
            if len(text) > 700 or len(parent.css("a[href]")) > 12:
                break
            best = parent
            if PRICE_RE.search(text) and (ax.year(text) or ax.km(text) is not None):
                break
            node = parent
        return best

    def parse_card(self, box, a, car: Car) -> None:
        text = box.text(separator=" | ", strip=True)
        if not car.title:
            t = a.text(separator=" ", strip=True) or (a.attributes.get("title") or "")
            if not t or len(t) < 4:
                h = box.css_first("h2, h3, h4, [class*=title], [class*=Title]")
                t = h.text(separator=" ", strip=True) if h else ""
            car.title = t[:160]
        if car.price is None:
            car.price, car.currency = price_from_text(text)
        if not car.images:
            src = img_url(box.css_first("img"))
            car.images = [src] if src else []
        ax.enrich(car, text)
        self.seller_from_text(car, text)
        if car.region is None:
            loc = text.replace(car.title or "", " ")
            car.region = region_of(loc)
            if car.city is None and car.region == "Metropolitana":
                car.city = comuna_from_text(loc)
        if car.km is not None and car.km > 0 and car.year and car.km < 50 and car.year < ax.THIS_YEAR - 1:
            car.km = None  # "15" suelto no es kilometraje

    SELLER_RE = re.compile(r"Automotora\s+(.{2,60}?)\s*(?:\|\s*)?/\s*(?:\|\s*)?Veh[ií]culo\s+(Usado|Nuevo|Seminuevo)", re.I)

    def seller_from_text(self, car: Car, text: str) -> None:
        """'Automotora DERCO USADOS LAS CONDES / Vehículo Usado' (formato de Chileautos y otros)."""
        m = self.SELLER_RE.search(text or "")
        if m:
            car.seller = car.seller or m.group(1).strip(" |")[:60]
            car.seller_type = car.seller_type or "automotora"
            if car.condition is None:
                car.condition = {"usado": "usado", "nuevo": "nuevo", "seminuevo": "seminuevo"}[m.group(2).lower()]

    # ---------------------------------------------------------- 2) ficha
    def parse_detail(self, html: str, car: Car) -> Car:
        tree = HTMLParser(html, keep_json=True)
        for kind, data in json_blocks(tree):
            for obj in walk(data):
                if isinstance(obj, dict) and looks_like_car(obj):
                    href = _scalar(_first(obj, KEYS["url"]))
                    if kind == "app" and href and self.normalize_url(urljoin(car.url, href)) != car.url:
                        continue  # otro auto (recomendados, "también te puede interesar")
                    car_from_obj(obj, car)
        specs = self.spec_pairs(tree)
        for label, value in specs.items():
            f = SPEC_MAP.get(label)
            if f:
                set_spec(car, f, value)
        if not car.description:
            car.description = self.description(tree)
        h1 = tree.css_first("h1")
        h1t = h1.text(separator=" ", strip=True)[:160] if h1 else ""
        if not h1t:  # sin <h1>: título de la página sin el sufijo del sitio ("Suzuki Celerio - Precio y Versiones")
            og = tree.css_first('meta[property="og:title"]')
            h1t = (og.attributes.get("content") if og else "") or (tree.css_first("title").text(strip=True) if tree.css_first("title") else "")
            h1t = re.split(r"\s+[-|–]\s+", h1t or "")[0][:160]
        # el título de la ficha manda si el de la tarjeta venía corto o sin marca
        if h1t and (not car.title or (not ax.brand_from_text(car.title) and ax.brand_from_text(h1t))):
            car.title = h1t
        if not car.images:
            og = tree.css_first('meta[property="og:image"]')
            if og and (og.attributes.get("content") or "").startswith("http"):
                car.images = [og.attributes["content"]]
        if car.price is None:
            h = tree.css_first("[class*=price], [class*=Price], [class*=precio]")
            if h:
                car.price, car.currency = price_from_text(h.text(separator=" "))
        if car.price is None and car.description:
            car.price, car.currency = price_from_text(car.description[:400])
        self.seller_from_text(car, car.description or "")
        text = " \n ".join([car.title, car.description, " ; ".join(f"{k}: {v}" for k, v in specs.items())])
        ax.enrich(car, text)
        car.detail_fetched = True
        return car

    def description(self, tree: HTMLParser) -> str:
        for sel in ["[class*=description]", "[class*=Description]", "[class*=descripcion]",
                    "[itemprop=description]", 'meta[name="description"]']:
            node = tree.css_first(sel)
            if node:
                txt = node.attributes.get("content") if node.tag == "meta" else node.text(separator=" ", strip=True)
                if txt and len(txt) > 30:
                    return txt[:4000]
        return ""

    def spec_pairs(self, tree: HTMLParser) -> dict[str, str]:
        pairs: dict[str, str] = {}
        for row in tree.css("tr"):
            cells = row.css("th, td")
            if len(cells) == 2:
                pairs[norm(cells[0].text(strip=True)).rstrip(":")] = cells[1].text(strip=True)
        for dl in tree.css("dl"):
            for dt, dd in zip(dl.css("dt"), dl.css("dd")):
                pairs[norm(dt.text(strip=True)).rstrip(":")] = dd.text(strip=True)
        for li in tree.css("li"):
            t = li.text(separator=" ", strip=True)
            if 3 < len(t) < 80 and ":" in t:
                k, v = t.split(":", 1)
                pairs.setdefault(norm(k.strip()), v.strip())
            else:  # <li><span>Kilómetros</span><span>85.000 km</span></li>
                kids = [c for c in li.iter() if c.text(strip=True)]
                if len(kids) == 2 and len(t) < 80:
                    pairs.setdefault(norm(kids[0].text(strip=True)).rstrip(":"), kids[1].text(strip=True))
        return pairs

    # ---------------------------------------------------------- orquestación
    def _snapshot(self, kind: str, n: int, html: str):
        d = os.environ.get("SAVE_HTML_DIR")
        if d and n < 3:
            p = Path(d) / self.name
            p.mkdir(parents=True, exist_ok=True)
            (p / f"{kind}_{n}.html").write_text(html, encoding="utf-8")

    def run(self) -> list[Car]:
        found: dict[str, Car] = {}
        page_no = 0
        for stream in self.search_streams():
            self.searches_done += 1
            for i, url in enumerate(stream):
                if i >= self.max_pages:
                    break
                r = self.client.get(url)
                if r is None:
                    break
                self.pages_ok += 1
                self._snapshot("search", page_no, r.text)
                page_no += 1
                cars = self.parse_search(r.text, url)
                new = [c for c in cars if c.key not in found]
                log.info("[%s] %s: %s avisos (%s nuevos)", self.name, url, len(cars), len(new))
                for c in new:
                    found[c.key] = c
                if not new:
                    break
        log.info("[%s] %s avisos en los listados", self.name, len(found))
        self.read_details(found)
        return [self.finish(c) for c in found.values()]

    def read_details(self, found: dict[str, Car]):
        pending = [c for c in found.values() if c.key not in self.known]
        start, done = time.monotonic(), 0
        for car in pending:
            if done >= self.max_details or time.monotonic() - start > self.detail_budget_s:
                break
            r = self.client.get(car.url)
            done += 1
            if r is None:
                continue
            self._snapshot("detail", done - 1, r.text)
            try:
                self.parse_detail(r.text, car)
            except Exception as e:  # noqa: BLE001
                log.warning("[%s] error leyendo %s: %s", self.name, car.url, e)
            if done % 50 == 0:
                log.info("[%s] %s fichas (%.1f s c/u)", self.name, done, (time.monotonic() - start) / done)
        log.info("[%s] %s fichas leídas", self.name, done)

    def finish(self, car: Car) -> Car:
        if car.title:
            ax.enrich(car, car.title)   # lo que diga el título (4x2, 1.5, AT...) y no venga en los datos
        if car.condition is None and self.condition_default:
            car.condition = self.condition_default
        if car.condition == "usado" and car.km == 0:
            car.condition = "nuevo"
        if car.condition == "nuevo" and car.km and car.km > 1000:
            car.condition = "seminuevo"   # algunos sitios marcan "nuevo" autos con uso
        car.price_clp = clean_price(car.price, car.currency)
        reg = region_of(car.region, car.city)
        if reg:
            car.region = reg
        if car.brand and car.model is None:
            car.model, v = ax.split_title(car.title, car.brand)
            car.version = car.version or v
        return car
