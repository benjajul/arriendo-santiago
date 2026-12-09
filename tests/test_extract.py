import pytest

from scraper import extract as ex
from scraper.models import Listing
from scraper.normalize import comuna_from_text, parse_number, parse_price
from scraper.sources.base import Source


@pytest.mark.parametrize("txt,exp", [
    ("Arriendo depto 2D 2B metro Ñuñoa", 2),
    ("Lindo Dpto 1d/1b, Estacionamiento Y Bodega", 1),
    ("3 dormitorios, 2 baños", 3),
    ("Home Studio en Santiago Centro", 0),
    ("departamento de dos dormitorios y dos baños", 2),
])
def test_bedrooms(txt, exp):
    assert ex.bedrooms(txt) == exp


@pytest.mark.parametrize("txt,exp", [
    ("2d2b1e1b en Macul", 2), ("Dpto 2H - 1B", 1), ("1 baño", 1), ("dos baños", 2),
])
def test_bathrooms(txt, exp):
    assert ex.bathrooms(txt) == exp


@pytest.mark.parametrize("txt,exp", [
    ("43 m² útiles", 43), ("superficie útil 55,5 m2", 55.5), ("lindo depto de 69 m2 amoblado", 69),
    ("48 mt.2 dos dormitorios", None), ("Total 3 m2", None),
])
def test_area(txt, exp):
    assert ex.area_m2(txt) == exp


@pytest.mark.parametrize("txt,exp", [
    ("ubicado en el piso 12", 12), ("5to piso con vista", 5), ("departamento en tercer piso", 3),
    ("piso flotante y piso laminado", None), ("piso N° 7", 7), ("14° piso", 14),
])
def test_floor(txt, exp):
    assert ex.floor(txt) == exp


@pytest.mark.parametrize("fn,txt,exp", [
    (ex.terrace, "amplia terraza con vista", True),
    (ex.terrace, "departamento sin terraza", False),
    (ex.terrace, "living comedor", None),
    (ex.washer_connection, "cocina con logia", True),
    (ex.washer_connection, "conexión para lavadora en la cocina", True),
    (ex.fridge, "se deja refrigerador", True),
    (ex.fridge, "no incluye refrigerador", False),
    (ex.furnished, "semi amoblado", True),
    (ex.furnished, "Departamento Amoblado Completo Full Equipado", True),
    (ex.storage, "Estacionamiento y bodega", True),
    (ex.pets, "No se aceptan mascotas", False),
    (ex.pets, "pet friendly", True),
])
def test_bools(fn, txt, exp):
    assert fn(txt) is exp


def test_heating_kitchen_stove():
    t = "Calefacción central por losa radiante, cocina americana con encimera vitrocerámica"
    assert ex.heating(t) == "losa radiante, central"
    assert ex.kitchen_type(t) == "americana"
    assert ex.stove_type(t) == "vitrocerámica"
    assert ex.kitchen_type("Arriendo Depto 2d 1b Metro Y Parques - Cocina Cerrada") == "cerrada"
    assert ex.heating("no tiene calefacción") == "sin calefacción"


def test_parking_metro_orientation():
    assert ex.parking("2d2b1e") == 1
    assert ex.parking("incluye estacionamiento") == 1
    assert ex.parking("sin estacionamiento") == 0
    assert ex.near_metro("a pasos del metro Santa Lucia, cerca de todo") == "Santa Lucia"
    assert ex.orientation("Orientación nor-oriente") == "nororiente"


def test_numbers_and_comunas():
    assert parse_number("$ 450,000") == 450000
    assert parse_number("$1.083.000") == 1083000
    assert parse_price("UF 14,56") == (14.56, "UF")
    assert comuna_from_text("Dublé Almeyda 1627, Ñuñoa, Región Metropolitana") == "Ñuñoa"
    assert comuna_from_text("Santa Rosa 237 - Santa Isabel - Santiago - RM") == "Santiago"
    assert comuna_from_text("Av. Pedro Fontova 8084, Huechuraba") == "Huechuraba"


