import argparse
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.apps import Apps, ResourceCsp
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, Field

from open_webui_maps.osm import Osm, Store

APP_URI = "ui://maps/map.html"
TILES = "https://tile.openstreetmap.org"


class Stop(BaseModel):
    place: str = Field(description="A place name or address, specific enough to geocode, e.g. 'Louvre, Paris'")
    day: int = Field(default=1, ge=1, description="Trip day of this stop, starting at 1")
    note: str = Field(default="", description="What to do there, opening hours, bookings")


def page(leaflet: Path) -> str:
    template = files("open_webui_maps").joinpath("map.html").read_text()
    js = (leaflet / "leaflet.js").read_text()
    if "</script" in js.lower():
        raise ValueError("leaflet.js cannot be inlined")
    return template.replace("/*LEAFLET_CSS*/", (leaflet / "leaflet.css").read_text()).replace("/*LEAFLET_JS*/", js)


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
    if route:
        legs = ", ".join(f"{i + 1}->{i + 2} {leg['km']} km {leg['minutes']} min" for i, leg in enumerate(route["legs"]))
        lines.append(f"Route: {route['km']} km, {route['minutes']} min in total; legs: {legs}")
    elif trip.get("error"):
        lines.append(f"No route: {trip['error']}")
    return "\n".join(lines)


def shown(text: str, title: str, points: list[dict], route: dict | None = None) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        _meta={"map": {"title": title, "pins": points, "route": route and route["geometry"]}},
    )


def build_server(osm: Osm, store: Store, html: str) -> MCPServer:
    apps = Apps()

    @apps.tool(
        resource_uri=APP_URI,
        description=(
            "Plan or update a named trip in one call: geocodes every stop, routes through them in order, saves the "
            "itinerary under the trip name and shows pins and the route on a map in the chat. Call it again with the "
            "full stop list to change a trip."
        ),
    )
    async def plan_trip(trip: str, stops: list[Stop], mode: Literal["car", "bike", "foot"] = "car") -> CallToolResult:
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
        description="Search places (sights, hotels, restaurants, towns) by name, optionally near a place; shows them as pins.",
    )
    async def search_places(query: str, near: str | None = None, limit: Annotated[int, Field(ge=1, le=10)] = 5) -> CallToolResult:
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

    apps.add_html_resource(APP_URI, html, title="Map", csp=ResourceCsp(resource_domains=[TILES]))
    return MCPServer("maps", extensions=[apps])


def main() -> None:
    parser = argparse.ArgumentParser(prog="open-webui-maps")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--leaflet", type=Path, required=True)
    args = parser.parse_args()
    store = Store(args.db)
    server = build_server(Osm(store), store, page(args.leaflet))
    server.run("streamable-http", host="127.0.0.1", port=args.port, stateless_http=True, json_response=True)
