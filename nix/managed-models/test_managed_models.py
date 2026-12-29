import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

WORK = Path(os.environ["MANAGED_MODELS_WORK"])
DECLARED = WORK / "models.json"
PUBLIC = [{"principal_type": "anyone", "principal_id": "*", "permission": "read"}]
GROUP = [{"principal_type": "group", "principal_id": "synthetic-group", "permission": "read"}]
FIXTURE = {
    "synthetic-planner": {
        "name": "Synthetic Planner",
        "base_model_id": "synthetic-base",
        "params": {"temperature": 0.2, "system": "Plan a synthetic trip."},
        "meta": {"description": "Synthetic preset", "tags": [{"name": "synthetic"}]},
        "access_grants": PUBLIC,
    },
    "synthetic-reviewer": {"name": "Synthetic Reviewer", "base_model_id": "synthetic-base"},
    "synthetic-retiree": {"name": "Synthetic Retiree", "base_model_id": "synthetic-base", "access_grants": PUBLIC},
}
RENAMED = {
    **{k: v for k, v in FIXTURE.items() if k != "synthetic-retiree"},
    "synthetic-planner": {**FIXTURE["synthetic-planner"], "name": "Synthetic Trip Planner", "access_grants": GROUP},
}
TAKEN = {"name": "Synthetic Taken", "base_model_id": "synthetic-base"}
CURRENT = {**RENAMED, "synthetic-taken": {**TAKEN, "adopt": True}}
TABLES = ("model", "model_history", "access_grant")


def refusal(*ids):
    return {"detail": f"Managed by the deployment configuration and read-only here: {', '.join(sorted(ids))}. "
            "Nothing was changed."}


