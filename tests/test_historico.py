"""Base histórica: acumulado idempotente, versiones, bajas y serie semanal."""
import sqlite3

import pytest

from scraper import historico as H


@pytest.fixture
def hist(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "HIST", tmp_path)
    return tmp_path


def aviso(key, fecha, precio, terraza=True, comuna="Ñuñoa", dorm=2, primera=None):
    return {"key": key, "source": key.split(":")[0], "url": f"https://x/{key}", "comuna": comuna,
            "bedrooms": dorm, "area_useful_m2": 50, "terrace": terraza, "price_clp": precio,
            "first_seen": primera or fecha, "last_seen": fecha}


def meta(fecha, n, ok=True, portal="yapo"):
    return {"uf": 40000, "sources": {portal: {"date": fecha, "ok": ok, "listings": n}}}


def test_registrar_es_idempotente_y_acumula(hist):
    estado = [aviso(f"yapo:{i}", "2026-12-07", 400000 + i) for i in range(6)]
    H.registrar("arriendos", estado, meta("2026-12-07", 6))
    H.registrar("arriendos", estado, meta("2026-12-07", 6))          # mismo día dos veces
    d = H.cargar("arriendos")
    assert len(d["obs"]) == 6 and len(d["avisos"]) == 6
    estado2 = [aviso(f"yapo:{i}", "2026-12-14", 410000, primera="2026-12-07") for i in range(5)]
    H.registrar("arriendos", estado2, meta("2026-12-14", 5))
    d = H.cargar("arriendos")
    assert len(d["obs"]) == 11 and len(d["avisos"]) == 6              # el aviso 5 no se borra
    assert d["vida"]["yapo:5"] == ("2026-12-07", "2026-12-07", "2026-12-14")   # baja
    assert d["vida"]["yapo:0"][2] == ""                                         # sigue publicado


def test_corrida_parcial_no_produce_bajas(hist):
    H.registrar("arriendos", [aviso(f"yapo:{i}", "2026-12-07", 400000) for i in range(10)], meta("2026-12-07", 10))
    H.registrar("arriendos", [aviso("yapo:0", "2026-12-14", 400000, primera="2026-12-07")], meta("2026-12-14", 1))
    d = H.cargar("arriendos")
    assert {r["fecha"]: r["completa"] for r in d["runs"]} == {"2026-12-07": "1", "2026-12-14": "0"}
    assert all(v[2] == "" for v in d["vida"].values())


def test_portal_por_muestra_nunca_da_bajas():
    runs = [{"fecha": "2026-12-07", "portal": "chileautos", "ok": "1", "avisos": "1000"}]
    H.marcar_completas(runs)
    assert runs[0]["completa"] == "0"


def test_versiones_registran_cambios_no_datos_nuevos(hist):
    a = aviso("pi:1", "2026-12-07", 500000, terraza=None)
    H.registrar("arriendos", [a], meta("2026-12-07", 1, portal="pi"))
    H.registrar("arriendos", [{**a, "terrace": True, "last_seen": "2026-12-14"}], meta("2026-12-14", 1, portal="pi"))
    assert H.read_csv(hist / "arriendos" / "versiones.csv.gz") == []          # vacío → sí: dato nuevo, no cambio
    H.registrar("arriendos", [{**a, "terrace": False, "last_seen": "2026-12-21"}], meta("2026-12-21", 1, portal="pi"))
    v = H.read_csv(hist / "arriendos" / "versiones.csv.gz")
    assert [(r["campo"], r["antes"], r["despues"]) for r in v] == [("terrace", "1", "0")]


def test_serie_semanal_y_sqlite(hist):
    H.registrar("arriendos", [aviso(f"yapo:{i}", "2026-12-07", 400000 + 10000 * i) for i in range(8)], meta("2026-12-07", 8))
    H.registrar("arriendos", [aviso(f"yapo:{i}", "2026-12-14", 420000, primera="2026-12-07") for i in range(7)],
                meta("2026-12-14", 7))
    serie = H.series_semanales("arriendos")
    total = {r["semana"]: r for r in serie if r["nivel"] == "total"}
    assert total["2026-12-07"]["avisos"] == 8 and total["2026-12-07"]["mediana_clp"] == "435000"
    assert total["2026-12-14"]["bajas"] == 1 and total["2026-12-14"]["altas"] == 0
    assert any(r["nivel"] == "comuna_tipo" and r["tipo"] == "2D" for r in serie)
    db = H.build_sqlite(hist / "h.sqlite")
    con = sqlite3.connect(db)
    assert con.execute("select count(*) from observacion").fetchone() == (15,)
    assert con.execute("select count(*) from v_cambio_precio").fetchone()[0] == 6   # el aviso 2 ya costaba 420.000
    assert con.execute("select baja, dias_publicado from aviso where key='yapo:7'").fetchone() == ("2026-12-14", 7)
    assert con.execute("pragma foreign_key_check").fetchall() == []
