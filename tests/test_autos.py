"""Pruebas del scraper de autos (sin red)."""
import json

from scraper.autos import extract as ax
from scraper.autos.base import clean_price, price_from_text
from scraper.autos.models import Car
from scraper.autos.run import mark_duplicates, reference_prices
from scraper.autos.sitemaps import is_index, locs
from scraper.autos.sources import Chileautos, Kavak, MercadoLibreAutos, YapoAutos


class FakeClient:
    def __init__(self, pages=None):
        self.pages = pages or {}

    def get(self, url):
        return None


def test_text_rules():
    t = "Toyota Yaris 1.5 GLi Sport 2019, 85.000 km, mecánico, bencina. Único dueño, mantenciones en la marca, sin choques. Recibo auto en parte de pago"
    assert ax.year(t) == 2019 and ax.km(t) == 85000
    assert ax.transmission(t) == "manual" and ax.fuel(t) == "bencina"
    assert ax.engine_l(t) == 1.5
    assert ax.brand_from_text(t) == "Toyota"
    assert ax.split_title("Toyota Yaris 1.5 GLi Sport 2019", "Toyota") == ("Yaris", "1.5 GLi Sport")
    c = Car("x", "1", "https://x", title="Toyota Yaris 1.5 GLi Sport 2019")
    ax.enrich(c, t)
    assert c.single_owner is True and c.owners == 1
    assert c.maintenance_ok is True and c.crashed is False and c.trade_in is True
    assert c.condition == "usado" and c.model == "Yaris"


def test_text_rules_more():
    assert ax.km("120 mil kms") == 120000
    assert ax.km("0 km, entrega inmediata") == 0
    assert ax.transmission("Automática CVT") == "automática"
    assert ax.fuel("Hyundai Tucson 2.0 CRDi") == "diésel"
    assert ax.fuel("Toyota RAV4 Hybrid") == "híbrido"
    assert ax.traction("Hilux 2.4 4x4 doble cabina") == "4x4"
    assert ax.body("Hilux 2.4 4x4 doble cabina") == "pick-up"
    assert ax.brand_from_text("Mercedes Benz C200") == "Mercedes-Benz"
    assert ax.brand_from_text("VW Gol 1.6") == "Volkswagen"
    assert ax.seller_type("Automotora Los Leones") == "automotora"
    assert ax.owners("segundo dueño") == (False, 2)
    c = Car("x", "1", "u")
    ax.enrich(c, "no tiene aire acondicionado, con cámara de retroceso")
    assert c.air_conditioning is False and c.rear_camera is True


def test_prices():
    assert price_from_text("$ 12.990.000") == (12990000, "CLP")
    assert price_from_text("$ | 8.500.000 | 2018") == (8500000, "CLP")
    assert price_from_text("Precio: 9,5 millones") == (9500000, "CLP")
    assert clean_price(12990, "CLP") == 12990000          # escrito en miles
    assert clean_price(150, "CLP") is None
    assert clean_price(9_000_000, "CLP") == 9_000_000


LD_PAGE = """<html><head><script type="application/ld+json">{
 "@context":"https://schema.org","@type":"Car","name":"Mazda CX-5 2.0 R 2WD 2021",
 "url":"https://www.chileautos.cl/vehiculos/detalles/2021-mazda-cx-5/CL-AD-17123456/",
 "brand":{"@type":"Brand","name":"Mazda"},"model":"CX-5","vehicleModelDate":"2021",
 "mileageFromOdometer":{"@type":"QuantitativeValue","value":"42000","unitCode":"KMT"},
 "fuelType":"Bencina","vehicleTransmission":"Automática","bodyType":"SUV","color":"Gris",
 "vehicleEngine":{"engineDisplacement":{"value":"1998","unitCode":"CMQ"}},
 "offers":{"@type":"Offer","price":"18990000","priceCurrency":"CLP","itemCondition":"https://schema.org/UsedCondition",
   "seller":{"@type":"AutoDealer","name":"Automotora Andes"}},
 "image":["https://img.x/1.jpg"]}</script></head>
<body><h1>Mazda CX-5</h1><table><tr><th>Puertas</th><td>5</td></tr><tr><th>Tracción</th><td>4x2</td></tr></table>
<div class="description">Único dueño, mantenciones al día en concesionario. Permiso de circulación al día.</div></body></html>"""


