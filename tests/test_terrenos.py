"""Terrenos (HTML recortado de páginas reales, 29-dic-2026)."""
import pytest

from scraper import normalize, run
from scraper.sources import terrenos as T


@pytest.fixture(autouse=True)
def rm_y_v(monkeypatch):
    monkeypatch.setattr(normalize, "REGIONES", {"RM", "V"})


YAPO = """<div>
<a href="/bienes-raices-venta-de-propiedades-lotes-y-terrenos/terreno-5-000-m2-buin-sector-el-recurso/33384030" class="item-card-link">
<span class="card_price"> $ 150.000.000</span><p class="card_subtitle">Región Metropolitana, Buin</p>
<div class="card_specs"><span class="card_spec">5.000 m²</span></div><h3 class="card_title">Terreno 5.000 M2 Buin, Sector El Recurso</h3></a>
<a href="/bienes-raices-venta-de-propiedades-lotes-y-terrenos/se-vende-amplio-sitio-doble-2-sitios-en-uno-en-san-ramon/33072268" class="item-card-link">
<span class="card_price"> $ 150.000.000</span><p class="card_subtitle">Región Metropolitana, San Ramón</p>
<div class="card_specs"><span class="card_spec">1 Dormitorio</span><span class="card_spec">81 m²</span><span class="card_spec">466 m²</span></div>
<h3 class="card_title">Se Vende Amplio Sitio Doble (2 Sitios En Uno) En San Ramón</h3></a>
<a href="/bienes-raices-venta-de-propiedades-fincas/parcelas-de-5-000-m-en-venta-proyecto-lo-martinez-isla-de-maipo/33219336" class="item-card-link">
<span class="card_price">UF 2.990</span><p class="card_subtitle">Región Metropolitana, Isla de Maipo</p>
<div class="card_specs"><span class="card_spec">1 m²</span><span class="card_spec">5.000 m²</span></div>
<h3 class="card_title">Parcelas De 5.000 M² En Venta | Proyecto Lo Martínez</h3></a>
<a href="/bienes-raices-venta-de-propiedades-lotes-y-terrenos/parcela-en-el-convento-santo-domingo-v-region/32779764" class="item-card-link">
<span class="card_price"> $ 38.000.000</span><p class="card_subtitle">Valparaíso, Santo Domingo</p>
<div class="card_specs"><span class="card_spec">5.000 m²</span></div><h3 class="card_title">Parcela En El Convento, Santo Domingo V Region</h3></a>
</div>"""


def test_yapo_terrenos():
    t, s, p, v = T.YapoTerrenos(client=None).parse_search(YAPO, "https://www.yapo.cl/bienes-raices-venta-de-propiedades-lotes-y-terrenos/region-metropolitana")
    assert (t.property_type, t.comuna, t.area_total_m2, t.price) == ("terreno", "Buin", 5000, 150_000_000)
    assert (s.property_type, s.area_total_m2, s.area_useful_m2) == ("sitio", 466, 81)
    assert (p.property_type, p.area_total_m2, p.area_useful_m2, p.currency) == ("parcela", 5000, None, "UF")
    assert (v.property_type, v.comuna) == ("parcela", "Santo Domingo")


CP = """<div>
<div class="clp-list-search-card-layout"><a href="/ver-publicacion/venta/melipilla/terreno-agricola/union-de-codigua-melipilla/154083026">
<span>Terreno Agrícola Operativo 4 Ha con Casa y Galpón.</span></a>
<div><span class="clp-value-container">$ 385.000.000</span></div>
<span class="clp-feature-description">Terreno:</span><span class="clp-feature-value">4 ha</span></div>
<div class="clp-list-search-card-layout"><a href="/ver-publicacion/venta/limache/parcela/san-alfonso-550/151592592"><span>Limache, San Alfonso 550</span></a>
<div><span class="clp-value-container">$ 48.000.000</span></div>
<span class="clp-feature-description">Superficie Construida:</span><span class="clp-feature-value">1 m²</span>
<span class="clp-feature-description">Terreno:</span><span class="clp-feature-value">5.000 m²</span></div>
<div class="clp-list-search-card-layout"><a href="/ver-publicacion/venta/penaflor/sitio/manuel-rojas-esquina-vicuna-mackenna/153120883"><span>Peñaflor, Manuel Rojas Esquina</span></a>
<div><span class="clp-value-container">UF 9.000</span></div>
<span class="clp-feature-description">Terreno:</span><span class="clp-feature-value">313 m²</span></div>
</div>"""


