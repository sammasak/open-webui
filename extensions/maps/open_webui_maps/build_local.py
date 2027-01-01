import argparse
import json
import sqlite3
from pathlib import Path

from open_webui_maps.local import OUTLINES, PLACES

LIMIT = 4_000_000


def places(cities: Path, out: Path) -> None:
    db = sqlite3.connect(out)
    db.executescript(
        "CREATE TABLE place (id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL,"
        " lat REAL NOT NULL, lon REAL NOT NULL, population INTEGER NOT NULL);"
        "CREATE TABLE key (key TEXT NOT NULL, id INTEGER NOT NULL, UNIQUE (key, id));"
    )
    with cities.open(encoding="utf-8") as rows:
        for row in rows:
            f = row.rstrip("\n").split("\t")
            place = int(f[0])
            db.execute("INSERT INTO place VALUES (?, ?, ?, ?, ?, ?)", (place, f[1], f[8], float(f[4]), float(f[5]), int(f[14] or 0)))
            names = {f[1], f[2], *f[3].split(",")}
            db.executemany("INSERT OR IGNORE INTO key VALUES (?, ?)", ((n.strip().casefold(), place) for n in names if n.strip()))
    db.commit()
    db.execute("VACUUM")
    db.close()


def outlines(countries: Path, out: Path) -> None:
    def rounded(c):
        return round(c, 2) if isinstance(c, float) else [rounded(x) for x in c]

    features = [
        {
            "type": "Feature",
            "properties": {"name": f["properties"].get("NAME", "")},
            "geometry": {"type": f["geometry"]["type"], "coordinates": rounded(f["geometry"]["coordinates"])},
        }
        for f in json.loads(countries.read_text())["features"]
        if f.get("geometry")
    ]
    text = json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))
    if len(text) > LIMIT or "<" in text:
        raise ValueError(f"outlines are {len(text)} bytes or contain '<'; the map page must stay under 5 MB")
    out.write_text(text)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="open-webui-maps-build-local", description="Build the --local-data directory from GeoNames and Natural Earth files"
    )
    parser.add_argument("cities", type=Path, help="GeoNames cities500.txt (tab-separated, unzipped)")
    parser.add_argument("countries", type=Path, help="Natural Earth admin 0 countries as GeoJSON")
    parser.add_argument("out", type=Path, help="output directory, created if missing")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    places(args.cities, args.out / PLACES)
    outlines(args.countries, args.out / OUTLINES)


if __name__ == "__main__":
    main()
