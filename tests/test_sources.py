"""Pruebas de los parsers con HTML recortado de las páginas reales (dic. 2026)."""
from scraper.models import Listing
from scraper.sources.chilepropiedades import Chilepropiedades
from scraper.sources.portalinmobiliario import PortalInmobiliario, slug
from scraper.sources.yapo import Yapo

PI_CARDS = """<ol>
<li class="ui-search-layout__item"><div class="poly-card"><div class="poly-card__portada">
<img class="poly-component__picture" src="https://http2.mlstatic.com/D_NQ_NP_2X_1-MLC1-E-x.webp"></div>
<div class="poly-card__content"><span class="poly-price__prefix">Desde</span>
<h3 class="poly-component__title-wrapper"><a href="https://portalinmobiliario.com/MLC-2231324083-edificio-centro-oriente-_JM#polycard_client=search" class="poly-component__title">Edificio Centro Oriente</a></h3>
<div class="poly-component__price"><span class="andes-money-amount"><span class="andes-money-amount__currency-symbol">UF</span><span class="andes-money-amount__fraction">7</span><span class="andes-money-amount__cents">35</span></span></div>
<ul class="poly-attributes_list"><li class="poly-attributes_list__item">Estudio a 2 dormitorios</li><li class="poly-attributes_list__item">1 a 2 baños</li><li class="poly-attributes_list__item">26 - 52 m² útiles</li></ul>
<span class="poly-component__location">Av. Vicuña Mackenna 679, Santiago, Ñuñoa, Barrio Diez De Julio, Santiago</span>
<span class="poly-component__available-units">5 unidades disponibles</span></div></div></li>
<li class="ui-search-layout__item"><div class="poly-card"><div class="poly-card__content">
<h3><a href="https://portalinmobiliario.com/MLC-4754163888-oportunidad-disponibilidad-inmediata-_JM#x" class="poly-component__title">Oportunidad, Disponibilidad Inmediata</a></h3>
<span class="andes-money-amount"><span class="andes-money-amount__currency-symbol">$</span><span class="andes-money-amount__fraction">950.000</span></span>
<ul><li class="poly-attributes_list__item">2 dormitorios</li><li class="poly-attributes_list__item">2 baños</li><li class="poly-attributes_list__item">75 m² útiles</li></ul>
<span class="poly-component__location">Federico Froebel 1800, Providencia, Pedro De Valdivia, Providencia</span></div></div></li>
</ol>"""

PI_DETAIL = """<html><head><script type="application/ld+json">{"name":"Oportunidad, Disponibilidad  Inmediata","image":"https://http2.mlstatic.com/x.webp","offers":{"price":950000,"@type":"Offer","priceCurrency":"CLP"},"@type":"Product"}</script></head>
<body><h1>Oportunidad, Disponibilidad Inmediata</h1><table>
<tr><th>Superficie total</th><td>85 m²</td></tr><tr><th>Superficie útil</th><td>75 m²</td></tr>
<tr><th>Superficie de terraza</th><td>10 m²</td></tr><tr><th>Admite mascotas</th><td>Sí</td></tr>
<tr><th>Bodegas</th><td>1</td></tr><tr><th>Número de piso de la unidad</th><td>3</td></tr>
<tr><th>Orientación</th><td>SP</td></tr><tr><th>Gastos comunes</th><td>190.000 CLP</td></tr>
<tr><th>Amoblado</th><td>No</td></tr><tr><th>Calefacción</th><td>Sí</td></tr>
<tr><th>Con conexión para lavarropas</th><td>Sí</td></tr><tr><th>Cocina</th><td>Sí</td></tr></table>
<div class="ui-pdp-description__content">Linda terraza, cocina americana, cuenta con calefacción.</div>
<script>{"latitude":"-33.4327348","longitude":"-70.612408"}</script></body></html>"""