def test_jsonld_detail():
    src = Chileautos(FakeClient())
    car = src.new_car("https://www.chileautos.cl/vehiculos/detalles/2021-mazda-cx-5/CL-AD-17123456/?x=1")
    assert car.source_id == "CL-AD-17123456"
    src.parse_detail(LD_PAGE, car)
    car = src.finish(car)
    assert (car.brand, car.model, car.year, car.km) == ("Mazda", "CX-5", 2021, 42000)
    assert car.fuel == "bencina" and car.transmission == "automática" and car.body_original == "SUV" and car.body is None
    assert car.engine_l == 2.0 and car.doors == 5 and car.traction == "4x2"
    assert car.price_clp == 18990000 and car.condition == "usado"
    assert car.seller_type == "automotora" and car.seller == "Automotora Andes"
    assert car.single_owner and car.maintenance_ok and car.papers_ok
    assert car.images == ["https://img.x/1.jpg"]


CARD_PAGE = """<html><body><ul>
<li class="x1"><a href="/autos-usados/kia-morning-2017/88123456"><img src="https://img.yapo/1.jpg"><h3>Kia Morning 1.2 EX 2017</h3></a>
  <div><span>$ 5.990.000</span><span>2017</span><span>78.000 km</span><span>Manual</span><span>Bencina</span><span>Maipú, Región Metropolitana</span></div></li>
<li class="x1"><a href="/autos-usados/ford-ranger-xlt/88999999"><h3>Ford Ranger XLT 3.2 4x4 doble cabina</h3></a>
  <div><span>$ 21.500.000</span><span>2020</span><span>110.000 km</span><span>Diésel</span><span>Automotora Sur</span></div></li>
<li><a href="/ayuda">Ayuda</a></li></ul></body></html>"""


def test_cards_generic():
    src = YapoAutos(FakeClient())
    cars = {c.source_id: src.finish(c) for c in src.parse_search(CARD_PAGE, "https://www.yapo.cl/autos-usados")}
    assert set(cars) == {"88123456", "88999999"}
    k = cars["88123456"]
    assert k.url == "https://www.yapo.cl/autos-usados/kia-morning-2017/88123456"
    assert (k.brand, k.model, k.year, k.km, k.price_clp) == ("Kia", "Morning", 2017, 78000, 5990000)
    assert k.transmission == "manual" and k.fuel == "bencina" and k.images == ["https://img.yapo/1.jpg"]
    assert (k.region, k.city) == ("Metropolitana", "Maipú")
    f = cars["88999999"]
    assert f.fuel == "diésel" and f.traction == "4x4" and f.seller_type == "automotora"
    assert f.body is None and f.body_original is None   # la carrocería ya no sale del texto: la decide el clasificador


NEXT_PAGE = """<html><body><script id="__NEXT_DATA__" type="application/json">""" + json.dumps({
    "props": {"pageProps": {"cars": [
        {"id": 123456, "make": "Toyota", "model": "Corolla", "version": "1.8 XEI CVT", "year": 2022,
         "mileage": 30500, "price": {"amount": 17490000, "currency": "CLP"},
         "url": "/cl/usado/toyota-corolla-1-8-xei-2022-123456", "transmission": "Automática",
         "images": [{"url": "https://img.kavak/1.jpg"}]}]}}}) + """</script></body></html>"""


def test_next_data():
    src = Kavak(FakeClient())
    cars = src.parse_search(NEXT_PAGE, "https://www.kavak.com/cl/seminuevos")
    assert len(cars) == 1
    c = src.finish(cars[0])
    assert c.url == "https://www.kavak.com/cl/usado/toyota-corolla-1-8-xei-2022-123456"
    assert (c.brand, c.model, c.version, c.year, c.km, c.price_clp) == ("Toyota", "Corolla", "1.8 XEI CVT", 2022, 30500, 17490000)
    assert c.condition == "seminuevo" and c.transmission == "automática"


ML_PAGE = """<html><body><ol><li class="ui-search-layout__item"><div class="poly-card">
<img class="poly-component__picture" src="https://http2.mlstatic.com/a.jpg">
<a class="poly-component__title" href="https://auto.mercadolibre.cl/MLC-1234567890-chevrolet-sail-15-ls-2019-_JM#position=1">Chevrolet Sail 1.5 Ls</a>
<div class="poly-component__price"><span class="andes-money-amount__currency-symbol">$</span><span class="andes-money-amount__fraction">7.290.000</span></div>
<ul class="poly-attributes_list"><li class="poly-attributes_list__item">2019</li><li class="poly-attributes_list__item">64.000 Km</li></ul>
<span class="poly-component__location">Providencia - RM (Metropolitana)</span></div></li></ol></body></html>"""


