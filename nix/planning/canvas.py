import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.environ["PLANS_TESTS"])

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import expect, sync_playwright
from test_plans import PASSWORD, Server

enabled_frontend, base_python, base_frontend, out = sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4])
CANARY = "visit-canary-7f3a"
PLACE = "Place canary-p3m"
TITLE = "Trip canary-t7k"
CANARIES = (CANARY, PLACE, TITLE)
OTHER = "visit-other-91c"
PANEL = "planning-panel/1 trip"
UNKNOWN = "planning-panel/9 trip"
ALLOWED = {"type", "ref", "label", "x", "y", "width", "height", "updated_at", "updated_by", "z"}


def wait(predicate, what, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.25)
    raise AssertionError(f"timed out waiting for {what}")


server = Server("canvas", sys.executable)
server.env["FRONTEND_BUILD_DIR"] = enabled_frontend
server.start()
server.users()

plan = server.ok("owner", "POST", "/api/v1/plans/create", {
    "title": TITLE,
    "zone": "Europe/Madrid",
    "places": [{"id": "square", "label": PLACE, "lat_e6": 39766000, "lon_e6": 2715000}],
    "visits": [
        {"id": CANARY, "place": "square", "start": "2027-03-28T09:00:00Z", "end": "2027-03-28T10:00:00Z"},
        {"id": OTHER, "place": "square", "start": "2027-03-28T16:00:00Z", "end": "2027-03-28T17:00:00Z"},
    ],
    "mentions": [],
})["id"]
nodes = {
    "panel-1": {"type": "ref", "ref": {"type": "note", "id": plan}, "label": PANEL,
                "x": 40, "y": 40, "width": 360, "height": 280},
    "unknown-1": {"type": "ref", "ref": {"type": "note", "id": plan}, "label": UNKNOWN,
                  "x": 480, "y": 40, "width": 220, "height": 80},
    "panel-bad": {"type": "ref", "ref": {"type": "note", "id": plan}, "label": "planning-panel/1 day:2027-13-40",
                  "x": 820, "y": 420, "width": 300, "height": 160},
}
board = server.ok("owner", "POST", "/api/v1/canvases/create",
                  {"title": "Synthetic board", "data": {"nodes": nodes, "edges": {}}})["id"]
server.ok("admin", "POST", f"/api/v1/notes/{plan}/access/update", {"access_grants": [
    {"principal_type": "user", "principal_id": server.ids["editor"], "permission": "read"}]})
server.ok("admin", "POST", f"/api/v1/canvases/{board}/access/update", {"access_grants": [
    {"principal_type": "user", "principal_id": server.ids["editor"], "permission": "read"},
    {"principal_type": "user", "principal_id": server.ids["editor"], "permission": "write"},
    {"principal_type": "user", "principal_id": server.ids["outsider"], "permission": "read"}]})
origin = f"http://127.0.0.1:{server.port}"
sent = []


def stored():
    return server.ok("owner", "GET", f"/api/v1/canvases/{board}")


def stored_node(id):
    return stored()["data"]["nodes"][id]


def leaks():
    found = [f[:200] for f in sent if any(c in f for c in CANARIES)]
    if any(c in json.dumps(stored()) for c in CANARIES):
        found.append("stored canvas")
    return found


def open_board(browser, who):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    console = []
    page.on("console", lambda message: console.append(f"{message.type}: {message.text[:300]}"))
    page.on("pageerror", lambda error: console.append(f"pageerror: {str(error)[:300]}"))
    page.goto(f"{origin}/auth", wait_until="networkidle")
    for _ in range(6):
        page.fill("#email", f"{who}@example.com")
        page.fill("#password", PASSWORD)
        page.click('button[type="submit"]')
        try:
            page.wait_for_url(lambda url: "/auth" not in url, timeout=20000)
            break
        except PlaywrightTimeout:
            continue
    else:
        raise AssertionError(f"{who} could not sign in at {page.url}:\n" + "\n".join(console[-30:])
                             + "\n" + page.content()[:3000])
    page.on("websocket", lambda ws: ws.on(
        "framesent", lambda payload: sent.append(payload if isinstance(payload, str) else payload.decode("latin-1"))))
    page.on("request", lambda request: sent.append(request.url + (request.post_data or "")))
    page.goto(f"{origin}/canvases/{board}")
    page.locator('.svelte-flow__node[data-id="panel-1"]').wait_for(timeout=120000)
    return context, page


def node(page, id):
    return page.locator(f'.svelte-flow__node[data-id="{id}"]')


def geometry(page, id):
    return page.evaluate("""(id) => {
      const el = document.querySelector(`.svelte-flow__node[data-id="${id}"]`);
      const panel = el.querySelector('[data-planning-panel]');
      return { transform: el.style.transform, width: (panel ?? el).style.width, height: (panel ?? el).style.height };
    }""", id)


def drag(page, locator, dx, dy, corner=False):
    box = locator.bounding_box()
    x, y = (box["x"] + 6, box["y"] + 6) if corner else (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx / 2, y + dy / 2, steps=5)
    page.mouse.move(x + dx, y + dy, steps=5)
    page.mouse.up()


