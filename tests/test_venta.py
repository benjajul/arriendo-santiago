"""Venta de viviendas: parsers (HTML recortado de las páginas reales, 26-dic-2026), precios y regiones."""
import pytest

from scraper import normalize, run
from scraper.sources.venta import ChilepropiedadesVenta, PortalInmobiliarioVenta, YapoVenta, rotar


@pytest.fixture(autouse=True)
def regiones_venta(monkeypatch):
    monkeypatch.setattr(normalize, "REGIONES", {"RM", "V"})


YAPO_VENTA = """<div>
<a href="/bienes-raices-venta-de-propiedades-apartamentos/departamento-de-1-dormitorio-en-venta-en-vina-del-mar-con-vista-al-mar/33390190" class="block h-full w-full item-card-link">
<img class="card_image" src="https://photos.encuentra24.com/t_or_fh_m/f_auto/v1/cl/33/39/01/90/33390190_a">
<span class="card_price"> UF 3.150</span><span class="card_commonExpenses">+ $ 95.000 Gastos comunes</span>
<p class="card_subtitle">Valparaíso, Viña del Mar</p>
<div class="card_specs"><span class="card_spec"><svg></svg>1 Dormitorio</span><span class="card_spec"><svg></svg>1 Baños</span><span class="card_spec"><svg></svg>38 m²</span></div>
<h3 class="card_title">Departamento De 1 Dormitorio En Venta En Viña Del Mar Con Vista Al Mar</h3>
<p class="card_description">VISTA AL MAR, ESTACIONAMIENTO Y BODEGA</p></a>
<a href="/bienes-raices-venta-de-propiedades-casas/casa-en-venta-de-4-dorm-en-penalolen/33386910" class="item-card-link">
<span class="card_price"> UF 9.800</span><p class="card_subtitle">Región Metropolitana, Peñalolén</p>
<div class="card_specs"><span class="card_spec">4 Dormitorios</span><span class="card_spec">3 Baños</span><span class="card_spec">180 m²</span></div>
<h3 class="card_title">Casa En Venta De 4 Dorm. En Peñalolén</h3></a></div>"""


def test_yapo_venta_cards():
    a, b = YapoVenta(client=None).parse_search(YAPO_VENTA, "https://www.yapo.cl/bienes-raices-venta-de-propiedades-apartamentos/valparaiso")
    assert (a.property_type, a.comuna, a.price, a.currency) == ("departamento", "Viña del Mar", 3150, "UF")
    assert (a.bedrooms, a.bathrooms, a.area_useful_m2, a.common_expenses_clp) == (1, 1, 38, 95000)
    assert (b.property_type, b.comuna, b.bedrooms, b.bathrooms, b.area_useful_m2) == ("casa", "Peñalolén", 4, 3, 180)


CP_VENTA = """<div class="position-relative d-sm-flex clp-list-search-card-layout">
<a href="/ver-publicacion/venta/quilpue/casa/byers/90531023"><img src="https://chilepropiedades.cl/imagenes/publicacion/0/x.jpeg"></a>
<a href="/ver-publicacion/venta/quilpue/casa/byers/90531023"><span class="clp-value-container">UF</span> <span class="clp-value-container">4.900</span></a>
<a href="/ver-publicacion/venta/quilpue/casa/byers/90531023"><span>Quilpué, Byers 1220</span></a>
<span class="clp-feature-description">Habitaciones:</span><span class="clp-feature-value">4</span>
<span class="clp-feature-description">Baños:</span><span class="clp-feature-value">3</span>
<span class="clp-feature-description">Superficie Construida:</span><span class="clp-feature-value">129 m²</span>
<span class="clp-feature-description">Terreno:</span><span class="clp-feature-value">551 m²</span>
<span class="clp-feature-description">Estacionamientos:</span><span class="clp-feature-value">6</span>
<div class="clp-publication-summary">AMPLIA CASA CON PATIO</div></div>"""


def test_chilepropiedades_venta_cards():
    (it,) = ChilepropiedadesVenta(client=None).parse_search(CP_VENTA, "https://chilepropiedades.cl/propiedades/venta/casa/region-de-valparaiso-v/0")
    assert it.url == "https://chilepropiedades.cl/ver-publicacion/venta/quilpue/casa/byers/90531023"
    assert (it.property_type, it.comuna, it.price, it.currency) == ("casa", "Quilpué", 4900, "UF")
    assert (it.bedrooms, it.bathrooms, it.area_total_m2, it.parking) == (4, 3, 551, 6)
    assert it.title.startswith("Casa en venta")


def test_portalinmobiliario_venta_streams_y_tipo():
    src = PortalInmobiliarioVenta(client=None)
    urls = [next(iter(s)) for s in src.search_streams()]
    assert "https://www.portalinmobiliario.com/venta/departamento/vina-del-mar-valparaiso" in urls
    assert "https://www.portalinmobiliario.com/venta/casa/pirque-metropolitana" in urls
    html = """<ol><li class="ui-search-layout__item"><a href="https://www.portalinmobiliario.com/MLC-1-casa-_JM" class="poly-component__title">Casa</a>
    <span class="andes-money-amount__currency-symbol">UF</span><span class="andes-money-amount__fraction">12.500</span>
    <span class="poly-component__location">Los Robles 12, Concón, Concón</span></li></ol>"""
    (it,) = src.parse_search(html, "https://www.portalinmobiliario.com/venta/casa/concon-valparaiso")
    assert (it.property_type, it.comuna, it.price, it.currency) == ("casa", "Concón", 12500, "UF")


def test_rotar_cubre_todo():
    assert sorted(rotar([1, 2, 3, 4])) == [1, 2, 3, 4]


def test_comunas_v_solo_cuando_la_seccion_lo_pide(monkeypatch):
    assert normalize.comuna_from_text("Reñaca") == "Viña del Mar"
    monkeypatch.setattr(normalize, "REGIONES", {"RM"})
    assert normalize.comuna_from_text("Av. Viña del Mar 1200, Las Condes") == "Las Condes"


@pytest.mark.parametrize("price,cur,esperado", [
    (4500, "CLP", ("UF", 4500)),             # "$ 4.500" es UF
    (95_000_000, "CLP", ("CLP", 95_000_000)),
    (450_000, "CLP", ("CLP", None)),         # un arriendo publicado como venta
    (12, "UF", ("UF", None)),
])
def test_precios_venta(price, cur, esperado):
    d = {"price": price, "currency": cur}
    run.fix_price_venta(d)
    assert (d["currency"], d["price"]) == esperado


def test_configurar_venta(tmp_path, monkeypatch):
    try:
        run.configurar("venta")
        assert run.LISTINGS.parts[-3:] == ("venta", "data", "listings.json")
        assert "property_type" not in run.NOT_STORED and normalize.REGIONES == {"RM", "V"}
        assert set(run.ACTIVE_SOURCES) == {"portalinmobiliario", "yapo", "chilepropiedades"}
    finally:
        run.configurar("arriendos")
    assert run.LISTINGS.parts[-3:] == ("docs", "data", "listings.json") and normalize.REGIONES == {"RM"} and "property_type" in run.NOT_STORED