def test_mercadolibre_card():
    src = MercadoLibreAutos(FakeClient())
    cars = src.parse_search(ML_PAGE, "https://autos.mercadolibre.cl/chevrolet/")
    assert len(cars) == 1
    c = src.finish(cars[0])
    assert c.source_id == "MLC1234567890" and c.url.endswith("_JM")
    assert (c.brand, c.model, c.year, c.km, c.price_clp) == ("Chevrolet", "Sail", 2019, 64000, 7290000)


def test_sitemaps():
    idx = "<sitemapindex><sitemap><loc>https://x/a.xml</loc></sitemap></sitemapindex>"
    assert is_index(idx) and locs(idx) == ["https://x/a.xml"]
    assert locs("<urlset><url><loc> https://x/p?a=1&amp;b=2 </loc></url></urlset>") == ["https://x/p?a=1&b=2"]


def test_reference_and_duplicates():
    rows = [{"key": f"y:{i}", "source": "yapo", "url": f"u{i}", "brand": "Kia", "model": "Morning",
             "year": 2017, "km": 70000 + i * 5000, "price_clp": p} for i, p in enumerate([5e6, 6e6, 7e6, 8e6])]
    rows.append({"key": "ml:1", "source": "mercadolibre", "url": "m1", "brand": "Kia", "model": "Morning 1.2",
                 "year": 2017, "km": 70000, "price_clp": 5_020_000})
    from scraper.autos.carrocerias import classify_all
    classify_all(rows)                         # normaliza el modelo: "Morning 1.2" -> "Morning"
    reference_prices(rows)
    assert rows[0]["ref_price"] == 6_000_000 and rows[0]["ref_n"] == 5 and rows[0]["ref_conf"] == "limitada"
    assert rows[0]["ref_p25"] <= rows[0]["ref_price"] <= rows[0]["ref_p75"]
    mark_duplicates(rows)
    assert rows[0]["also_in"] == [{"source": "mercadolibre", "url": "m1"}]
    assert rows[-1]["also_in"] == [{"source": "yapo", "url": "u0"}]
    assert "also_in" not in rows[1]


class PagesClient:
    """Cliente falso: entrega HTML/XML guardado por URL."""
    def __init__(self, pages):
        self.pages = pages

    def get(self, url):
        if url not in self.pages:
            return None
        body = self.pages[url]
        return type("R", (), {"text": body, "content": body.encode()})()


def test_dealer_site_follows_links_and_catalog():
    from scraper.autos.sources import SOURCES
    Autocorp, Derco = SOURCES["autocorp"], SOURCES["derco"]
    v1 = """<html><head><title>Volkswagen Tera Highline 1.0tsi AT 2026</title></head><body>
      <h1>Volkswagen Tera Highline 1.0tsi AT</h1><p class="price">$15.990.000</p>
      <ul><li>Año: 2026</li><li>Kilometraje: 10.045 km</li><li>Transmisión: Automática</li></ul>
      <a href="/vehicles/14426">Suzuki Jimny 2023</a></body></html>"""
    v2 = """<html><body><h1>Suzuki Jimny 1.5 GLX 4x4</h1><div class="precio">$ 14.490.000</div>
      <dl><dt>Año</dt><dd>2023</dd><dt>Kilómetros</dt><dd>38.000</dd></dl></body></html>"""
    pages = {
        "https://www.autocorp.cl/": '<a href="/vehicles/18896">Tera</a>',
        "https://www.autocorp.cl/sitemap.xml": "<urlset><url><loc>https://www.autocorp.cl/vehicles/18896</loc></url></urlset>",
        "https://www.autocorp.cl/vehicles/18896": v1,
        "https://www.autocorp.cl/vehicles/14426": v2,
    }
    cars = {c.source_id: c for c in Autocorp(PagesClient(pages)).run()}
    assert set(cars) == {"18896", "14426"}
    t, j = cars["18896"], cars["14426"]
    assert (t.brand, t.year, t.km, t.price_clp, t.transmission) == ("Volkswagen", 2026, 10045, 15990000, "automática")
    assert (j.brand, j.model, j.year, j.km, j.price_clp, j.traction) == ("Suzuki", "Jimny", 2023, 38000, 14490000, "4x4")
    assert t.seller == "Autocorp Seminuevos" and t.seller_type == "automotora"

    cat = """<html><head><meta name="description" content="Suzuki Celerio desde $8.890.000 – $11.790.000. 2 versiones disponibles.">
      <meta property="og:title" content="Suzuki Celerio"></head><body><h1>Suzuki Celerio</h1></body></html>"""
    pages = {"https://www.derco.cl/sitemap-vehicles.xml":
             "<urlset><url><loc>https://www.derco.cl/auto/suzuki/celerio</loc></url></urlset>",
             "https://www.derco.cl/auto/suzuki/celerio": cat}
    (c,) = Derco(PagesClient(pages)).run()
    assert c.catalog and c.condition == "nuevo" and c.km == 0
    assert (c.brand, c.model, c.price_clp, c.price_max_clp) == ("Suzuki", "Celerio", 8890000, 11790000)


