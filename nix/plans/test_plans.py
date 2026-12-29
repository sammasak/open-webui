import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

WORK = Path(os.environ["PLANS_WORK"])
FIXTURE = json.loads(Path(os.environ["PLANS_FIXTURE"]).read_text())
MARKER = "2027-03-28T08:30:00Z"
PASSWORD = "Synthetic-pass-1234"
ROLES = ("owner", "reader", "editor", "outsider", "admin")


def document():
    plan = FIXTURE["plan"]
    return {"zone": plan["zone"], "places": plan["places"], "visits": plan["visits"], "mentions": plan["mentions"]}


def move(base, start="2027-03-28T12:00:00Z", end="2027-03-28T13:00:00Z", **extra):
    return {"v": 1, "op": "reschedule", "plan": None, "base": base, "visit": "v1", "start": start, "end": end, **extra}


class Server:
    def __init__(self, name, python):
        self.work = WORK / name
        self.data = self.work / "data"
        self.data.mkdir(parents=True, exist_ok=True)
        (self.work / "frontend" / "static").mkdir(parents=True, exist_ok=True)
        (self.work / "static").mkdir(exist_ok=True)
        (self.work / "home").mkdir(exist_ok=True)
        self.python = python
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.work / "home"),
            "DATA_DIR": str(self.data),
            "STATIC_DIR": str(self.work / "static"),
            "FRONTEND_BUILD_DIR": str(self.work / "frontend"),
            "WEBUI_SECRET_KEY": "synthetic-plans-check",
            "OFFLINE_MODE": "True",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "BYPASS_EMBEDDING_AND_RETRIEVAL": "True",
            "ENABLE_OLLAMA_API": "False",
            "ENABLE_OPENAI_API": "False",
            "ENABLE_VERSION_UPDATE_CHECK": "False",
        }
        if "PYTHONPATH" in os.environ:
            self.env["PYTHONPATH"] = os.environ["PYTHONPATH"]
        self.tokens = {}
        self.ids = {}

    def start(self):
        self.log = open(self.work / "serve.log", "a")
        self.proc = subprocess.Popen(
            [self.python, "-c", "from open_webui import app; app()", "serve", "--host", "127.0.0.1",
             "--port", str(self.port)],
            env=self.env, stdout=self.log, stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 600
        while True:
            if self.proc.poll() is not None:
                raise SystemExit("open-webui exited:\n" + (self.work / "serve.log").read_text()[-4000:])
            try:
                if self.call(None, "GET", "/health")[0] == 200:
                    return
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise SystemExit("no /health in 600 s:\n" + (self.work / "serve.log").read_text()[-4000:])
            time.sleep(0.5)

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=60)
        self.log.close()

    def call(self, who, method, path, body=None):
        headers = {"Content-Type": "application/json"}
        if who:
            headers["Authorization"] = f"Bearer {self.tokens[who]}"
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data, headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            text = e.read().decode()
            try:
                return e.code, json.loads(text)
            except ValueError:
                return e.code, text

    def ok(self, who, method, path, body=None):
        status, out = self.call(who, method, path, body)
        assert status == 200, (who, method, path, status, out)
        return out

    def users(self):
        signup = {"name": "Synthetic Admin", "email": "admin@example.com", "password": PASSWORD}
        status, out = self.call(None, "POST", "/api/v1/auths/signup", signup)
        assert status == 200, out
        self.tokens["admin"], self.ids["admin"] = out["token"], out["id"]
        for role in ROLES[:4]:
            email = f"{role}@example.com"
            self.ok("admin", "POST", "/api/v1/auths/add",
                    {"name": f"Synthetic {role}", "email": email, "password": PASSWORD, "role": "user"})
            out = self.ok(None, "POST", "/api/v1/auths/signin", {"email": email, "password": PASSWORD})
            self.tokens[role], self.ids[role] = out["token"], out["id"]

    def plan(self, title="Synthetic Trip", **extra):
        return self.ok("owner", "POST", "/api/v1/plans/create", {"title": title, **document(), **extra})

    def share(self, id):
        grants = [
            {"principal_type": "user", "principal_id": self.ids["reader"], "permission": "read"},
            {"principal_type": "user", "principal_id": self.ids["editor"], "permission": "read"},
            {"principal_type": "user", "principal_id": self.ids["editor"], "permission": "write"},
        ]
        self.ok("admin", "POST", f"/api/v1/notes/{id}/access/update", {"access_grants": grants})

    def command(self, who, id, command_id, command):
        return self.call(who, "POST", f"/api/v1/plans/{id}/commands",
                         {"id": command_id, "command": {**command, "plan": id}})

    def stored_bytes(self):
        return b"".join(p.read_bytes() for p in self.data.rglob("*") if p.is_file())

    def cli(self, *args):
        return subprocess.run([self.python, "-m", "open_webui.utils.plans", *args], env=self.env,
                              capture_output=True, text=True, timeout=600)


