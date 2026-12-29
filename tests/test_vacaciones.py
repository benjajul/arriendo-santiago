"""Vacaciones en el litoral central (HTML recortado de páginas reales, 29-dic-2026)."""
import pytest

from scraper import normalize, run
from scraper.sources import vacaciones as V


@pytest.fixture(autouse=True)
def litoral(monkeypatch):
    monkeypatch.setattr(normalize, "REGIONES", {"V", "VI"})


def card(href, price, sub, specs, title, desc):
    sp = "".join(f'<span class="card_spec">{s}</span>' for s in specs)
    return (f'<a href="{href}" class="item-card-link"><span class="card_price"> {price}</span><p class="card_subtitle">{sub}</p>'
            f'<div class="card_specs">{sp}</div><h3 class="card_title">{title}</h3><p class="card_description">{desc}</p></a>')


YAPO = "<div>" + "".join([
    card("/bienes-raices-alquiler-vacaciones/feriados-y-fines-de-semana-depto-10-personas-frente-a-playa-amarilla/31133960", "$ 150.000",
         "Valparaíso, Concón", ["4 Dormitorios", "3 Baños"], "Feriados Y Fines De Semana Depto 10 Personas Frente A Playa Amarilla",
         "Hermoso depto para 10 personas. Cuenta con 4 dormitorios 3 baños. Completamente equipado, frente a la playa amarilla"),
    card("/bienes-raices-alquiler-casas-de-playa/arriendo-casa-familiar-de-veraneo-laguna-de-zapallar-8-personas/33280843", "$ 120.000",
         "Valparaíso, Zapallar", ["3 Dormitorios", "2 Baños", "120 m²"], "Arriendo Casa Familiar De  Veraneo Laguna De Zapallar 8 Personas",
         "Se arrienda casa de veraneo en Laguna de Zapallar, a 3 cuadras de la playa. Tarifas: Enero: $3.720.000 mensual ($120.000 por noche)"),
    card("/bienes-raices-alquiler-casas-de-playa/hermosa-cabana-ubicada-cercana-al-rio-rapel/33292023", "$ 600.000",
         "O'Higgins, Navidad", ["3 Dormitorios", "1 Baños", "55 m²"], "Hermosa Cabaña Ubicada Cercana Al Rio Rapel",
         "Hermosa cabaña ubicada cercana al Rio Rapel y a La Boca de Navidad."),
    card("/bienes-raices-alquiler-vacaciones/casa-en-lago-rapel-con-piscina-y-salida-al-lago-para-10-personas/32873736", "$ 110.000",
         "O'Higgins, Las Cabras", ["4 Dormitorios", "3 Baños"], "Casa En Lago Rapel Con Piscina", "Condominio con piscina"),
    card("/bienes-raices-alquiler-vacaciones/casa-en-pichilemu/26861487", "$ 100.000", "O'Higgins, Pichilemu", ["4 Dormitorios", "2 Baños"],
         "Casa En Pichilemu", "Se arrienda casa en Pichilemu, céntrica, con quincho y estacionamiento"),
]) + "</div>"


def test_yapo_vacaciones():
    items = V.YapoVacaciones(client=None).parse_search(YAPO, "https://www.yapo.cl/bienes-raices-alquiler-vacaciones/valparaiso")
    assert [it.comuna for it in items] == ["Concón", "Zapallar", "Navidad", "Pichilemu"]   # Las Cabras no es litoral
    d, z, c, p = items
    assert (d.property_type, d.guests, d.price_period, d.sea_view, d.bedrooms) == ("departamento", 10, "noche", True, 4)
    assert (z.property_type, z.guests, z.price_period, z.price) == ("casa", 8, "noche", 120_000)
    assert (c.property_type, c.price_period) == ("cabaña", "mes")
    assert p.bbq is True and p.property_type == "casa"


CP = """<div>
<div class="clp-list-search-card-layout"><a href="/ver-publicacion/arriendo-diario/concon/departamento/maroto-1440/148741222">x</a>
<a class="clp-big-value" href="/ver-publicacion/arriendo-diario/concon/departamento/maroto-1440/148741222"><span class="clp-value-container">$</span> <span class="clp-value-container">80.000</span></a>
<h2 class="publication-title-list"><a href="/ver-publicacion/arriendo-diario/concon/departamento/maroto-1440/148741222"><span>Arriendo Diario Departamento Amoblado Vista Al Mar Primera Linea</span></a></h2>
<span class="clp-feature-description">Habitaciones:</span><span class="clp-feature-value">1</span>
<span class="clp-feature-description">Baños:</span><span class="clp-feature-value">1</span></div>
<div class="clp-list-search-card-layout"><a href="/ver-publicacion/arriendo-diario/el-tabo/casa/carmencitas-500-isla-negra/122488711">x</a>
<a class="clp-big-value" href="/ver-publicacion/arriendo-diario/el-tabo/casa/carmencitas-500-isla-negra/122488711"><span class="clp-value-container">$</span> <span class="clp-value-container">49.000</span></a>
<h2 class="publication-title-list"><a href="/ver-publicacion/arriendo-diario/el-tabo/casa/carmencitas-500-isla-negra/122488711"><span>El Tabo, carmencitas 500 isla negra</span></a></h2>
<span class="clp-feature-description">Habitaciones:</span><span class="clp-feature-value">2</span></div>
<div class="clp-list-search-card-layout"><a href="/ver-publicacion/arriendo-diario/quilpue/casa/x/122488799">x</a>
<a class="clp-big-value" href="/ver-publicacion/arriendo-diario/quilpue/casa/x/122488799"><span class="clp-value-container">$</span> <span class="clp-value-container">49.000</span></a></div>
</div>"""


def test_chilepropiedades_vacaciones():
    d, c = V.ChilepropiedadesVacaciones(client=None).parse_search(CP, "https://chilepropiedades.cl/propiedades/arriendo-diario/departamento/v-region-de-valparaiso/0")
    assert d.url == "https://chilepropiedades.cl/ver-publicacion/arriendo-diario/concon/departamento/maroto-1440/148741222"
    assert (d.comuna, d.property_type, d.price, d.price_period, d.sea_view) == ("Concón", "departamento", 80_000, "noche", True)
    assert (c.comuna, c.property_type, c.title) == ("El Tabo", "casa", "Casa por día, carmencitas 500 isla negra")


def test_comunas_vi_y_alias():
    assert normalize.comuna_from_text("Arriendo en Punta de Lobos") == "Pichilemu"
    assert normalize.comuna_from_text("Cabaña en Matanzas") == "Navidad"
    assert normalize.comuna_from_text("Depto en Reñaca") == "Viña del Mar"


def test_precio_vacaciones():
    run.configurar("vacaciones")
    try:
        caro = {"price": 3_720_000, "currency": "CLP", "price_period": "noche"}; run.fix_price_vacaciones(caro)
        assert caro["price"] is None
        mes = {"price": 3_720_000, "currency": "CLP", "price_period": "mes"}; run.fix_price_vacaciones(mes)
        assert mes["price"] == 3_720_000
    finally:
        run.configurar("arriendos")