def test_chileautos_seller_and_ml_store_pages():
    page = """<div><a href="/vehiculos/detalles/2024-changan-uni-t/CL-AD-1234567/">2024 Changan Uni-T</a>
      <p>1.5 LUXURY AT</p><p>$14.890.000</p><p>CLP</p><p>SUV</p><p>Automática</p><p>Bencina</p><p>27.670 km</p>
      <p>Automotora DERCO USADOS LAS CONDES / Vehículo Usado</p><p>Metropolitana de Santiago</p></div>"""
    src = Chileautos(FakeClient())
    (c,) = [src.finish(x) for x in src.parse_search(page, "https://www.chileautos.cl/automotoras/bravoautoslascondes")]
    assert c.seller == "DERCO USADOS LAS CONDES" and c.seller_type == "automotora" and c.condition == "usado"
    assert (c.brand, c.year, c.km, c.price_clp, c.region) == ("Changan", 2024, 27670, 14890000, "Metropolitana")

    ml = MercadoLibreAutos(FakeClient())
    stream = list(ml._pages("/toyota/_Tienda_all"))
    assert stream[0] == "https://autos.mercadolibre.cl/toyota/_Tienda_all"
    assert stream[1] == "https://autos.mercadolibre.cl/toyota/_Desde_49_Tienda_all"
    assert list(ml._pages("/toyota/"))[1] == "https://autos.mercadolibre.cl/toyota/_Desde_49"
    seller_page = ML_PAGE.replace('<span class="poly-component__location">', '<span class="poly-component__seller">KOVACS Usados</span><span class="poly-component__location">')
    (c,) = ml.parse_search(seller_page, "https://autos.mercadolibre.cl/chevrolet/")
    assert c.seller == "KOVACS Usados" and c.seller_type == "automotora"


# ---- Estructuras reales revisadas en el navegador (13 dic. 2026), recortadas ----
YAPO_REAL = """<div class="w-full flex flex-col gap-6"><a href="/autos-usados/jeep-liberty-3-7-aut-4x4-2011/32946258" target="_blank" class="block h-full w-full item-card-link">
<div class="card_container"><div class="card_layout"><div class="card_media"><img alt="JEEP LIBERTY" src="https://photos.encuentra24.com/t_or_fh_m/f_auto/v1/cl/32/94/62/58/32946258_1a14ca"></div>
<div class="card_details"><div class="card_content"><div class="card_companyName"><span>AUTOMOVILES EL GOLF</span></div>
<div class="card_priceRow"><span class="card_price"> <!-- -->$ 9.580.000</span></div>
<p class="card_subtitle">Región Metropolitana, Providencia</p>
<div class="card_specs"><span class="card_spec"><svg></svg>2011</span><span class="card_spec"><svg></svg>194.204 km</span><span class="card_spec"><svg></svg>Automática</span></div>
<h2 class="card_title">Jeep Liberty 3.7 Aut 4x4  2011</h2>
<p class="card_description">COLOR: NEGRO Tenemos un jeep liberty del año 2011, en excelente estado</p></div></div></div></div></a></div>
<div><a href="/autos-usados/citroen-c4-cactus-2019/33315772" class="block h-full w-full item-card-link"><div class="card_content">
<span class="card_price">$ 8.990.000</span><p class="card_subtitle">Región de Valparaíso, Viña del Mar</p>
<span class="card_spec">2019</span><span class="card_spec">61.000 km</span><span class="card_spec">Manual</span>
<h2 class="card_title">Citroen C4 Cactus 2019</h2></div></a></div>"""