@pytest.fixture(scope="module")
def server():
    s = Server("enabled", sys.executable)
    s.start()
    s.users()
    yield s
    s.stop()


def test_two_plans_with_the_same_name_stay_independent(server):
    a, b = server.plan(), server.plan()
    assert a["id"] != b["id"] and a["title"] == b["title"]
    assert a["plan"]["id"] == a["id"] and a["plan"]["rev"] == "0"
    status, out = server.command("owner", a["id"], "c-a", move("0"))
    assert status == 200, out
    assert server.ok("owner", "GET", f"/api/v1/plans/{a['id']}")["plan"]["rev"] == "1"
    assert server.ok("owner", "GET", f"/api/v1/plans/{b['id']}")["plan"] == b["plan"]


def test_the_same_place_keeps_two_visits(server):
    plan = server.ok("owner", "GET", f"/api/v1/plans/{server.plan()['id']}")["plan"]
    assert [v["id"] for v in plan["visits"] if v["place"] == "s"] == ["v1", "v2"]


EXPECT = {
    "get": {"owner": 200, "reader": 200, "editor": 200, "outsider": 404, "admin": 404},
    "rename": {"owner": 200, "reader": 403, "editor": 200, "outsider": 404, "admin": 404},
    "command": {"owner": 200, "reader": 403, "editor": 200, "outsider": 404, "admin": 404},
    "delete": {"reader": 403, "editor": 403, "outsider": 404, "admin": 404, "owner": 200},
}


@pytest.mark.parametrize("op", list(EXPECT))
def test_access_matrix(server, op):
    plan = server.plan()
    id = plan["id"]
    server.share(id)
    for n, (who, expected) in enumerate(EXPECT[op].items()):
        if op == "get":
            status, out = server.call(who, "GET", f"/api/v1/plans/{id}")
        elif op == "rename":
            status, out = server.call(who, "POST", f"/api/v1/plans/{id}/rename", {"title": f"Renamed by {who}"})
        elif op == "command":
            rev = server.ok("owner", "GET", f"/api/v1/plans/{id}")["plan"]["rev"]
            hour = 12 + n
            status, out = server.command(who, id, f"c-{who}", move(rev, f"2027-03-28T{hour}:00:00Z",
                                                                    f"2027-03-28T{hour}:30:00Z"))
        else:
            status, out = server.call(who, "DELETE", f"/api/v1/plans/{id}")
        assert status == expected, (op, who, out)
    listed = {who: id in {p["id"] for p in server.ok(who, "GET", "/api/v1/plans/")} for who in ROLES}
    if op == "delete":
        assert not any(listed.values()), listed
        assert server.call("owner", "GET", f"/api/v1/notes/{id}")[0] == 404
    else:
        assert listed == {"owner": True, "reader": True, "editor": True, "outsider": False, "admin": False}