def test_portalinmobiliario_cards():
    src = PortalInmobiliario(client=None)
    a, b = src.parse_search(PI_CARDS, "https://www.portalinmobiliario.com/arriendo/departamento/providencia-metropolitana")
    assert a.url == "https://www.portalinmobiliario.com/MLC-2231324083-edificio-centro-oriente-_JM"
    assert (a.source_id, a.price, a.currency) == ("MLC2231324083", 7.35, "UF")
    assert (a.bedrooms, a.bathrooms, a.area_useful_m2, a.project_units) == (0, 1, 26, 5)
    assert a.comuna == "Santiago" and a.address == "Av. Vicuña Mackenna 679"
    assert a.images[0].startswith("https://http2.mlstatic.com/")
    assert (b.price, b.currency, b.bedrooms, b.comuna) == (950000, "CLP", 2, "Providencia")


def test_portalinmobiliario_detail():
    src = PortalInmobiliario(client=None)
    it = src.parse_search(PI_CARDS, "https://x")[1]
    src.parse_detail(PI_DETAIL, it)
    assert (it.lat, it.lon) == (-33.4327348, -70.612408)
    assert it.terrace and it.washer_connection and it.pets_allowed and it.storage
    assert it.furnished is False and it.floor == 3 and it.common_expenses_clp == 190000
    assert it.orientation == "surponiente" and it.heating == "sí (tipo no especificado)"
    assert it.kitchen_type == "americana" and it.detail_fetched
    assert it.area_total_m2 == 85


def test_slug():
    assert slug("Ñuñoa") == "nunoa" and slug("Pedro Aguirre Cerda") == "pedro-aguirre-cerda"


YAPO_LIST = """<div><a href="/bienes-raices-alquiler-apartamentos/departamento-con-vista-despejada-moderno-estacionamiento-y-bodega/33316685" target="_blank" class="block h-full w-full item-card-link">
<img src="https://photos.encuentra24.com/t_or_fh_m/f_auto/v1/cl/33/31/66/85/33316685_26e533c">
<span class="card_price text-[20px]">$ 260.000</span><span class="card_commonExpenses text-muted">+ $ 100.000 Gastos comunes</span>
<p class="card_subtitle mt-0.5">Región Metropolitana, Independencia</p>
<h3 class="card_title font-semibold">Departamento Con Vista Despejada, Moderno, Estacionamiento Y Bodega</h3>
<p class="card_description">LINDO Y MODERNO DEPARTAMENTO 2D 1B CON TERRAZA</p></a>
<a href="/bienes-raices-alquiler-apartamentos/region-metropolitana/map">Mapa</a></div>"""

YAPO_DETAIL = """<html><head><script type="application/ld+json">{"@context":"https://schema.org/","@type":"Product","description":"Lindo y moderno departamento en muy buen sector, cercano a locomoción y comercio. Cocina con logia.","offers":{"@type":"Offer","availableAtOrFrom":{"@type":"Place","address":{"@type":"PostalAddress","streetAddress":"Hipódromo Chile 1640, Recoleta, Independencia, Chile","addressLocality":"Independencia"}},"price":260000,"priceCurrency":"CLP","seller":{"@type":"Organization","name":"x","address":{"@type":"PostalAddress","streetAddress":"Otra 1","addressLocality":"Providencia"}}},"name":"Departamento con vista despejada"}</script></head>
<body><div class="flex"><div><span>dormitorios</span><span>2</span></div><div><span>baños</span><span>1</span></div>
<div><span>área construida</span><span>40 m²</span></div><div><span>estacionamiento</span><span>1</span></div></div>
<script>"{\\"lat\\":-33.41266,\\"lon\\":-70.65709}"</script>
<iframe title="Mapa de la propiedad" src="https://www.google.com/maps/embed/v1/place?key=K&amp;q=-33.4070327%2C-70.6630814&amp;center=-33.4070327%2C-70.6630814&amp;zoom=14"></iframe></body></html>"""


