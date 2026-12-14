from scraper import metro

OVERPASS = {"elements": [
    {"type": "relation", "id": 1, "tags": {"ref": "L1", "colour": "#cc0000"},
     "members": [{"type": "node", "ref": 10, "role": "stop"}, {"type": "node", "ref": 11, "role": "stop_entry_only"}]},
    {"type": "relation", "id": 2, "tags": {"ref": "L5", "colour": "#00a650"},
     "members": [{"type": "node", "ref": 12, "role": "stop"}]},
    {"type": "node", "id": 10, "lat": -33.4425, "lon": -70.6460, "tags": {"name": "Santa Lucía"}},
    {"type": "node", "id": 11, "lat": -33.4410, "lon": -70.6400, "tags": {"name": "Universidad Católica"}},
    {"type": "node", "id": 12, "lat": -33.4426, "lon": -70.6465, "tags": {"name": "Estación Santa Lucía"}},
    {"type": "node", "id": 20, "lat": -33.4426, "lon": -70.6462, "tags": {"name": "Santa Lucía", "station": "subway"}},
    {"type": "node", "id": 21, "lat": -33.40, "lon": -70.60, "tags": {"name": "Estación en obra", "station": "subway"}},
]}


def test_parse_overpass_groups_lines_and_drops_unlinked():
    data = metro.parse_overpass(OVERPASS)
    assert data["lines"] == {"L1": "#cc0000", "L5": "#00a650"}
    names = {s["name"]: s for s in data["stations"]}
    assert set(names) == {"Santa Lucía", "Universidad Católica"}
    assert names["Santa Lucía"]["lines"] == ["L1", "L5"]
    assert names["Santa Lucía"]["lat"] == -33.4426  # usa el nodo station


def test_nearest_and_annotate():
    data = metro.parse_overpass(OVERPASS)
    items = [{"lat": -33.4440, "lon": -70.6450, "near_metro": None},
             {"lat": None, "lon": None, "near_metro": "Universidad Catolica"},
             {"lat": None, "lon": None, "near_metro": None}]
    metro.annotate(items, data)
    assert items[0]["metro_station"] == "Santa Lucía" and 150 < items[0]["metro_dist_m"] < 250
    assert items[1]["metro_station"] == "Universidad Católica" and items[1]["metro_dist_m"] is None
    assert items[1]["metro_source"] == "texto"
    assert items[2].get("metro_station") is None


def test_haversine():
    assert abs(metro.haversine_m(-33.44, -70.65, -33.45, -70.65) - 1112) < 5


def test_future_lines_excluded_from_nearest():
    data = {"lines": {"L1": "#c00", "L7": "#888"}, "future_lines": {"L7": "2028"},
            "stations": [{"name": "Nueva", "lat": -33.4000, "lon": -70.6000, "lines": ["L7"]},
                         {"name": "Vieja", "lat": -33.4100, "lon": -70.6000, "lines": ["L1", "L7"]}]}
    items = [{"lat": -33.4001, "lon": -70.6000}]
    metro.annotate(items, data)
    assert items[0]["metro_station"] == "Vieja" and items[0]["metro_lines"] == ["L1"]
    assert metro._is_future({"construction:route": "subway"}) and not metro._is_future({"start_date": "1975-09-15"})


def test_combine_keeps_other_sources_from_github():
    from scraper.combine import combine
    local = {"yapo:1": {"key": "yapo:1", "source": "yapo", "price_clp": 1},
             "chilepropiedades:9": {"key": "chilepropiedades:9", "source": "chilepropiedades", "price_clp": 1}}
    remote = [{"key": "chilepropiedades:9", "source": "chilepropiedades", "price_clp": 2},
              {"key": "yapo:0", "source": "yapo", "price_clp": 3}]
    rows, meta = combine(local, {"sources": {"yapo": {"ok": True}}, "updated_at": "2"},
                         remote, {"sources": {"chilepropiedades": {"ok": True}, "yapo": {"ok": False}}, "updated_at": "1"},
                         {"yapo"})
    assert sorted((d["key"], d["price_clp"]) for d in rows) == [("chilepropiedades:9", 2), ("yapo:1", 1)]
    assert meta["sources"]["yapo"]["ok"] and "chilepropiedades" in meta["sources"] and meta["updated_at"] == "2"


def test_robots_wildcards():
    from scraper.robots import Robots
    txt = """User-agent: ClaudeBot
Disallow: /

User-agent: *
Disallow: /*_PriceRange_
Allow: /*_Desde_
Allow: /*_JM$
Disallow: /vehiculos/?*
Disallow: /_details/*
Crawl-delay: 20
Sitemap: https://x.cl/sitemap.xml
"""
    r = Robots(txt, "arriendos-santiago-bot")
    assert r.can_fetch("https://x.cl/arriendo/departamento/providencia-metropolitana/_Desde_49")
    assert r.can_fetch("https://x.cl/MLC-123-depto-_JM")
    assert not r.can_fetch("https://x.cl/arriendo/_PriceRange_0-100")
    assert not r.can_fetch("https://x.cl/vehiculos/?q=toyota")
    assert r.can_fetch("https://x.cl/vehiculos/detalles/2019-toyota-yaris/CL-AD-1/")
    assert not r.can_fetch("https://x.cl/_details/abc")
    assert r.crawl_delay == 20 and r.sitemaps == ["https://x.cl/sitemap.xml"]
    assert not Robots(txt, "ClaudeBot").can_fetch("https://x.cl/MLC-1-_JM")
