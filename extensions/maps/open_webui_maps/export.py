import json
import sqlite3
import sys

FORMAT = "open-webui-maps-trips"


def export(path: str) -> dict:
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        rows = db.execute("SELECT name, body, at FROM trip ORDER BY name").fetchall()
    return {
        "format": FORMAT,
        "version": 1,
        "trips": [{"key": name, "saved_at": at, "body": body} for name, body, at in rows],
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m open_webui_maps.export STORE")
    json.dump(export(sys.argv[1]), sys.stdout, indent=2)
    sys.stdout.write("\n")
