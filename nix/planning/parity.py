import gzip
import json
import math
import shutil
import statistics
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import brotli
import planner_python
from playwright.sync_api import sync_playwright

web, fixture_path, build, out = sys.argv[1], Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
fixture = json.loads(fixture_path.read_text())
expect = fixture["expect"]
plan, proposal, day = fixture["plan"], fixture["proposal"], fixture["day"]
viewers = fixture["privateHarnessOnly"]
big = "1798761600123456789"


def review(viewer, plan=plan, command=proposal):
    return {"protocol": 1, "op": "review", "plan": plan, "command": command, "viewer": viewers[viewer]}


def changed(source, **fields):
    return {**source, **fields}


def check(name, call):
    def ask(request):
        reply = call(json.dumps(request))
        assert isinstance(reply, str), (name, type(reply))
        return json.loads(reply), reply

    identity, _ = ask({"protocol": 1, "op": "identity"})
    assert identity["ok"] and identity["build"] == build, (name, identity)

    before, _ = ask({"protocol": 1, "op": "project", "plan": plan, "day": day})
    assert before["visits"] == expect["dayVisitIds"], (name, before)
    assert before["dayPins"] == expect["pinsByPlaceForDay"], (name, before)
    assert before["tripPins"] == expect["pinsByPlaceForTrip"], (name, before)
    assert before["starts"] == expect["beforeLocalStartsForDay"], (name, before)

    shared = {}
    for viewer in viewers:
        reply, text = ask(review(viewer))
        assert reply["ok"], (name, reply)
        for when, key in (("before", "conflictsBefore"), ("after", "conflictsAfter")):
            assert reply["private"][when] == {"known": True, "visits": expect[key][viewer]}, (name, viewer, reply)
        candidate = reply["shared"]["candidate"]
        after, _ = ask({"protocol": 1, "op": "project", "plan": candidate, "day": day})
        assert after["starts"] == expect["afterLocalStartsForDay"], (name, after)
        kept = {v["id"]: v for v in candidate["visits"]}
        for visit in plan["visits"]:
            if visit["id"] in expect["unchangedVisits"]:
                assert kept[visit["id"]] == visit, (name, visit)
        assert candidate["mentions"] == plan["mentions"], name
        assert [c["visit"] for c in reply["shared"]["changes"]] == ["v1"], (name, reply)
        shared[viewer] = json.dumps(reply["shared"], sort_keys=True)
        for busy in viewers["A"]["busy"]:
            assert busy["start"] not in shared[viewer] and busy["end"] not in shared[viewer], name
    assert shared["A"] == shared["B"], name

    errors = expect["revalidationErrors"]
    cases = {
        "baseChanged": review("A", plan=changed(plan, rev=8)),
        "extraField": review("A", command=changed(proposal, note="x")),
        "invalidInterval": review("A", command=changed(proposal, end=proposal["start"])),
    }
    for key, request in cases.items():
        reply, _ = ask(request)
        assert reply == {"ok": False, "protocol": 1, "build": build, "error": {"code": errors[key]}}, (name, key, reply)

    reply, text = ask(review("B", plan=changed(plan, rev=big), command=changed(proposal, base=big)))
    assert reply["shared"]["base"] == big and reply["shared"]["candidate"]["rev"] == big, (name, reply)
    assert f'"base":"{big}"' in text, (name, text)
    return shared["A"]


python_shared = check("python", planner_python.call)
assert planner_python.BUILD == build

site = Path(tempfile.mkdtemp())
shutil.copytree(web, site / "planning")
(site / "index.html").write_text('<!doctype html><title>parity</title><p id="note">Meet in the square</p>')
server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
threading.Thread(target=server.serve_forever, daemon=True).start()
origin = f"http://127.0.0.1:{server.server_port}"

CONNECT = """async () => {
  const started = performance.now();
  const { connect } = await import("/planning/planner.js");
  window.planner = await connect(new URL("/planning/", location.href));
  return { state: window.planner.state, failure: window.planner.failure, ms: performance.now() - started };
}"""


def open_page(browser, route=None):
    context = browser.new_context()
    page = context.new_page()
    seen = []
    page.on("request", lambda request: seen.append(request.url))
    if route:
        page.route(*route)
    page.goto(f"{origin}/index.html")
    return context, page, seen, page.evaluate(CONNECT)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    device = f"Chromium {browser.version} headless, x86_64-linux Nix build sandbox"

    context, page, seen, started = open_page(browser)
    assert started["state"] == "ready", started
    cold = started["ms"]
    browser_shared = check("browser", lambda text: page.evaluate("t => window.planner.call(t)", text))
    assert browser_shared == python_shared
    warm = page.evaluate(
        """async (t) => {
          const out = [];
          for (let i = 0; i < 30; i++) {
            const s = performance.now();
            await window.planner.call(t);
            out.push(performance.now() - s);
          }
          return out;
        }""",
        json.dumps(review("A")),
    )
    stale = page.evaluate(
        """async (t) => {
          const first = window.planner.call(t).then(() => "resolved", (e) => e.message);
          const second = window.planner.call(t);
          return [await first, JSON.parse(await second).ok];
        }""",
        json.dumps(review("A")),
    )
    assert stale == ["stale_reply", True], stale
    assert seen and all(url.startswith(origin + "/") for url in seen), seen
    context.close()

    def refused(route, failure):
        context, page, _, started = open_page(browser, route)
        assert started == {**started, "state": "unavailable", "failure": failure}, started
        blocked = page.evaluate(
            "t => window.planner.call(t).then(() => 'resolved', (e) => e.message)", json.dumps(review("A"))
        )
        assert blocked == failure, blocked
        assert page.evaluate("() => window.planner.canEdit") is False
        assert page.text_content("#note") == "Meet in the square"
        context.close()

    refused(("**/planner_web_bg.wasm", lambda route: route.abort()), "worker_failed")
    refused(
        (
            "**/planning/build.json",
            lambda route: route.fulfill(content_type="application/json", body='{"build":"other","protocol":1}'),
        ),
        "build_mismatch",
    )
    browser.close()

server.shutdown()

sizes = {}
for file in ("planner_web_bg.wasm", "planner_web.js", "worker.js", "planner.js"):
    data = (Path(web) / file).read_bytes()
    sizes[file] = {"raw": len(data), "gzip": len(gzip.compress(data, 9)), "brotli": len(brotli.compress(data))}
ordered = sorted(warm)
report = {
    "device": device,
    "build": build,
    "bytes": sizes,
    "coldMs": round(cold, 2),
    "warmMs": {
        "n": len(warm),
        "median": round(statistics.median(warm), 3),
        "p95": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 3),
    },
    "parity": {"python": True, "browser": True, "sharedEqual": True},
    "failures": {"wasmAborted": "worker_failed", "buildMismatch": "build_mismatch", "staleReply": "stale_reply"},
}
(out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