def test_yapo_cards_and_detail():
    src = Yapo(client=None)
    items = src.parse_search(YAPO_LIST, "https://www.yapo.cl/bienes-raices-alquiler-apartamentos/region-metropolitana")
    assert len(items) == 1
    it = items[0]
    assert it.url == "https://www.yapo.cl/bienes-raices-alquiler-apartamentos/departamento-con-vista-despejada-moderno-estacionamiento-y-bodega/33316685"
    assert (it.source_id, it.price, it.common_expenses_clp, it.comuna) == ("33316685", 260000, 100000, "Independencia")
    assert it.terrace is True
    src.parse_detail(YAPO_DETAIL, it)
    assert (it.lat, it.lon) == (-33.4070327, -70.6630814)
    assert (it.bedrooms, it.bathrooms, it.area_useful_m2, it.parking) == (2, 1, 40, 1)
    assert it.address == "Hipódromo Chile 1640, Recoleta, Independencia"
    assert it.washer_connection is True and "locomoción" in it.description


CP_LIST = """<div class="position-relative d-sm-flex clp-list-search-card-layout">
<a href="/ver-publicacion/arriendo-mensual/santiago/departamento/general-jofre-375/150883734"><img src="https://chilepropiedades.cl/imagenes/publicacion/0/60aadcd1.jpeg"></a>
<h3 class="sub-codigo-data">ARRIENDO MENSUAL / DEPARTAMENTO / SANTIAGO</h3>
<a href="/ver-publicacion/arriendo-mensual/santiago/departamento/general-jofre-375/150883734"><span class="clp-value-container">$</span> <span class="clp-value-container">600.000</span></a>
<a href="/ver-publicacion/arriendo-mensual/santiago/departamento/general-jofre-375/150883734"><span>Santiago, General Jofré 375</span></a>
<span class="clp-feature-description">Habitaciones:</span><span class="clp-feature-value">2</span>
<span class="clp-feature-description">Baños:</span><span class="clp-feature-value">2</span>
<span class="clp-feature-description">Terreno:</span><span class="clp-feature-value">50 m²</span>
<span class="clp-feature-description">Estacionamientos:</span><span class="clp-feature-value">1</span>
<div class="clp-publication-summary">SE ARRIENDA DEPARTAMENTO AMOBLADO</div></div>"""

CP_DETAIL = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"RealEstateListing","name":"Depto amoblado General Jofré","description":"Se arrienda departamento amoblado con conexión para lavadora.","about":{"@type":"Apartment","address":{"streetAddress":"General Jofré 375","addressLocality":"Santiago"},"floorSize":{"@type":"QuantitativeValue","value":48,"unitText":"m2"},"additionalProperty":[{"@type":"PropertyValue","name":"Superficie útil","value":"48 m2"},{"@type":"PropertyValue","name":"Gastos comunes","value":"115000.0"}]},"offers":{"@type":"Offer","price":"600000","priceCurrency":"CLP"},"seller":{"@type":"RealEstateAgent","name":"x"}},{"@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","name":"Chilepropiedades"}]}]}</script></head>
<body><div class="clp-publication-detail-main">Piso 6. Orientación norte.</div>
<script>var publicationLocation = [ -33.4462, -70.6331 ];</script></body></html>"""


def test_chilepropiedades_cards_and_detail():
    src = Chilepropiedades(client=None)
    items = src.parse_search(CP_LIST, "https://chilepropiedades.cl/propiedades/arriendo-mensual/departamento/region-metropolitana-de-santiago-rm/1")
    assert len(items) == 1
    it = items[0]
    assert it.url.endswith("/ver-publicacion/arriendo-mensual/santiago/departamento/general-jofre-375/150883734")
    assert (it.price, it.comuna, it.address, it.bedrooms, it.bathrooms, it.parking) == (600000, "Santiago", "General Jofré 375", 2, 2, 1)
    assert it.area_useful_m2 is None and it.furnished is True
    src.parse_detail(CP_DETAIL, it)
    assert it.title == "Depto amoblado General Jofré"
    assert (it.lat, it.lon, it.area_useful_m2, it.common_expenses_clp) == (-33.4462, -70.6331, 48, 115000)
    assert it.floor == 6 and it.washer_connection is True and it.orientation == "norte"
