"""Arriendos V Región y ritmo con Portal Inmobiliario (HTML recortado de páginas reales, 29-dic-2026)."""
import pytest

from scraper import normalize
from scraper.http import PoliteClient
from scraper.sources import arriendos_v as AV, venta as V


@pytest.fixture(autouse=True)
def solo_v(monkeypatch):
    monkeypatch.setattr(normalize, "REGIONES", {"V"})


YAPO = """<div>
<a href="/bienes-raices-alquiler-apartamentos/departamento-amplio-e-iluminado/33031974" class="item-card-link">
<span class="card_price"> $ 480.000</span><p class="card_subtitle">Valparaíso, Quilpué</p>
<div class="card_specs"><span class="card_spec">3 Dormitorios</span><span class="card_spec">2 Baños</span></div>
<h3 class="card_title">Departamento Amplio E Iluminado</h3></a>
<a href="/bienes-raices-alquiler-casas/arriendo-casa-3-dormitorios-penablanca-valparaiso/33243313" class="item-card-link">
<span class="card_price"> $ 465.000</span><p class="card_subtitle">Valparaíso, Villa Alemana</p>
<div class="card_specs"><span class="card_spec">3 Dormitorios</span><span class="card_spec">2 Baños</span><span class="card_spec">75 m²</span></div>
<h3 class="card_title">Arriendo Casa 3 Dormitorios Peñablanca</h3></a>
<a href="/bienes-raices-alquiler-cuartos/loft/33337864" class="item-card-link">
<span class="card_price"> $ 300.000</span><p class="card_subtitle">Valparaíso, Viña del Mar</p>
<div class="card_specs"><span class="card_spec">1 Baños</span></div><h3 class="card_title">Loft</h3></a></div>"""


def test_yapo_v_deptos_casas_y_piezas():
    d, c, p = AV.YapoArriendosV(client=None).parse_search(YAPO, "https://www.yapo.cl/bienes-raices-alquiler-apartamentos/valparaiso")
    assert (d.property_type, d.comuna, d.price, d.bedrooms, d.bathrooms) == ("departamento", "Quilpué", 480000, 3, 2)
    assert (c.property_type, c.comuna, c.area_useful_m2) == ("casa", "Villa Alemana", 75)
    assert c.url.endswith("/bienes-raices-alquiler-casas/arriendo-casa-3-dormitorios-penablanca-valparaiso/33243313")
    assert (p.property_type, p.comuna, p.bedrooms) == ("pieza", "Viña del Mar", 1)


def test_portal_inmobiliario_se_turna(monkeypatch):
    monkeypatch.setattr(V, "semana_par", lambda: True)
    monkeypatch.setattr(AV, "semana_par", lambda: True)
    assert V.PortalInmobiliarioVenta(client=None).run() == []          # semana par: le toca a arriendos V
    monkeypatch.setattr(AV, "semana_par", lambda: False)
    src = AV.PortalInmobiliarioArriendosV(client=None)
    assert src.run() == [] and not src.listings_complete and "próxima semana" in src.turno
    urls = [next(iter(s)) for s in src.search_streams()]
    assert "https://www.portalinmobiliario.com/arriendo/casa/vina-del-mar-valparaiso" in urls


def test_ritmo_por_portal(monkeypatch):
    c = PoliteClient(min_delay=0, max_delay=0)
    c.host_delay["www.portalinmobiliario.com"] = (6.0, 11.0)
    waits = []
    monkeypatch.setattr("scraper.http.time.sleep", waits.append)
    c._last = __import__("time").monotonic()
    c._wait("https://www.portalinmobiliario.com/arriendo")
    assert waits and 5.9 <= waits[0] <= 11.0
    waits.clear(); c._last = __import__("time").monotonic()
    c._wait("https://www.yapo.cl/x")
    assert not waits or waits[0] < 1   # Yapo sigue con el ritmo normal
