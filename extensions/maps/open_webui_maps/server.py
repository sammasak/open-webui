import argparse
import json
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from mcp.server.apps import Apps, ResourceCsp
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, Field

from open_webui_maps.local import ATTRIBUTION, STRAIGHT, Local, legs
from open_webui_maps.osm import Osm, Store

APP_URI = "ui://maps/map.html"
OFF = "Maps is not configured: no geocoding provider is set, so no place was looked up and nothing left the server."


class Stop(BaseModel):
    place: str = Field(description="A place name or address, specific enough to geocode, e.g. 'Louvre, Paris'")
    day: int = Field(default=1, ge=1, description="Trip day of this stop, starting at 1")
    note: str = Field(default="", description="What to do there, opening hours, bookings")


def page(leaflet: Path, tiles: str | None = None, local: Local | None = None) -> str:
    template = files("open_webui_maps").joinpath("map.html").read_text()
    js = (leaflet / "leaflet.js").read_text()
    outlines = local.outlines if local else "null"
    if "</script" in js.lower() or "<" in (tiles or "") or "<" in outlines:
        raise ValueError("leaflet.js, the tile URL or the outlines cannot be inlined")
    template = template.replace('"/*TILES*/"', json.dumps(tiles or ""))
    template = template.replace('"/*ATTRIBUTION*/"', json.dumps(ATTRIBUTION if local else ""))
    template = template.replace("/*LEAFLET_CSS*/", (leaflet / "leaflet.css").read_text()).replace("/*LEAFLET_JS*/", js)
    html = template.replace("/*OUTLINES*/null", outlines)
    if local and len(html.encode()) > 5_000_000:
        raise ValueError("the map page with outlines is over the 5 MB MCP App limit")
    return html


def pins(stops: list[dict]) -> list[dict]:
    return [
        {"n": i + 1, "name": s["name"], "lat": s["lat"], "lon": s["lon"], "day": s.get("day", 1), "note": s.get("note", "")}
        for i, s in enumerate(stops)
        if "lat" in s
    ]


def describe(trip: dict) -> str:
    lines = [f"Trip '{trip['name']}' ({trip['mode']}), shown on the map in the chat and saved:"]
    for i, s in enumerate(trip["stops"]):
        where = s.get("address") or "NOT FOUND, ask for a more specific name"
        lines.append(f"{i + 1}. day {s['day']}: {s['place']} -> {where}" + (f" ({s['note']})" if s["note"] else ""))
    route = trip.get("route")
    if route and route.get("straight"):
        legs = ", ".join(f"{i + 1}->{i + 2} {leg['km']} km" for i, leg in enumerate(route["legs"]))
        lines.append(f"Distances as the crow flies, {STRAIGHT}, no travel time: {route['km']} km in total; legs: {legs}")
    elif route:
        legs = ", ".join(f"{i + 1}->{i + 2} {leg['km']} km {leg['minutes']} min" for i, leg in enumerate(route["legs"]))
        lines.append(f"Route: {route['km']} km, {route['minutes']} min in total; legs: {legs}")
    elif trip.get("error"):
        lines.append(f"No route: {trip['error']}")
    return "\n".join(lines)


def shown(text: str, title: str, points: list[dict], route: dict | None = None) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        _meta={
            "map": {"title": title, "pins": points, "route": route and route["geometry"]}
            | ({"legend": f"Lines: {STRAIGHT}"} if route and route.get("straight") else {})
        },
    )