def test_yapo_real_cards():
    src = YapoAutos(FakeClient())
    cars = {c.source_id: src.finish(c) for c in src.parse_search(YAPO_REAL, "https://www.yapo.cl/autos-usados")}
    j, c = cars["32946258"], cars["33315772"]
    assert j.title == "Jeep Liberty 3.7 Aut 4x4 2011" and j.seller == "AUTOMOVILES EL GOLF" and j.seller_type == "automotora"
    assert (j.brand, j.model, j.year, j.km, j.price_clp, j.transmission, j.traction) == ("Jeep", "Liberty", 2011, 194204, 9580000, "automática", "4x4")
    assert (j.region, j.city) == ("Metropolitana", "Providencia") and j.condition == "usado"
    assert (c.brand, c.year, c.km, c.transmission, c.region, c.seller_type) == ("Citroën", 2019, 61000, "manual", "Valparaíso", None)


YAPO_DETAIL_LD = """<html><head><script type="application/ld+json">{"@context":"https://schema.org/","@type":["Product","Car"],
"description":"Excelente camioneta único dueño 4x4\\u003cbr /\\u003e\\nTodas sus mantenciones al día en Kaufmann\\u003cbr /\\u003e\\nRECIBO AUTO EN PARTE DE PAGO",
"fuelType":"Diesel","vehicleModelDate":"2023","vehicleTransmission":"Manual","color":"","vehicleSeatingCapacity":"5 Pasajeros","brand":"Maxus","sku":"33342684",
"mileageFromOdometer":{"@type":"QuantitativeValue","unitCode":"KMT","value":"120000"},"model":{"@type":"ProductModel","name":"T60"},
"offers":{"@type":"Offer","itemCondition":"https://schema.org/UsedCondition","price":10490000,"priceCurrency":"CLP",
"url":"https://www.yapo.cl/api.php/autos-usados/maxus-t60-4x4-2023-unico-dueno/33342684","seller":{"@type":"Organization","name":"Andradeautos"}}}</script></head><body></body></html>"""


def test_yapo_detail_jsonld():
    src = YapoAutos(FakeClient())
    car = src.new_car("https://www.yapo.cl/autos-usados/maxus-t60-4x4-2023-unico-dueno/33342684")
    car = src.finish(src.parse_detail(YAPO_DETAIL_LD, car))
    assert (car.brand, car.model, car.year, car.km, car.price_clp, car.fuel, car.transmission) == ("Maxus", "T60", 2023, 120000, 10490000, "diésel", "manual")
    assert car.seller == "Andradeautos" and car.seller_type == "automotora" and car.seats == 5
    assert car.single_owner and car.maintenance_ok and car.trade_in and "<br" not in car.description


CHILEAUTOS_REAL = """<html><head><script type="application/ld+json">{"@context":"https://schema.org/","@graph":[{"@type":"SearchResultsPage",
"mainEntity":{"@type":"OfferCatalog","numberOfItems":2,"itemListElement":[
{"@type":"ListItem","position":1,"item":{"@type":"Vehicle","bodyType":"Coupé","brand":{"@type":"Brand","name":"BMW"},
 "image":[{"@type":"ImageObject","url":"https://chileautos.pxcrush.net/cars/dealer/9ezg8.jpg?pxc_size=432,288"}],
 "mileageFromOdometer":{"@type":"QuantitativeValue","unitCode":"KM","value":"74723"},"model":"220","name":"2021 BMW 220 2.0 AUT",
 "offers":{"@type":"Offer","price":"22900000","priceCurrency":"CLP"},
 "url":"/vehiculos/detalles/2021-bmw-220-2-0-aut/CP-AD-8569232/?gts=CP-AD-8569232&gtsViewType=topspotnitro",
 "vehicleEngine":{"@type":"EngineSpecification","engineDisplacement":{"@type":"QuantitativeValue","value":""}}}},
{"@type":"ListItem","position":2,"item":{"@type":"Vehicle","bodyType":"SUV","brand":{"@type":"Brand","name":"BMW"},
 "image":[{"@type":"ImageObject","url":"https://chileautos.pxcrush.net/chileautos/cars/private/d3rj.jpg"}],
 "mileageFromOdometer":{"@type":"QuantitativeValue","unitCode":"KM","value":"28200"},"model":"X1","name":"2023 BMW X1 1.5 18I COMFORT S-DRIVE 4X2 AT 5P.",
 "offers":{"@type":"Offer","price":"30490000","priceCurrency":"CLP"},
 "url":"/vehiculos/detalles/2023-bmw-x1-1-5-18i-comfort-s-drive-4x2-at-5p/CL-AD-21197020/?gts=CL-AD-21197020",
 "vehicleEngine":{"@type":"EngineSpecification","engineDisplacement":{"@type":"QuantitativeValue","value":"1500"}}}}]}}]}</script></head><body></body></html>"""


