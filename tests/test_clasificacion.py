"""Clasificación de carrocería, identidad de modelo, referencia y km/año."""
import json

from scraper.autos import carrocerias as C
from scraper.autos import normalizer as nz
from scraper.autos.auditoria import evaluate


def cls(title, brand=None, model=None, portal=None, cons=None):
    return C.classify({"title": title, "brand": brand, "model": model, "body_original": portal}, cons)


def test_identidad_modelo_completo():
    assert nz.identify("Hyundai", "Santa", None, "Hyundai Santa Fe 2.4 2015")[0] == "Santa Fe"
    assert nz.identify("Suzuki", "Grand", None, "Suzuki Grand Vitara 2.4")[0] == "Grand Vitara"
    assert nz.identify("Kia", "Motors", None, "Kia Motors Rio 5 EX")[0] == "Rio"
    assert nz.identify("Mazda", "6", "2.0", "Mazda 6 2.0 2014")[0] == "6"          # no "2" por la cilindrada
    assert nz.identify("Chery", "Tiggo", None, "Chery Tiggo 7 Pro")[0] == "Tiggo 7"
    assert nz.identify("Kia", "Motors", None, "Kia Motors 2010")[0] is None          # "Motors" nunca es modelo
    assert nz.model_key("Mercedes-Benz", "Clase C") == "mercedes benz|clase c"


def test_camioneta_no_es_pickup():
    # el error que motivó el cambio: autos y SUV clasificados como pickup
    assert cls("Vendo camioneta Toyota Corolla 2015 4 puertas", "Toyota", "Corolla")["body"] is None
    assert cls("Suzuki Swift recibo camionetas doble cabina", "Suzuki", "Swift")["body"] == "hatchback"
    assert cls("Hyundai Tucson camioneta familiar", "Hyundai", "Tucson")["body"] == "suv"
    assert cls("Se vende camioneta", None, None)["body_status"] == "sin_datos"


def test_estados():
    assert cls("Toyota Hilux 2.8", "Toyota", "Hilux", "Pick-Up")["body_status"] == "verificado"
    assert cls("Toyota Hilux 2.8", "Toyota", "Hilux")["body_status"] == "probable"
    r = cls("Toyota Corolla 2020", "Toyota", "Corolla", "Pick-Up")
    assert r["body_status"] == "conflicto" and r["body"] is None                 # contradicción: no se publica
    assert cls("Toyota Yaris 2019", "Toyota", "Yaris")["body_status"] == "pendiente"   # hatch o sedán: no decide
    assert cls("Toyota Yaris Sedan 2019", "Toyota", "Yaris")["body"] == "sedán"
    assert cls("Xyz Abc 2020 sedan", "Xyz", "Abc")["body_status"] == "pendiente"  # solo texto
    assert cls("Xyz Abc 2020", "Xyz", "Abc", "Crossover")["body"] == "suv"        # crossover se agrupa en SUV
    assert cls("Xyz Abc 2020", "Xyz", "Abc", "Rural")["body_status"] == "sin_datos"   # campo ambiguo


def test_trazabilidad_y_consenso():
    r = cls("Toyota Corolla 2020", "Toyota", "Corolla", "Pick-Up")
    assert any(e.startswith("catalogo:") for e in r["body_evidence"]) and "portal: Pick-Up" in r["body_evidence"]
    rows = [{"brand": "Foo", "model": "Bar", "title": "Foo Bar", "body_original": "SUV"} for _ in range(6)]
    rows.append({"brand": "Foo", "model": "Bar", "title": "Foo Bar 2020"})
    C.classify_all(rows)
    assert rows[-1]["body"] == "suv" and rows[-1]["body_source"] == "consenso"


def test_conjunto_etiquetado_sin_errores():
    r = evaluate()
    assert r["errores"] == []
    assert all(v["precision"] in (None, 1.0) for v in r["por_clase"].values())


def test_referencia_y_kmy():
    from scraper.autos.run import km_per_year, reference_prices
    rows = [{"key": f"y:{i}", "source": "yapo" if i % 2 else "mercadolibre", "url": f"u{i}", "brand": "Kia", "model": "Morning",
             "year": 2018, "km": 40000 + i * 3000, "transmission": "manual", "price_clp": 6_000_000 + i * 50_000, "body": "hatchback"}
            for i in range(12)]
    reference_prices(rows)
    d = rows[0]
    assert d["ref_n"] == 12 and d["ref_conf"] == "suficiente" and d["ref_trans"] == 1
    assert d["ref_p25"] < d["ref_price"] < d["ref_p75"]
    few = rows[:6]
    for r in few:
        r.pop("ref_price", None)
    reference_prices(few)
    assert few[0]["ref_conf"] == "limitada"
    big = rows * 5
    km_per_year(big)
    assert 0 <= big[0]["kmy_pct"] <= 100 and big[0]["kmy_group"] == "hatchback"


def test_precio_anterior_publicado():
    from scraper.run import last_change
    assert last_change({"price_history": [["2026-12-07", 500000], ["2026-12-07", 500000], ["2026-12-14", 480000]]}) == (500000, "2026-12-14")
    assert last_change({"price_history": [["2026-12-07", 1], ["2026-12-07", 1]]}) == (None, None)
