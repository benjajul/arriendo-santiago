"""Bicicletas (HTML recortado de Yapo, 29-dic-2026)."""
from scraper.bicicletas import leer as L, run as R
from scraper.bicicletas.fuentes import YapoBicicletas


def card(href, price, sub, title, desc, specs=()):
    sp = "".join(f'<span class="card_spec">{s}</span>' for s in specs)
    return (f'<a href="{href}" class="item-card-link"><span class="card_price">{price}</span><p class="card_subtitle">{sub}</p>'
            f'<div class="card_specs">{sp}</div><h3 class="card_title">{title}</h3><p class="card_description">{desc}</p></a>')


B = "/anuncios-clasificados-deportes-y-ocio-bicicletas/"
YAPO = "<div>" + "".join([
    card(B + "bicicleta-mtb-oxford-aro-26/33414505", "$ 60.000", "Región Metropolitana, Macul", "Bicicleta Mtb Oxford Aro 26",
         "Bicicleta botada en bodega familiar, se realizó mantención, cambio de manillar, neumaticos, totalmente funcional.", ["Usado"]),
    card(B + "doble-suspension-giant-reign-2-2019-talla-s2-aro-27-5/33380323", "$ 930.000", "Región Metropolitana, Colina",
         "Doble Suspension Giant Reign 2 2019 Talla S2 Aro 27.5", "frenos shimano mt501 cambios shimano deore horquilla rockshox", ["Usado"]),
    card(B + "pedales-meroca-bicicleta-mtb-bmx-enduro-downhill-r/26250144", "$ 22.990", "Región Metropolitana, La Reina",
         "Pedales Meroca Bicicleta Mtb Bmx Enduro Downhill R", "Pedales Meroca, ideal para renovar"),
    card(B + "bicicleta-specialized-stum-jumper/27655577", "$ 2.800.000", "Valparaíso, Viña del Mar", "Bicicleta Specialized Stum Jumper",
         "Specialized stum jumper, modelo short travel. Año 2019 - Aro 29, talla M - Marco de fibra de carbono - Frenos Shimano Xt"),
    card(B + "bmx-bike-aro-20/27043582", "$ 149.990", "Región Metropolitana, Maipú", "Bmx Bike Aro 20", "Increíble BMX Bike de 20 pulgadas", ["Nuevo"]),
]) + "</div>"


def test_yapo_bicicletas():
    bs = YapoBicicletas(client=None).parse_search(YAPO, "https://www.yapo.cl" + B + "region-metropolitana")
    assert len(bs) == 4                       # los pedales no son una bicicleta
    o, g, s, x = bs
    assert (o.brand, o.bike_type, o.wheel, o.condition, o.region, o.city) == ("Oxford", "montaña", "26", "usada", "RM", "Macul")
    assert (g.brand, g.suspension, g.wheel, g.year, g.bike_type) == ("Giant", "doble", "27.5", 2019, "montaña")
    assert (s.brand, s.material, s.wheel, s.size, s.region) == ("Specialized", "carbono", "29", "M", "V")
    assert (x.bike_type, x.wheel, x.condition) == ("bmx", "20", "nueva")


def test_partes_y_tipos():
    assert L.es_parte("Casco Giro talla M")
    assert L.es_parte("Rodillo de entrenamiento Elite")
    assert not L.es_parte("Bicicleta de ruta con pedales")
    assert L.tipo("Bicicleta eléctrica plegable 350W") == "eléctrica"
    assert L.tipo("Bicicleta niña aro 16") == "infantil"
    assert L.aro("Bianchi ruta 700x25") is None and L.tipo("Bianchi ruta 700x25") == "ruta"


def test_referencias_y_precios():
    items = [{"key": f"y:{i}", "bike_type": "montaña", "condition": "usada", "material": "aluminio", "price_clp": 100_000 + i * 10_000}
             for i in range(9)] + [{"key": "y:x", "bike_type": "ruta", "condition": "usada", "price_clp": 1}]
    for d in items:
        R.precio_valido(d)
    R.referencias(items)
    assert items[0]["ref_n"] == 9 and items[0]["ref_price"] == 140_000 and items[0]["ref_group"] == "montaña usadas de aluminio"
    assert items[-1]["price_clp"] is None and "ref_price" not in items[-1]
