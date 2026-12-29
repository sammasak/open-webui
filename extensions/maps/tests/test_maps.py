import asyncio
import json

import httpx
import pytest

from open_webui_maps.osm import USER_AGENT, Limiter, Osm, Store
from open_webui_maps.server import APP_URI, OFF, build_server, page

GEOCODER = "https://geocoder.test"
ROUTER = "https://router.test/"
TILES = "https://tiles.test/{z}/{x}/{y}.png"

PLACES = {
    "Louvre, Paris": (48.8606, 2.3376),
    "Eiffel Tower": (48.8584, 2.2945),
    "Versailles": (48.8049, 2.1204),
}


class Upstream:
    def __init__(self):
        self.calls = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        assert request.url.host in {"geocoder.test", "router.test"}
        assert request.headers["user-agent"] == USER_AGENT
        if request.url.host == "geocoder.test":
            q = request.url.params["q"]
            if q not in PLACES:
                return httpx.Response(200, json=[])
            lat, lon = PLACES[q]
            return httpx.Response(
                200, json=[{"name": q.split(",")[0], "display_name": f"{q}, France", "lat": str(lat), "lon": str(lon), "type": "attraction"}]
            )
        n = request.url.path.count(";")
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "geometry": "_p~iF~ps|U_ulLnnqC",
                        "distance": 21000.0 * n,
                        "duration": 1800.0 * n,
                        "legs": [{"distance": 21000.0, "duration": 1800.0}] * n,
                    }
                ],
            },
        )


class Instant:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *exc):
        return None


@pytest.fixture
def world(tmp_path):
    store = Store(str(tmp_path / "maps.db"))
    upstream = Upstream()
    osm = Osm(store, GEOCODER, ROUTER, transport=httpx.MockTransport(upstream), limiter=Instant())
    return build_server(osm, store, "<html>map</html>", TILES), upstream


def call(server, name, args):
    return asyncio.run(server.call_tool(name, args))


def test_plan_trip_geocodes_routes_saves_and_shows(world):
    server, upstream = world
    stops = [{"place": "Louvre, Paris"}, {"place": "Eiffel Tower", "note": "sunset"}, {"place": "Versailles", "day": 2}]
    result = call(server, "plan_trip", {"trip": "Paris", "stops": stops})
    text = result.content[0].text
    assert "Route: 42.0 km, 60 min" in text
    assert "2. day 1: Eiffel Tower -> Eiffel Tower, France (sunset)" in text
    view = result.meta["map"]
    assert [p["n"] for p in view["pins"]] == [1, 2, 3]
    assert view["pins"][2]["day"] == 2
    assert view["route"] == "_p~iF~ps|U_ulLnnqC"
    assert result.structured_content is None
    assert len(upstream.calls) == 4

    again = call(server, "get_itinerary", {"trip": "paris"})
    assert again.content[0].text == text
    assert again.meta["map"] == view
    assert len(upstream.calls) == 4

    call(server, "plan_trip", {"trip": "Paris", "stops": stops})
    assert len(upstream.calls) == 4


def test_unknown_stop_is_reported_not_routed(world):
    server, _ = world
    result = call(server, "plan_trip", {"trip": "x", "stops": [{"place": "Nowhere at all"}, {"place": "Versailles"}]})
    assert "NOT FOUND" in result.content[0].text
    assert "Route:" not in result.content[0].text
    assert len(result.meta["map"]["pins"]) == 1


def test_search_near_bounds_the_query(world):
    server, upstream = world
    result = call(server, "search_places", {"query": "Eiffel Tower", "near": "Louvre, Paris"})
    assert result.content[0].text.startswith("1. Eiffel Tower (attraction)")
    params = upstream.calls[-1].url.params
    assert params["bounded"] == "1"
    assert params["viewbox"] == "2.18760,48.96060,2.48760,48.76060"


def test_list_trips(world):
    server, _ = world
    assert call(server, "get_itinerary", {}).content[0].text == "Saved trips: none"
    call(server, "plan_trip", {"trip": "Rome", "stops": [{"place": "Versailles"}]})
    assert call(server, "get_itinerary", {}).content[0].text == "Saved trips: Rome"


def test_tools_open_the_map_app_with_tile_csp(world):
    server, _ = world
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {"plan_trip", "search_places", "get_itinerary"}
    assert all(t.meta["ui"]["resourceUri"] == APP_URI for t in tools)
    resources = asyncio.run(server.list_resources())
    app = next(r for r in resources if str(r.uri) == APP_URI)
    assert app.mime_type == "text/html;profile=mcp-app"
    assert app.meta["ui"]["csp"] == {"resourceDomains": ["https://tiles.test"]}