def test_chileautos_real_offer_catalog():
    src = Chileautos(FakeClient())
    cars = {c.source_id: src.finish(c) for c in src.parse_search(CHILEAUTOS_REAL, "https://www.chileautos.cl/vehiculos/usado-tipo/bmw/")}
    a, b = cars["CP-AD-8569232"], cars["CL-AD-21197020"]
    assert a.url == "https://www.chileautos.cl/vehiculos/detalles/2021-bmw-220-2-0-aut/CP-AD-8569232/"
    assert (a.brand, a.model, a.year, a.km, a.price_clp, a.body_original, a.seller_type) == ("BMW", "220", 2021, 74723, 22900000, "Coupé", "automotora")
    assert (b.model, b.year, b.km, b.engine_l, b.body_original, b.traction, b.seller_type) == ("X1", 2023, 28200, 1.5, "SUV", "4x2", "particular")
    from scraper.autos.carrocerias import classify_all
    rows = [a.to_dict(), b.to_dict()]
    classify_all(rows)
    assert (rows[0]["body"], rows[0]["body_status"], rows[0]["body_source"]) == ("coupé", "probable", "portal")
    assert (rows[1]["body"], rows[1]["body_status"], rows[1]["body_source"]) == ("suv", "verificado", "portal+catalogo")


AUTOCORP_REAL = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"AutoDealer","name":"Autocorp Seminuevos"}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Car","name":"Volkswagen Tera 2026","url":"https://www.autocorp.cl/vehicles/18896",
"brand":{"@type":"Brand","name":"Volkswagen"},"model":"Tera","vehicleModelDate":"2026","mileageFromOdometer":{"@type":"QuantitativeValue","value":10045,"unitCode":"KMT"},
"vehicleTransmission":"automatic","fuelType":"gasolina","color":"gris platino","bodyType":"Station Wagon","itemCondition":"https://schema.org/NewCondition",
"description":"✅ 1 dueño! ✅ Garantía Vigente ✅ Llantas de aleación 17 ✅ 6 airbags 🆗Vehículo en parte de pago",
"offers":{"@type":"Offer","itemCondition":"https://schema.org/NewCondition","price":15990000,"priceCurrency":"CLP",
"seller":{"@type":"AutoDealer","name":"Autocorp Seminuevos"},"url":"https://www.autocorp.cl/vehicles/18896"}}</script></head>
<body><h1>Volkswagen Tera Highline 1.0tsi AT</h1><a href="/vehicles/14426">Suzuki Jimny</a></body></html>"""


def test_autocorp_real():
    from scraper.autos.sources import SOURCES
    src = SOURCES["autocorp"](FakeClient())
    car = src.finish(src.parse_detail(AUTOCORP_REAL, src.new_car("https://www.autocorp.cl/vehicles/18896")))
    assert (car.brand, car.model, car.year, car.km, car.price_clp) == ("Volkswagen", "Tera", 2026, 10045, 15990000)
    assert car.transmission == "automática" and car.fuel == "bencina" and car.body_original == "Station Wagon"
    from scraper.autos.carrocerias import classify
    r = classify(car.to_dict())
    assert (r["body"], r["body_status"]) == ("suv", "probable")   # el catálogo dice SUV; "station wagon" del sitio no es contradicción real
    assert car.condition == "seminuevo"          # el sitio dice "nuevo" pero tiene 10.045 km
    assert car.single_owner and car.warranty and car.alloy_wheels and car.airbags == 6 and car.trade_in
    assert src.discovered == ["https://www.autocorp.cl/vehicles/14426"]


def test_robots_mozilla_group_applies():
    from scraper.http import BOT_NAME, USER_AGENT
    from scraper.robots import Robots
    kavak = "User-agent: mozilla/5\nDisallow:/\n\nUser-agent: *\nDisallow:/reports/\nCrawl-delay: 20\n"
    assert not Robots(kavak, BOT_NAME, USER_AGENT).can_fetch("https://www.kavak.com/cl/seminuevos")
    assert Robots(kavak, BOT_NAME).can_fetch("https://www.kavak.com/cl/seminuevos")