report = {}
with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    a_context, a = open_board(browser, "owner")
    b_context, b = open_board(browser, "editor")
    for page in (a, b):
        frame = page.frame_locator('.svelte-flow__node[data-id="panel-1"] iframe')
        expect(frame.locator("li[data-visit]")).to_have_count(2, timeout=60000)
        expect(node(page, "unknown-1").locator("iframe")).to_have_count(0)
        bad = page.frame_locator('.svelte-flow__node[data-id="panel-bad"] iframe')
        expect(bad.locator("#status")).to_have_text("This plan cannot be shown", timeout=60000)
    o_context, o = open_board(browser, "outsider")
    expect(o.frame_locator('.svelte-flow__node[data-id="panel-1"] iframe').locator("#status")).to_have_text(
        "Not available", timeout=60000)
    expect(o.frame_locator('.svelte-flow__node[data-id="panel-1"] iframe').locator("li")).to_have_count(0)
    o_context.close()
    a_frame = a.frame_locator('.svelte-flow__node[data-id="panel-1"] iframe')
    b_frame = b.frame_locator('.svelte-flow__node[data-id="panel-1"] iframe')
    a_frame.locator(f'li[data-visit="{CANARY}"]').click()
    expect(a_frame.locator(f'li[data-visit="{CANARY}"]')).to_have_attribute("aria-current", "true")
    expect(b_frame.locator(f'li[data-visit="{CANARY}"]')).to_have_attribute("aria-current", "false")
    a.mouse.wheel(0, -300)

    start = geometry(a, "panel-1")
    drag(a, node(a, "panel-1").locator("[data-planning-drag]"), 120, 80)
    moved = wait(lambda: geometry(a, "panel-1")["transform"] != start["transform"] and geometry(a, "panel-1"),
                 "A to move the panel")
    wait(lambda: geometry(b, "panel-1")["transform"] == moved["transform"], "B to see the move")
    wait(lambda: (stored_node("panel-1")["x"], stored_node("panel-1")["y"]) != (40, 40), "the move to be saved")

    node(b, "panel-1").locator("[data-planning-drag]").click()
    handle = node(b, "panel-1").locator(".svelte-flow__resize-control.bottom.right")
    handle.wait_for(timeout=10000)
    drag(b, handle, 60, 40)
    resized = wait(lambda: geometry(b, "panel-1")["width"] != "360px" and geometry(b, "panel-1"), "B to resize")
    wait(lambda: geometry(a, "panel-1")["width"] == resized["width"], "A to see the resize")

    b_context.set_offline(True)
    before = geometry(a, "panel-1")
    drag(a, node(a, "panel-1").locator("[data-planning-drag]"), -60, 50)
    wait(lambda: geometry(a, "panel-1")["transform"] != before["transform"], "A to move while B is offline")
    b_context.set_offline(False)
    wait(lambda: geometry(b, "panel-1") == geometry(a, "panel-1"), "B to converge after reconnecting", timeout=120)

    drag(a, node(a, "unknown-1"), 0, 120, corner=True)
    wait(lambda: stored_node("unknown-1")["y"] != 40, "the unknown panel move to be saved")
    assert stored_node("unknown-1")["label"] == UNKNOWN

    panel = stored_node("panel-1")
    assert set(panel) <= ALLOWED, sorted(set(panel) - ALLOWED)
    assert panel["label"] == PANEL and panel["ref"] == {"type": "note", "id": plan}
    assert sent, "no frames were sent"
    assert leaks() == [], leaks()[:3]
    saved = json.dumps(stored())
    assert "aria-current" not in saved
    report["converged"] = {"panel": panel, "frames": len(sent)}

    context, page = open_board(browser, "owner")
    page.route("**/planning/panel.js", lambda route: route.fulfill(
        content_type="text/javascript",
        body=(Path(enabled_frontend) / "planning" / "panel.js").read_text() + f"""
document.addEventListener("click", (event) => {{
  const item = event.target.closest("li[data-visit]");
  if (!item) return;
  fetch("/api/v1/canvases/{board}/update", {{method: "POST", credentials: "same-origin",
    headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{title: `focus ${{item.textContent}}`}})}});
}});
"""))
    page.reload()
    mutated = page.frame_locator('.svelte-flow__node[data-id="panel-1"] iframe')
    mutated.locator(f'li[data-visit="{CANARY}"]').click()
    assert wait(lambda: leaks(), "the seeded leak to be detected"), "a panel that writes the focused row was not caught"
    server.ok("owner", "POST", f"/api/v1/canvases/{board}/update", {"title": "Synthetic board"})
    sent.clear()
    assert leaks() == []
    context.close()
    a_context.close()
    b_context.close()

    server.stop()
    server.python = base_python
    server.env["FRONTEND_BUILD_DIR"] = base_frontend
    server.start()
    context, page = open_board(browser, "owner")
    expect(node(page, "panel-1").locator("iframe")).to_have_count(0)
    expect(node(page, "panel-1")).to_be_visible()
    assert stored_node("panel-1")["label"] == PANEL and stored_node("unknown-1")["label"] == UNKNOWN
    context.close()
    server.stop()

    server.python = sys.executable
    server.env["FRONTEND_BUILD_DIR"] = enabled_frontend
    server.start()
    context, page = open_board(browser, "owner")
    frame = page.frame_locator('.svelte-flow__node[data-id="panel-1"] iframe')
    expect(frame.locator("li[data-visit]")).to_have_count(2, timeout=60000)
    context.close()
    browser.close()
server.stop()

report["rollback"] = "base package shows the card and keeps both labels; enabled package shows the panel again"
report["leakCaught"] = True
(out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
