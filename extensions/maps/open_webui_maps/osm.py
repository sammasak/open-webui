import asyncio
import json
import sqlite3
import time
from collections.abc import Awaitable, Callable

import httpx

USER_AGENT = "open-webui-maps/0.1 (+https://github.com/sammasak/open-webui)"
PROFILES = {"car": "routed-car", "bike": "routed-bike", "foot": "routed-foot"}


class Limiter:
    def __init__(
        self,
        interval: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.interval = interval
        self.clock = clock
        self.sleep = sleep
        self.lock = asyncio.Lock()
        self.last = float("-inf")

    async def __aenter__(self):
        await self.lock.acquire()
        try:
            wait = self.last + self.interval - self.clock()
            if wait > 0:
                await self.sleep(wait)
        except BaseException:
            self.lock.release()
            raise

    async def __aexit__(self, *exc):
        self.last = self.clock()
        self.lock.release()


class Store:
    def __init__(self, path: str, ttl: float = 30 * 86400):
        self.ttl = ttl
        self.db = sqlite3.connect(path)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, body TEXT NOT NULL, at REAL NOT NULL);"
            "CREATE TABLE IF NOT EXISTS trip (name TEXT PRIMARY KEY, body TEXT NOT NULL, at REAL NOT NULL);"
        )

    def cached(self, key: str):
        row = self.db.execute(
            "SELECT body FROM cache WHERE key = ? AND at > ?", (key, time.time() - self.ttl)
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def cache(self, key: str, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", (key, json.dumps(value), time.time()))
        self.db.commit()

    def trip(self, name: str):
        row = self.db.execute("SELECT body FROM trip WHERE name = ?", (name.strip().lower(),)).fetchone()
        return None if row is None else json.loads(row[0])

    def save_trip(self, trip: dict) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO trip VALUES (?, ?, ?)",
            (trip["name"].strip().lower(), json.dumps(trip), time.time()),
        )
        self.db.commit()

    def trips(self) -> list[str]:
        return [json.loads(r[0])["name"] for r in self.db.execute("SELECT body FROM trip ORDER BY at DESC")]


class Osm:
    def __init__(
        self,
        store: Store,
        geocoder: str | None = None,
        router: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        limiter=None,
    ):
        self.store = store
        self.geocoder = geocoder and geocoder.rstrip("/")
        self.router = router and router.rstrip("/")
        self.egress = frozenset(httpx.URL(u).host for u in (self.geocoder, self.router) if u)
        self.http = httpx.AsyncClient(
            transport=transport, headers={"User-Agent": USER_AGENT}, timeout=20, follow_redirects=False
        )
        self.limits = {host: limiter or Limiter(1.0) for host in self.egress}

    async def get(self, url: str, params: dict):
        key = url + "?" + json.dumps(params, sort_keys=True)
        hit = self.store.cached(key)
        if hit is not None:
            return hit
        host = httpx.URL(url).host
        if host not in self.egress:
            raise ValueError(f"egress to {host} is not allowed")
        async with self.limits[host]:
            response = await self.http.get(url, params=params)
        if response.status_code >= 400:
            try:
                code = response.json().get("code", "")
            except ValueError:
                code = ""
            raise ValueError(f"{host} answered {response.status_code} {code}".strip())
        body = response.json()
        self.store.cache(key, body)
        return body

    async def search(self, query: str, limit: int = 1, viewbox: list[float] | None = None) -> list[dict]:
        params = {"q": query, "format": "jsonv2", "limit": limit, "addressdetails": 0}
        if viewbox:
            params |= {"viewbox": ",".join(f"{v:.5f}" for v in viewbox), "bounded": 1}
        if self.geocoder is None:
            raise ValueError("no geocoding provider is configured")
        rows = await self.get(f"{self.geocoder}/search", params)
        return [
            {
                "name": r.get("name") or r["display_name"].split(",")[0],
                "address": r["display_name"],
                "lat": float(r["lat"]),
                "lon": float(r["lon"]),
                "kind": r.get("type", ""),
            }
            for r in rows
        ]

    async def route(self, points: list[dict], mode: str) -> dict:
        if self.router is None:
            raise ValueError("no routing provider is configured")
        coords = ";".join(f"{p['lon']:.6f},{p['lat']:.6f}" for p in points)
        body = await self.get(
            f"{self.router}/{PROFILES[mode]}/route/v1/driving/{coords}",
            {"overview": "simplified", "geometries": "polyline", "steps": "false"},
        )
        if body.get("code") != "Ok" or not body.get("routes"):
            raise ValueError(f"no route: {body.get('code')}")
        best = body["routes"][0]
        return {
            "geometry": best["geometry"],
            "km": round(best["distance"] / 1000, 1),
            "minutes": round(best["duration"] / 60),
            "legs": [{"km": round(leg["distance"] / 1000, 1), "minutes": round(leg["duration"] / 60)} for leg in best["legs"]],
        }