def test_chilepropiedades_terrenos():
    a, p, s = T.ChilepropiedadesTerrenos(client=None).parse_search(CP, "https://chilepropiedades.cl/propiedades/venta/terreno/region-metropolitana-de-santiago-rm/0")
    assert a.url == "https://chilepropiedades.cl/ver-publicacion/venta/melipilla/terreno-agricola/union-de-codigua-melipilla/154083026"
    assert (a.property_type, a.comuna, a.area_total_m2) == ("terreno", "Melipilla", 40_000)
    assert a.title.startswith("Terreno agrícola en venta")
    assert (p.property_type, p.comuna, p.area_total_m2, p.area_useful_m2) == ("parcela", "Limache", 5000, None)
    assert (s.property_type, s.comuna, s.area_total_m2, s.currency) == ("sitio", "Peñaflor", 313, "UF")


CP_REAL = """<div class="position-relative d-sm-flex clp-list-search-card-layout"> <div class="clp-search-image-container"> <a href="/ver-publicacion/venta/casablanca/terreno/casablanca-el-pangue-curacavi-sector-casa/139160800" class="clp-listing-image-link"> <picture><img src="/imagenes/publicacion/0/2446.jpeg" alt="Terreno en venta"></picture> </a> </div>
<div class="clp-publication-element-description-container"> <h3 class="sub-codigo-data">Venta / Terreno / Casablanca</h3>
<a class="d-block text-ellipsis clp-big-value" href="/ver-publicacion/venta/casablanca/terreno/casablanca-el-pangue-curacavi-sector-casa/139160800"> <span class="clp-value-container" valueunit="3">UF</span> <span class="clp-value-container" value="2000.0" valueunit="3">2.000</span> </a>
<h2 class="publication-title-list"> <a href="/ver-publicacion/venta/casablanca/terreno/casablanca-el-pangue-curacavi-sector-casa/139160800"> <span>Parcela de Agrado en Condominio Residencial Casablanca</span> </a> </h2>
<span class="clp-feature-description">Terreno:</span> <span class="clp-feature-value">6.114 m²</span>
<div class="clp-publication-summary">Gran terreno con facil acceso y vista a los viñedos, con red de agua y de luz.</div></div></div>
<div class="position-relative d-sm-flex clp-list-search-card-layout"><a href="/ver-publicacion/venta/casablanca/terreno/melosilla/84694648" class="clp-listing-image-link"></a>
<a class="clp-big-value" href="/ver-publicacion/venta/casablanca/terreno/melosilla/84694648"><span class="clp-value-container" valueunit="1">$</span> <span class="clp-value-container" value="6.0E7">60.000.000</span></a>
<h2 class="publication-title-list"><a href="/ver-publicacion/venta/casablanca/terreno/melosilla/84694648"><span>Casablanca, Melosilla</span></a></h2>
<span class="clp-feature-description">Terreno:</span> <span class="clp-feature-value">5.000 m²</span></div>"""


def test_chilepropiedades_tarjeta_real():
    p, t = T.ChilepropiedadesTerrenos(client=None).parse_search(CP_REAL, "https://chilepropiedades.cl/propiedades/venta/terreno/v-region-de-valparaiso/2")
    assert (p.property_type, p.comuna, p.area_total_m2, p.price, p.currency) == ("parcela", "Casablanca", 6114, 2000, "UF")
    assert p.title == "Parcela de Agrado en Condominio Residencial Casablanca"
    assert (t.property_type, t.title, t.price) == ("terreno", "Terreno en venta, Melosilla", 60_000_000)


def test_superficie_y_tipo():
    assert T.superficie_m2("1,5 hectáreas") == 15_000
    assert T.superficie_m2("6.052,86 m²") == pytest.approx(6052.86)
    assert T.tipo_terreno("Lote en condominio") == "sitio"
    assert T.tipo_terreno("Venta Industrial 190.000 M2 Curacaví") == "terreno"


def test_precios_terreno():
    run.configurar("terrenos")
    try:
        malo = {"price": 90_000_000, "currency": "UF"}; run.fix_price_terreno(malo)
        assert malo["price"] is None
        uf = {"price": 4500, "currency": "CLP"}; run.fix_price_terreno(uf)
        assert uf["currency"] == "UF"
        grande = {"price": 361_000, "currency": "UF"}; run.fix_price_terreno(grande)
        assert grande["price"] == 361_000
        assert run.LISTINGS.as_posix().endswith("docs/terrenos/data/listings.json")
    finally:
        run.configurar("arriendos")