def build_server(osm: Osm, store: Store, html: str, tiles: str | None = None, local: Local | None = None) -> MCPServer:
    apps = Apps()
    scope = (
        " Places come from a worldwide city and town gazetteer: no street addresses, sights or businesses; lines "
        f"between stops are a {STRAIGHT} and carry no travel time."
        if local
        else ""
    )

    @apps.tool(
        resource_uri=APP_URI,
        description=(
            "Plan or update a named trip in one call: geocodes every stop, routes through them in order, saves the "
            "itinerary under the trip name and shows pins and the route on a map in the chat. Call it again with the "
            "full stop list to change a trip." + scope
        ),
    )
    async def plan_trip(trip: str, stops: list[Stop], mode: Literal["car", "bike", "foot"] = "car") -> CallToolResult:
        if local:
            resolved = []
            for stop in stops:
                found, where = local.resolve(stop.place)
                resolved.append(stop.model_dump() | (found or {}) | {"address": where})
            plan = {"name": trip, "mode": mode, "stops": resolved, "route": None}
            points = [s for s in resolved if "lat" in s]
            if len(points) >= 2:
                plan["route"] = legs(points)
            store.save_trip(plan)
            return shown(describe(plan), trip, pins(resolved), plan["route"])
        if osm.geocoder is None:
            return shown(OFF, trip, [])
        resolved = []
        for stop in stops:
            found = await osm.search(stop.place)
            resolved.append(stop.model_dump() | (found[0] if found else {}))
        plan = {"name": trip, "mode": mode, "stops": resolved, "route": None}
        points = [s for s in resolved if "lat" in s]
        if len(points) >= 2:
            try:
                plan["route"] = await osm.route(points, mode)
            except ValueError as e:
                plan["error"] = str(e)
        store.save_trip(plan)
        return shown(describe(plan), trip, pins(resolved), plan["route"])

    @apps.tool(
        resource_uri=APP_URI,
        description=(
            "Search towns and cities by name, most populous first, optionally near a place; shows them as pins." + scope
            if local
            else "Search places (sights, hotels, restaurants, towns) by name, optionally near a place; shows them as pins."
        ),
    )
    async def search_places(query: str, near: str | None = None, limit: Annotated[int, Field(ge=1, le=10)] = 5) -> CallToolResult:
        if local:
            found, note = local.search(query, near, limit)
            text = "\n".join(f"{i + 1}. {p['address']} (population {p['population']})" for i, p in enumerate(found))
            return shown(note + (text or "No town or city of that name in the gazetteer."), query, pins(found))
        if osm.geocoder is None:
            return shown(OFF, query, [])
        viewbox = None
        if near:
            centre = await osm.search(near)
            if centre:
                c = centre[0]
                viewbox = [c["lon"] - 0.15, c["lat"] + 0.1, c["lon"] + 0.15, c["lat"] - 0.1]
        found = await osm.search(query, limit=limit, viewbox=viewbox)
        text = "\n".join(f"{i + 1}. {p['name']} ({p['kind']}): {p['address']}" for i, p in enumerate(found))
        return shown(text or "Nothing found.", query, pins(found))

    @apps.tool(
        resource_uri=APP_URI,
        description="Show a saved trip's itinerary and map; without a name, list the saved trips.",
    )
    async def get_itinerary(trip: str | None = None) -> CallToolResult:
        if not trip:
            names = store.trips()
            return shown("Saved trips: " + (", ".join(names) or "none"), "Saved trips", [])
        plan = store.trip(trip)
        if plan is None:
            return shown(f"No trip named '{trip}'. Saved trips: {', '.join(store.trips()) or 'none'}", trip, [])
        return shown(describe(plan), plan["name"], pins(plan["stops"]), plan.get("route"))

    origin = urlsplit(tiles or "")
    domains = [f"{origin.scheme}://{origin.netloc}"] if tiles else []
    apps.add_html_resource(APP_URI, html, title="Map", csp=ResourceCsp(resource_domains=domains))
    return MCPServer("maps", extensions=[apps])


def main() -> None:
    parser = argparse.ArgumentParser(prog="open-webui-maps")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--leaflet", type=Path, required=True)
    parser.add_argument("--geocoder", help="Nominatim-compatible base URL; unset: no place search, the default")
    parser.add_argument("--router", help="OSRM-compatible base URL; unset: no routes, the default")
    parser.add_argument("--tiles", help="tile URL template with {z}/{x}/{y}; unset: no tiles, the default")
    parser.add_argument(
        "--local-data",
        type=Path,
        help="directory with places.db and countries.geojson: city search, straight lines and outlines, no request leaves",
    )
    args = parser.parse_args()
    if args.local_data and (args.geocoder or args.router or args.tiles):
        parser.error("--local-data cannot be combined with --geocoder, --router or --tiles")
    local = Local(args.local_data) if args.local_data else None
    store = Store(args.db)
    osm = Osm(store, geocoder=args.geocoder, router=args.router)
    server = build_server(osm, store, page(args.leaflet, args.tiles, local), args.tiles, local)
    server.run("streamable-http", host="127.0.0.1", port=args.port, stateless_http=True, json_response=True)