def test_stale_revision_and_duplicate_command(server):
    id = server.plan()["id"]
    status, first = server.command("owner", id, "c1", move("0"))
    assert status == 200 and first["rev"] == "1" and first["replayed"] is False, first
    status, again = server.command("owner", id, "c1", move("0"))
    assert status == 200 and again["rev"] == "1" and again["replayed"] is True, again
    status, out = server.command("owner", id, "c1", move("0", end="2027-03-28T14:00:00Z"))
    assert (status, out["detail"]) == (409, "command_conflict"), out
    status, out = server.command("owner", id, "c2", move("0"))
    assert (status, out["detail"]) == (409, "stale_revision"), out
    plan = server.ok("owner", "GET", f"/api/v1/plans/{id}")["plan"]
    assert plan["rev"] == "1"
    moved = next(v for v in plan["visits"] if v["id"] == "v1")
    assert (moved["start"], moved["end"]) == ("2027-03-28T12:00:00Z", "2027-03-28T13:00:00Z")


def test_private_calendar_material_is_refused_and_never_stored(server):
    id = server.plan()["id"]
    busy = [{"start": MARKER, "end": "2027-03-28T09:45:00Z"}]
    status, out = server.command("owner", id, "c-private", move("0", busy=busy))
    assert (status, out["detail"]) == (422, "unknown_field"), out
    status, out = server.call("owner", "POST", "/api/v1/plans/create",
                              {"title": "Private", **document(), "busy": busy})
    assert status == 422, out
    assert server.ok("owner", "GET", f"/api/v1/plans/{id}")["plan"]["rev"] == "0"
    assert MARKER.encode() not in server.stored_bytes()


def test_rename_restart_and_chat_removal_keep_the_plan(server):
    chat = server.ok("owner", "POST", "/api/v1/chats/new", {"chat": {"title": "Synthetic chat", "messages": []}})
    id = server.plan(origin_chat_id=chat["id"])["id"]
    server.ok("owner", "POST", f"/api/v1/plans/{id}/rename", {"title": "Synthetic Spring Trip"})
    assert server.command("owner", id, "c-restart", move("0"))[0] == 200
    before = server.ok("owner", "GET", f"/api/v1/plans/{id}")
    assert before["title"] == "Synthetic Spring Trip" and before["origin_chat_id"] == chat["id"]
    server.stop()
    server.start()
    assert server.ok("owner", "GET", f"/api/v1/plans/{id}") == before
    assert server.ok("owner", "DELETE", f"/api/v1/chats/{chat['id']}") is True
    assert server.call("owner", "GET", f"/api/v1/chats/{chat['id']}")[0] in (401, 404)
    assert server.ok("owner", "GET", f"/api/v1/plans/{id}") == before


def test_legacy_import_needs_an_explicit_owner_and_folder(server):
    body = json.dumps({"name": "Synthetic Trip", "mode": "car", "route": None, "stops": [
        {"name": "Square", "lat": 39.766, "lon": 2.715},
        {"name": "Unresolved"},
        {"name": "Hill", "lat": 39.768, "lon": 2.713},
    ]})
    export = server.work / "export.json"
    export.write_text(json.dumps({"format": "open-webui-maps-trips", "version": 1,
                                  "trips": [{"key": "synthetic trip", "saved_at": 1.0, "body": body}]}))
    folder = server.ok("owner", "POST", "/api/v1/folders/", {"name": "Synthetic Trips"})["id"]
    common = [str(export), "--trip", "synthetic trip", "--zone", "Europe/Madrid"]
    missing = server.cli("import", *common, "--folder", folder)
    assert missing.returncode == 2, missing.stderr
    run = server.cli("import", *common, "--folder", folder, "--owner", server.ids["outsider"])
    assert run.returncode == 1 and "folder_not_writable" in run.stderr, run.stderr
    run = server.cli("import", *common, "--folder", folder, "--owner", "no-such-user")
    assert run.returncode == 1 and "unknown_owner" in run.stderr, run.stderr
    ids = []
    for _ in range(2):
        run = server.cli("import", *common, "--folder", folder, "--owner", server.ids["owner"])
        assert run.returncode == 0, run.stderr
        ids.append(run.stdout.strip().removeprefix("plans: imported "))
    assert ids[0] != ids[1]
    plans = [server.ok("owner", "GET", f"/api/v1/plans/{id}") for id in ids]
    for plan in plans:
        assert plan["folder_id"] == folder and plan["title"] == "Synthetic Trip"
        assert [p["label"] for p in plan["plan"]["places"]] == ["Square", "Hill"]
        assert plan["plan"]["places"][0]["lat_e6"] == 39766000 and plan["plan"]["visits"] == []
    assert server.call("outsider", "GET", f"/api/v1/plans/{ids[0]}")[0] == 404