class Server:
    def __init__(self):
        self.data = WORK / "data"
        self.data.mkdir(parents=True, exist_ok=True)
        (WORK / "frontend" / "static").mkdir(parents=True, exist_ok=True)
        (WORK / "static").mkdir(exist_ok=True)
        (WORK / "home").mkdir(exist_ok=True)
        DECLARED.write_text("{}")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(WORK / "home"),
            "DATA_DIR": str(self.data),
            "STATIC_DIR": str(WORK / "static"),
            "FRONTEND_BUILD_DIR": str(WORK / "frontend"),
            "WEBUI_SECRET_KEY": "synthetic-managed-models-check",
            "OFFLINE_MODE": "True",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "BYPASS_EMBEDDING_AND_RETRIEVAL": "True",
            "ENABLE_OLLAMA_API": "False",
            "ENABLE_OPENAI_API": "False",
            "ENABLE_VERSION_UPDATE_CHECK": "False",
            "OPEN_WEBUI_MANAGED_MODELS": str(DECLARED),
        }
        if "PYTHONPATH" in os.environ:
            self.env["PYTHONPATH"] = os.environ["PYTHONPATH"]
        self.token = None

    def start(self):
        self.log = open(WORK / "serve.log", "a")
        self.proc = subprocess.Popen(
            [sys.executable, "-c", "from open_webui import app; app()", "serve", "--host", "127.0.0.1",
             "--port", str(self.port)],
            env=self.env, stdout=self.log, stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 600
        while True:
            if self.proc.poll() is not None:
                raise SystemExit("open-webui exited:\n" + (WORK / "serve.log").read_text()[-4000:])
            try:
                if self.call("GET", "/health")[0] == 200:
                    return
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise SystemExit("no /health in 600 s:\n" + (WORK / "serve.log").read_text()[-4000:])
            time.sleep(0.5)

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=60)
        self.log.close()

    def call(self, method, path, body=None, auth=True):
        headers = {"Content-Type": "application/json"}
        if self.token and auth:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data, headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def ok(self, method, path, body=None):
        status, text = self.call(method, path, body)
        assert status == 200, (method, path, status, text[:500])
        return json.loads(text)

    def rows(self):
        with sqlite3.connect(f"file:{self.data / 'webui.db'}?mode=ro", uri=True) as db:
            return {t: sorted(map(repr, db.execute(f"select * from {t}").fetchall())) for t in TABLES}

    def grants(self, id):
        with sqlite3.connect(f"file:{self.data / 'webui.db'}?mode=ro", uri=True) as db:
            return sorted(db.execute("select principal_type, principal_id, permission from access_grant "
                                     "where resource_type = 'model' and resource_id = ?", (id,)).fetchall())

    def record(self, id):
        with sqlite3.connect(f"file:{self.data / 'webui.db'}?mode=ro", uri=True) as db:
            return [sorted(map(repr, db.execute(f"select * from {t} where {c} = ?", (id,)).fetchall()))
                    for t, c in (("model", "id"), ("model_history", "model_id"), ("access_grant", "resource_id"))]

    def config_rows(self):
        with sqlite3.connect(f"file:{self.data / 'webui.db'}?mode=ro", uri=True) as db:
            return sorted(map(repr, db.execute("select * from config").fetchall()))

    def direct(self, mode, *args):
        run = subprocess.run([sys.executable, str(Path(__file__).with_name("direct.py")), mode, *args], env=self.env,
                             capture_output=True, text=True, timeout=600)
        assert run.returncode == 0, run.stderr[-4000:]
        line = next(line for line in run.stdout.splitlines() if line.startswith("direct: "))
        return json.loads(line.removeprefix("direct: "))

    def models(self):
        with sqlite3.connect(f"file:{self.data / 'webui.db'}?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            return {r["id"]: {**dict(r), "meta": json.loads(r["meta"])} for r in db.execute("select * from model")}

    def reconcile(self, mode, spec):
        DECLARED.write_text(json.dumps(spec))
        run = subprocess.run([sys.executable, "-m", "open_webui.utils.managed_models", mode], env=self.env,
                             capture_output=True, text=True, timeout=600)
        steps = [line.removeprefix("managed-models: ") for line in run.stdout.splitlines()
                 if line.startswith("managed-models: ")]
        return run.returncode, steps, run.stderr

    def applied(self, spec):
        rc, steps, err = self.reconcile("apply", spec)
        assert rc == 0, err[-4000:]
        return steps

    def user_model(self, id, name):
        return self.ok("POST", "/api/v1/models/create", {
            "id": id, "name": name, "base_model_id": "synthetic-base", "meta": {"description": "user owned"},
            "params": {},
        })


@pytest.fixture(scope="module")
def server():
    s = Server()
    s.start()
    s.token = s.ok("POST", "/api/v1/auths/signup", {
        "name": "Synthetic Admin", "email": "admin@example.com", "password": "Synthetic-pass-1234",
    })["token"]
    s.admin = s.ok("GET", "/api/v1/auths/")["id"]
    s.user_model("user-planner", "Synthetic Planner")
    s.user_owned = s.models()["user-planner"]
    yield s
    s.stop()


def test_dry_run_changes_nothing(server):
    before = server.rows()
    rc, steps, err = server.reconcile("plan", FIXTURE)
    assert rc == 0, err[-4000:]
    assert steps == [
        "would create synthetic-planner 'Synthetic Planner'",
        "would create synthetic-reviewer 'Synthetic Reviewer'",
        "would create synthetic-retiree 'Synthetic Retiree'",
    ]
    assert server.rows() == before


def test_apply_twice_second_run_changes_nothing(server):
    assert len(server.applied(FIXTURE)) == 3
    models = server.models()
    for id, item in FIXTURE.items():
        assert models[id]["name"] == item["name"]
        assert models[id]["meta"]["managed_by"] == "open-webui-declarative"
        assert models[id]["is_active"] == 1
    seen = server.ok("GET", "/api/v1/models/model?id=synthetic-planner")
    assert seen["params"]["temperature"] == 0.2 and seen["meta"]["description"] == "Synthetic preset"
    assert [(g["principal_type"], g["principal_id"], g["permission"]) for g in seen["access_grants"]] == [
        ("anyone", "*", "read")]
    before = server.rows()
    assert server.applied(FIXTURE) == ["no changes"]
    assert server.rows() == before
    assert server.models()["user-planner"] == server.user_owned


def test_rename_and_retire(server):
    rc, steps, err = server.reconcile("plan", RENAMED)
    assert rc == 0, err[-4000:]
    assert steps == [
        "would rename synthetic-planner 'Synthetic Planner' -> 'Synthetic Trip Planner'",
        "would retire synthetic-retiree",
    ]
    count = len(server.models())
    server.applied(RENAMED)
    models = server.models()
    assert len(models) == count
    assert sorted(m["id"] for m in models.values() if "Planner" in m["name"]) == ["synthetic-planner", "user-planner"]
    assert models["synthetic-planner"]["name"] == "Synthetic Trip Planner"
    assert server.grants("synthetic-planner") == [("group", "synthetic-group", "read")]
    assert models["synthetic-retiree"]["is_active"] == 0
    assert models["synthetic-retiree"]["meta"]["managed_by"] == "open-webui-declarative"
    assert models["user-planner"] == server.user_owned
    before = server.rows()
    assert server.applied(RENAMED) == ["no changes"]
    assert server.rows() == before


def test_collision_fails_and_adoption_is_explicit(server):
    if "synthetic-taken" not in server.models():
        server.user_model("synthetic-taken", "Synthetic Taken By A User")
    before = server.rows()
    rc, steps, err = server.reconcile("apply", {**RENAMED, "synthetic-taken": TAKEN, "synthetic-new": TAKEN})
    assert rc != 0
    assert "synthetic-taken" in err and "nothing was changed" in err
    assert steps == []
    assert server.rows() == before
    server.applied({**RENAMED, "synthetic-taken": {**TAKEN, "adopt": True}})
    taken = server.models()["synthetic-taken"]
    assert taken["name"] == "Synthetic Taken" and taken["meta"]["managed_by"] == "open-webui-declarative"
    assert taken["user_id"] == server.admin


def test_managed_writes_refused(server):
    spec = CURRENT
    DECLARED.write_text(json.dumps(spec))
    planner = server.ok("GET", "/api/v1/models/model?id=synthetic-planner")
    history = server.ok("GET", "/api/v1/models/model/history?id=synthetic-planner")
    edited = {**planner, "name": "Synthetic Admin Edit"}
    writes = [
        ("POST", "/api/v1/models/model/update", edited, ["synthetic-planner"]),
        ("POST", "/api/v1/models/model/delete", {"id": "synthetic-planner"}, ["synthetic-planner"]),
        ("POST", "/api/v1/models/model/toggle?id=synthetic-reviewer", None, ["synthetic-reviewer"]),
        ("POST", "/api/v1/models/model/access/update", {"id": "synthetic-reviewer", "access_grants": PUBLIC},
         ["synthetic-reviewer"]),
        ("POST", "/api/v1/models/model/update/version?id=synthetic-planner",
         {"version_id": history[-1]["id"]}, ["synthetic-planner"]),
        ("DELETE", f"/api/v1/models/model/history/{history[-1]['id']}?id=synthetic-planner", None,
         ["synthetic-planner"]),
        ("POST", "/api/v1/models/import", {"models": [{**edited, "id": "synthetic-taken"}]}, ["synthetic-taken"]),
        ("POST", "/api/v1/models/create", {**edited, "id": "synthetic-reviewer"}, ["synthetic-reviewer"]),
        ("POST", "/api/v1/models/sync", {"models": []}, sorted(spec)),
        ("DELETE", "/api/v1/models/delete/all", None, sorted(spec)),
    ]
    for method, path, body, ids in writes:
        before = server.rows()
        status, text = server.call(method, path, body)
        assert status == 403, (path, status, text[:500])
        assert json.loads(text) == refusal(*ids), path
        assert server.rows() == before, path


def test_unmanaged_writes_pass(server):
    owned = server.ok("GET", "/api/v1/models/model?id=user-planner")
    updated = server.ok("POST", "/api/v1/models/model/update", {**owned, "name": "Synthetic Planner Edited"})
    assert updated["name"] == "Synthetic Planner Edited"
    assert server.ok("POST", "/api/v1/models/model/delete", {"id": "synthetic-retiree"}) is True
    assert "synthetic-retiree" not in server.models()


def test_unauthenticated_and_malformed_writes(server):
    DECLARED.write_text(json.dumps(CURRENT))
    before = server.rows()
    for method, path in (("DELETE", "/api/v1/models/delete/all"), ("POST", "/api/v1/models/sync")):
        status, text = server.call(method, path, {"models": []}, auth=False)
        assert status == 401, (path, status, text[:500])
        assert not any(id in text for id in CURRENT), text
    for body in ({"id": ["synthetic-planner"]}, {"id": {"synthetic-planner": 1}}, {"models": "synthetic-planner"}):
        status, text = server.call("POST", "/api/v1/models/model/delete", body)
        assert 400 <= status < 500, (body, status, text[:500])
    assert server.rows() == before


def router(id):
    return {"id": id, "name": f"Synthetic Router {id}", "meta": {"routes": [{"model_id": "synthetic-base"}]}}


def test_router_models_cannot_delete_a_declared_preset(server):
    dormant = {"name": "Synthetic Dormant", "base_model_id": "synthetic-base", "is_active": False,
               "access_grants": PUBLIC}
    server.applied({**CURRENT, "synthetic-dormant": dormant})
    before = server.record("synthetic-dormant")
    assert before[0] and before[1] and before[2]
    added = server.call("POST", "/api/v1/configs/router_models", {"ROUTER_MODELS": [router("synthetic-dormant")]})
    removed = server.call("POST", "/api/v1/configs/router_models", {"ROUTER_MODELS": []})
    assert server.record("synthetic-dormant") == before, "declared record changed"
    assert added[0] == 403 and json.loads(added[1]) == refusal("synthetic-dormant"), added
    assert removed[0] == 200, removed

    server.ok("POST", "/api/v1/configs/router_models", {"ROUTER_MODELS": [router("synthetic-routed")]})
    server.applied({**CURRENT, "synthetic-dormant": dormant, "synthetic-routed": TAKEN})
    before = server.record("synthetic-routed")
    removed = server.call("POST", "/api/v1/configs/router_models", {"ROUTER_MODELS": []})
    imported = server.call("POST", "/api/v1/configs/import", {"config": {"router.models": []}})
    assert server.record("synthetic-routed") == before, "declared record changed"
    assert removed[0] == 403 and json.loads(removed[1]) == refusal("synthetic-routed"), removed
    assert imported[0] == 403 and json.loads(imported[1]) == refusal("synthetic-routed"), imported
    server.ok("POST", "/api/v1/configs/router_models", {"ROUTER_MODELS": [router("synthetic-routed")]})


WRAPPED = [
    "Models._write_model",
    "Models._delete_models",
    "Models.update_model_updated_at_by_id",
    "Models.toggle_model_by_id",
    "ModelHistories.delete_history_entry",
    "AccessGrants.replace_access_grants",
    "AccessGrants.grant_access",
    "AccessGrants.revoke_access",
    "AccessGrants.revoke_all_access",
    "AccessGrants.set_access_control",
]


def layer(server, unwrap=None):
    server.applied(CURRENT)
    if len(server.ok("GET", "/api/v1/models/model/history?id=synthetic-planner")) < 2:
        draft = {**CURRENT["synthetic-planner"], "name": "Synthetic Planner Draft"}
        server.applied({**CURRENT, "synthetic-planner": draft})
        server.applied(CURRENT)
    DECLARED.write_text(json.dumps({**CURRENT, "synthetic-unborn": TAKEN}))
    current = server.ok("GET", "/api/v1/models/model?id=synthetic-planner")["version_id"]
    history = server.ok("GET", "/api/v1/models/model/history?id=synthetic-planner")
    old = next(entry["id"] for entry in history if entry["id"] != current)
    before = server.rows()
    out = server.direct("layer", "synthetic-planner", old, "synthetic-unborn", *([unwrap] if unwrap else []))
    assert out["wrapped"] == WRAPPED, out["wrapped"]
    return before, out


def test_data_layer_refuses_declared_ids(server):
    before, out = layer(server)
    assert server.rows() == before, "declared record changed"
    assert "synthetic-unborn" not in server.models()
    refused = "refused: " + refusal("synthetic-planner")["detail"]
    for name in ("update_model_by_id", "delete_model_by_id", "delete_history_entry"):
        assert out[name] == refused, (name, out)
    assert out["delete_all_models"].startswith("refused: ") and out["sync_models"].startswith("refused: "), out
    assert not any(v.startswith("error") for k, v in out.items() if k != "wrapped"), out


def test_chat_tool_cannot_edit_a_declared_preset(server):
    server.applied(CURRENT)
    before = server.rows()
    out = server.direct("tool", "synthetic-planner", server.admin)
    assert server.rows() == before, "declared record changed"
    assert out["view"]["id"] == "synthetic-planner", out
    assert out["update"] == {"error": refusal("synthetic-planner")["detail"]}, out
    owned = server.direct("tool", "user-planner", server.admin)
    assert owned["update"]["id"] == "user-planner", owned


def test_import_naming_a_declared_id_refused(server):
    server.applied(CURRENT)
    server.ok("POST", "/api/v1/configs/router_models", {"ROUTER_MODELS": [router("synthetic-routed")]})
    server.applied({**CURRENT, "synthetic-routed": {**TAKEN, "adopt": True}})
    arena = {"id": "synthetic-reviewer", "name": "Synthetic Arena",
             "meta": {"model_ids": ["synthetic-base"], "access_grants": []}}
    routed = router("synthetic-routed")
    imports = [
        ({"evaluation.arena.enable": False, "evaluation.arena.models": [arena]}, ["synthetic-reviewer"]),
        ({"router.models": [routed, router("synthetic-planner")]}, ["synthetic-planner", "synthetic-routed"]),
        ({"router.models": [{**routed, "meta": {**routed["meta"], "access_grants": []}}]}, ["synthetic-routed"]),
    ]
    for config, ids in imports:
        before = server.config_rows(), server.rows()
        status, text = server.call("POST", "/api/v1/configs/import", {"config": config})
        assert (server.config_rows(), server.rows()) == before, config
        assert status == 403 and json.loads(text) == refusal(*ids), (status, text[:500])


def test_legacy_arena_row_naming_a_declared_id(server):
    server.applied(CURRENT)
    before = server.record("synthetic-reviewer")
    out = server.direct("heal", "synthetic-reviewer")
    assert server.record("synthetic-reviewer") == before, "declared record changed"
    assert "synthetic-reviewer" in out["router_ids"], out
    assert server.call("GET", "/api/models")[0] == 200


@pytest.mark.parametrize("name", WRAPPED)
def test_each_wrapped_writer_is_needed(server, name):
    before, out = layer(server, name)
    assert server.rows() != before, f"{name} unwrapped and nothing changed: {out}"
