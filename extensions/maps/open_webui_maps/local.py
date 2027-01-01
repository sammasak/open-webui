import json
import math
import sqlite3
from itertools import pairwise
from pathlib import Path
from urllib.parse import quote

PLACES = "places.db"
OUTLINES = "countries.geojson"
EARTH_KM = 6371.0088
NEAR_KM = 100
DOMINANT = 10
STRAIGHT = "straight line, no road route"
ATTRIBUTION = "Places: GeoNames, CC BY 4.0. Country outlines: Natural Earth."


def km(a: dict, b: dict) -> float:
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dp, dl = p2 - p1, math.radians(b["lon"] - a["lon"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(h))


def arc(a: dict, b: dict, steps: int = 32) -> list[tuple[float, float]]:
    def xyz(p):
        lat, lon = math.radians(p["lat"]), math.radians(p["lon"])
        return math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)

    u, v = xyz(a), xyz(b)
    angle = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(u, v, strict=True)))))
    if angle < 1e-9:
        return [(a["lat"], a["lon"]), (b["lat"], b["lon"])]
    out = []
    for i in range(steps + 1):
        t = i / steps
        s, r = math.sin((1 - t) * angle) / math.sin(angle), math.sin(t * angle) / math.sin(angle)
        x, y, z = (s * p + r * q for p, q in zip(u, v, strict=True))
        out.append((math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))))
    return out


def polyline(points: list[tuple[float, float]]) -> str:
    out, last = [], (0, 0)
    for lat, lon in points:
        cur = (round(lat * 1e5), round(lon * 1e5))
        for d in (cur[0] - last[0], cur[1] - last[1]):
            v = ~(d << 1) if d < 0 else d << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        last = cur
    return "".join(out)


def legs(points: list[dict]) -> dict:
    parts = [km(a, b) for a, b in pairwise(points)]
    line = [p for a, b in pairwise(points) for p in arc(a, b)]
    return {"straight": True, "geometry": polyline(line), "km": round(sum(parts), 1), "legs": [{"km": round(d, 1)} for d in parts]}


class Local:
    def __init__(self, directory: Path):
        self.db = sqlite3.connect(f"file:{quote(str(directory / PLACES))}?mode=ro", uri=True, check_same_thread=False)
        self.outlines = (directory / OUTLINES).read_text()
        json.loads(self.outlines)

    def matches(self, query: str) -> list[dict]:
        name, _, country = (part.strip() for part in query.partition(","))
        rows = self.db.execute(
            "SELECT DISTINCT p.id, p.name, p.country, p.lat, p.lon, p.population FROM key k JOIN place p ON p.id = k.id "
            "WHERE k.key = ? AND (? = '' OR p.country = ?) ORDER BY p.population DESC, p.id",
            (name.casefold(), country.upper(), country.upper()),
        ).fetchall()
        return [
            {"name": n, "country": c, "address": f"{n}, {c}", "lat": lat, "lon": lon, "population": pop, "kind": "city"}
            for _, n, c, lat, lon, pop in rows
        ]

    def resolve(self, query: str) -> tuple[dict | None, str]:
        found = self.matches(query)
        if not found:
            return None, "NOT FOUND in the city gazetteer, ask for a town or city name"
        if len(found) > 1 and found[1]["population"] * DOMINANT >= found[0]["population"]:
            options = "; ".join(f"{p['address']} (population {p['population']})" for p in found[:5])
            return None, f"AMBIGUOUS, not placed: {len(found)} places match: {options}; ask which one, then write it as 'Name, CC'"
        return found[0], found[0]["address"]

    def search(self, query: str, near: str | None, limit: int) -> tuple[list[dict], str]:
        found = self.matches(query)
        note = ""
        if near:
            centre, where = self.resolve(near)
            if centre is None:
                note = f"'{near}' was not used to narrow the search: {where}\n"
            else:
                found = sorted((p for p in found if km(centre, p) <= NEAR_KM), key=lambda p: km(centre, p))
                note = f"Within {NEAR_KM} km of {centre['address']}, nearest first:\n"
        return found[:limit], note