DETAIL_HTML = """
<html><head><meta property="og:title" content="Depto 2D2B Providencia">
<script type="application/ld+json">{"@type":"Apartment","name":"Depto 2D2B Providencia",
 "address":{"streetAddress":"Bucarest 50","addressLocality":"Providencia"},
 "geo":{"latitude":-33.4231,"longitude":-70.6102},
 "offers":{"price":"650000","priceCurrency":"CLP"}}</script></head>
<body><h1>Depto 2D2B Providencia</h1>
<table><tr><th>Superficie útil</th><td>58 m²</td></tr><tr><th>Número de piso de la unidad</th><td>9</td></tr>
<tr><th>Gastos comunes</th><td>$ 95.000</td></tr><tr><th>Admite mascotas</th><td>Sí</td></tr></table>
<div class="description"><p>Hermoso departamento con terraza, logia, calefacción central y cocina americana
con encimera a gas. Se deja refrigerador. A pasos del metro Los Leones.</p></div></body></html>
"""


def test_generic_detail_parser():
    it = Listing(source="test", source_id="1", url="https://x/1")
    Source(client=None).parse_detail(DETAIL_HTML, it)
    assert it.price == 650000 and it.currency == "CLP"
    assert (it.lat, it.lon) == (-33.4231, -70.6102)
    assert it.comuna == "Providencia"
    assert it.area_useful_m2 == 58 and it.floor == 9
    assert it.common_expenses_clp == 95000 and it.pets_allowed is True
    assert it.bedrooms == 2 and it.bathrooms == 2
    assert it.terrace and it.washer_connection and it.fridge
    assert it.heating == "central" and it.kitchen_type == "americana" and it.stove_type == "gas"
    assert it.near_metro == "Los Leones"


def test_parking_bare_and_visits():
    assert ex.parking("terraza, 72 m2, estacionamiento.") == 1
    assert ex.parking("piscina y estacionamiento de visitas") is None


def test_merge_keeps_history_and_marks_inactive():
    from scraper.run import merge
    prev = {"a:1": {"key": "a:1", "source": "a", "price_clp": 500000, "first_seen": "2026-11-01", "last_seen": "2026-11-15", "lat": -33.4, "lon": -70.6},
            "a:2": {"key": "a:2", "source": "a", "price_clp": 300000, "first_seen": "2026-11-01", "last_seen": "2026-11-15"}}
    fresh = [{"key": "a:1", "source": "a", "price_clp": 480000, "lat": None}]
    out = {d["key"]: d for d in merge(prev, fresh, {"a"}, "2026-11-22")}
    assert out["a:1"]["first_seen"] == "2026-11-01" and out["a:1"]["lat"] == -33.4
    assert out["a:1"]["price_history"][-1] == ["2026-11-22", 480000]
    assert out["a:2"]["active"] is False


def test_fix_price():
    from scraper.run import reprice_uf
    rows = [{"price": 19.0, "currency": "CLP"}, {"price": 450.0, "currency": "CLP"},
            {"price": 12000.0, "currency": "CLP"}, {"price": 650000.0, "currency": "CLP"},
            {"price": 3500.0, "currency": "UF"}, {"price": 25.0, "currency": "UF"}]
    reprice_uf(rows, 40000)
    assert [r.get("price_clp") for r in rows] == [760000, 450000, None, 650000, None, 1000000]


def test_amenities_and_direct_owner():
    it = Listing(source="t", source_id="1", url="u")
    ex.enrich(it, "Edificio con piscina, quincho, conserjería 24/7 y lavandería. Dueño directo, sin comisión.")
    assert it.pool and it.bbq and it.concierge and it.laundry and it.direct_owner
    it2 = Listing(source="t", source_id="2", url="u")
    ex.enrich(it2, "Edificio sin piscina. Corredora de propiedades.")
    assert it2.pool is False and it2.direct_owner is None