def test_egress_outside_the_allowlist_is_refused(tmp_path):
    osm = Osm(Store(str(tmp_path / "db")), transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[])))
    with pytest.raises(ValueError, match="egress"):
        asyncio.run(osm.get("https://example.org/search", {}))


def test_limiter_spaces_calls_by_the_interval():
    now = [0.0]
    slept = []

    async def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds

    limiter = Limiter(1.0, clock=lambda: now[0], sleep=sleep)

    async def twice():
        async with limiter:
            now[0] += 0.25
        async with limiter:
            pass

    asyncio.run(twice())
    assert slept == [1.0]


def test_page_inlines_leaflet(tmp_path):
    (tmp_path / "leaflet.js").write_text("window.L={};")
    (tmp_path / "leaflet.css").write_text(".leaflet{}")
    html = page(tmp_path)
    assert "window.L={};" in html and ".leaflet{}" in html and "/*LEAFLET" not in html
    assert 'const tiles = "";' in html and "/*TILES*/" not in html
    assert f"const tiles = {json.dumps(TILES)};" in page(tmp_path, TILES)
    (tmp_path / "leaflet.js").write_text("x='</script>'")
    with pytest.raises(ValueError):
        page(tmp_path)


def test_cancelled_wait_releases_the_limiter():
    async def scenario():
        limiter = Limiter(10.0)
        async with limiter:
            pass
        waiter = asyncio.create_task(limiter.__aenter__())
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert not limiter.lock.locked()

    asyncio.run(scenario())


def test_router_error_keeps_the_trip(tmp_path):
    def upstream(request):
        if request.url.host == "router.test":
            return httpx.Response(400, json={"code": "NoRoute", "message": "Impossible route"})
        return Upstream()(request)

    store = Store(str(tmp_path / "maps.db"))
    server = build_server(Osm(store, GEOCODER, ROUTER, transport=httpx.MockTransport(upstream), limiter=Instant()), store, "")
    result = call(server, "plan_trip", {"trip": "Island", "stops": [{"place": "Louvre, Paris"}, {"place": "Versailles"}]})
    assert "No route: router.test answered 400 NoRoute" in result.content[0].text
    assert store.trip("island")["error"]


def test_cache_expires(tmp_path):
    store = Store(str(tmp_path / "maps.db"), ttl=-1)
    store.cache("k", [1])
    assert store.cached("k") is None


def test_export_keeps_every_trip_without_inferring_owners(tmp_path):
    from open_webui_maps.export import export

    store = Store(str(tmp_path / "store.db"))
    store.save_trip({"name": "Synthetic Trip", "stops": [{"name": "Square", "lat": 39.766, "lon": 2.715}]})
    store.save_trip({"name": "synthetic trip ", "stops": []})
    store.save_trip({"name": "Other", "stops": []})
    out = export(str(tmp_path / "store.db"))
    assert out["format"] == "open-webui-maps-trips" and out["version"] == 1
    assert [t["key"] for t in out["trips"]] == ["other", "synthetic trip"]
    assert all(set(t) == {"key", "saved_at", "body"} for t in out["trips"])
    assert "owner" not in json.dumps(out)


def test_public_providers_are_off_by_default(tmp_path):
    upstream = Upstream()
    store = Store(str(tmp_path / "maps.db"))
    server = build_server(Osm(store, transport=httpx.MockTransport(upstream)), store, "")
    stops = [{"place": "Louvre, Paris"}, {"place": "Versailles"}]
    for name, args in [("plan_trip", {"trip": "Paris", "stops": stops}), ("search_places", {"query": "Louvre, Paris"})]:
        result = call(server, name, args)
        assert result.content[0].text == OFF and result.meta["map"]["pins"] == []
    assert upstream.calls == [] and store.trips() == []
    app = next(r for r in asyncio.run(server.list_resources()) if str(r.uri) == APP_URI)
    assert not app.meta["ui"].get("csp", {}).get("resourceDomains")


def test_geocoder_without_router_routes_nothing(tmp_path):
    upstream = Upstream()
    store = Store(str(tmp_path / "maps.db"))
    server = build_server(Osm(store, GEOCODER, transport=httpx.MockTransport(upstream), limiter=Instant()), store, "")
    result = call(server, "plan_trip", {"trip": "Paris", "stops": [{"place": "Louvre, Paris"}, {"place": "Versailles"}]})
    assert "No route: no routing provider is configured" in result.content[0].text
    assert {c.url.host for c in upstream.calls} == {"geocoder.test"}