def test_concurrent_commands_apply_exactly_once(server):
    id = server.plan()["id"]
    results = {}

    def send(n):
        results[n] = server.command("owner", id, f"race-{n}", move("0", f"2027-03-28T1{n}:00:00Z",
                                                                  f"2027-03-28T1{n}:30:00Z"))

    threads = [threading.Thread(target=send, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    won = [n for n, (status, _) in results.items() if status == 200]
    assert len(won) == 1, results
    assert all(status == 409 for n, (status, _) in results.items() if n not in won), results
    plan = server.ok("owner", "GET", f"/api/v1/plans/{id}")["plan"]
    assert plan["rev"] == "1"
    moved = next(v for v in plan["visits"] if v["id"] == "v1")
    assert moved["start"] == f"2027-03-28T1{won[0]}:00:00Z"


def page_create():
    return {"action": "create", "new_id": str(uuid.uuid4()), "title": "Injected", "revision": 0}


def test_native_note_writes_to_a_plan_are_refused(server):
    id = server.plan()["id"]
    server.share(id)
    busy = {"busy": [{"start": MARKER, "end": "2027-03-28T09:45:00Z"}]}
    for who in ("editor", "admin", "owner"):
        status, out = server.call(who, "POST", f"/api/v1/notes/{id}/update", {"data": busy})
        assert (status, out["detail"]) == (403, "plan_note_read_only"), (who, out)
        status, out = server.call(who, "POST", f"/api/v1/notes/{id}/pages/update", page_create())
        assert (status, out["detail"]) == (403, "plan_note_read_only"), (who, out)
        status, out = server.call(who, "POST", f"/api/v1/notes/{id}/history/any/restore")
        assert status == 403, (who, out)
        status, out = server.call(who, "DELETE", f"/api/v1/notes/{id}/delete")
        assert status == 403, (who, out)
    assert server.ok("owner", "GET", f"/api/v1/plans/{id}")["plan"]["rev"] == "0"
    assert MARKER.encode() not in server.stored_bytes()
    note = server.ok("owner", "POST", "/api/v1/notes/create", {"title": "Plain note", "data": {}})
    assert server.call("owner", "POST", f"/api/v1/notes/{note['id']}/update", {"title": "Still plain"})[0] == 200
    assert server.call("owner", "POST", f"/api/v1/notes/{note['id']}/pages/update", page_create())[0] == 200


def test_one_broken_plan_does_not_break_the_list(server):
    good, broken = server.plan()["id"], server.plan()["id"]
    with sqlite3.connect(server.data / "webui.db") as db:
        db.execute("update note set data = json_set(data, '$.plan.rev', 'x') where id = ?", (broken,))
    listed = {p["id"] for p in server.ok("owner", "GET", "/api/v1/plans/")}
    assert good in listed and broken not in listed
    status, out = server.call("owner", "GET", f"/api/v1/plans/{broken}")
    assert status == 422, out


def test_origin_chat_must_belong_to_the_actor(server):
    chat = server.ok("outsider", "POST", "/api/v1/chats/new", {"chat": {"title": "Not yours", "messages": []}})
    status, out = server.call("owner", "POST", "/api/v1/plans/create",
                              {"title": "Synthetic Trip", **document(), "origin_chat_id": chat["id"]})
    assert (status, out["detail"]) == (422, "unknown_chat"), out


def test_base_package_has_no_plan_routes():
    base = Server("base", os.environ["PLANS_BASE_PYTHON"])
    base.start()
    try:
        base.users()
        status, _ = base.call("owner", "POST", "/api/v1/plans/create", {"title": "x", **document()})
        assert status in (404, 405), status
        assert base.call("admin", "GET", "/api/v1/models/base")[0] == 200
    finally:
        base.stop()
