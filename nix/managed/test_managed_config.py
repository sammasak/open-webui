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

SECRET = "synthetic-deepgram-credential"
CONNECTION = {
    "url": "http://127.0.0.1:9/openapi",
    "path": "openapi.json",
    "type": "openapi",
    "auth_type": "none",
    "forward_cookies": False,
    "headers": None,
    "key": "",
    "config": {"enable": False},
    "info": None,
}
DECLARED = {
    "tools.sandbox.enable": ("ENABLE_TOOL_SANDBOX", "True"),
    "tools.sandbox.engine": ("TOOL_SANDBOX_ENGINE", "monty"),
    "code_execution.enable": ("ENABLE_CODE_EXECUTION", "False"),
    "code_execution.engine": ("CODE_EXECUTION_ENGINE", "jupyter"),
    "code_interpreter.enable": ("ENABLE_CODE_INTERPRETER", "False"),
    "code_interpreter.engine": ("CODE_INTERPRETER_ENGINE", "jupyter"),
    "ldap.enable": ("ENABLE_LDAP", "False"),
    "auth.mfa.enable": ("ENABLE_MFA", "False"),
    "auth.enable_api_keys": ("ENABLE_API_KEYS", "True"),
    "auth.enable_reauthentication": ("ENABLE_REAUTHENTICATION", "False"),
    "ui.enable_login_form": ("ENABLE_LOGIN_FORM", "True"),
    "ui.enable_signup": ("ENABLE_SIGNUP", "True"),
    "ui.default_user_role": ("DEFAULT_USER_ROLE", "user"),
    "automations.code_timeout": ("AUTOMATION_CODE_TIMEOUT", "45"),
    "web.search.engine": ("WEB_SEARCH_ENGINE", "searxng"),
    "audio.stt.deepgram.api_key": ("DEEPGRAM_API_KEY", SECRET),
    "user.permissions": ("USER_PERMISSIONS_CHAT_FILE_UPLOAD", "False"),
    "tool_server.connections": ("TOOL_SERVER_CONNECTIONS", json.dumps([CONNECTION])),
}
EXPECTED = {
    "tools.sandbox.enable": True,
    "tools.sandbox.engine": "monty",
    "code_execution.enable": False,
    "code_execution.engine": "jupyter",
    "code_interpreter.enable": False,
    "code_interpreter.engine": "jupyter",
    "ldap.enable": False,
    "auth.mfa.enable": False,
    "auth.enable_api_keys": True,
    "auth.enable_reauthentication": False,
    "ui.enable_login_form": True,
    "ui.enable_signup": True,
    "ui.default_user_role": "user",
    "automations.code_timeout": 45,
    "web.search.engine": "searxng",
    "audio.stt.deepgram.api_key": SECRET,
    "tool_server.connections": [CONNECTION],
}
MANAGED = sorted(DECLARED)
PROBE = "ui.enable_community_sharing"
ADMIN_FORM = {
    "ENABLE_TOOL_SANDBOX": "tools.sandbox.enable",
    "ENABLE_LOGIN_FORM": "ui.enable_login_form",
    "ENABLE_SIGNUP": "ui.enable_signup",
    "ENABLE_API_KEYS": "auth.enable_api_keys",
    "ENABLE_REAUTHENTICATION": "auth.enable_reauthentication",
    "ENABLE_MFA": "auth.mfa.enable",
    "DEFAULT_USER_ROLE": "ui.default_user_role",
    "AUTOMATION_CODE_TIMEOUT": "automations.code_timeout",
}
CODE_FORM = {
    "ENABLE_CODE_EXECUTION": "code_execution.enable",
    "CODE_EXECUTION_ENGINE": "code_execution.engine",
    "ENABLE_CODE_INTERPRETER": "code_interpreter.enable",
    "CODE_INTERPRETER_ENGINE": "code_interpreter.engine",
}
WORK = Path(os.environ["MANAGED_CONFIG_WORK"])


def refusal(*keys):
    return {
        "detail": f"Managed by the deployment configuration and read-only here: {', '.join(sorted(keys))}. "
        "Nothing was changed."
    }


def other(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "-changed"
    if isinstance(value, list):
        return [*value, {**CONNECTION, "url": "http://127.0.0.1:9/other"}]
    if isinstance(value, dict):
        return {**value, "synthetic_extra": True}
    raise AssertionError(type(value))


class Server:
    def __init__(self):
        self.data = WORK / "data"
        self.data.mkdir(parents=True, exist_ok=True)
        (WORK / "frontend" / "static").mkdir(parents=True, exist_ok=True)
        (WORK / "static").mkdir(exist_ok=True)
        (WORK / "home").mkdir(exist_ok=True)
        managed = WORK / "managed.json"
        managed.write_text(json.dumps(MANAGED))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(WORK / "home"),
            "DATA_DIR": str(self.data),
            "STATIC_DIR": str(WORK / "static"),
            "FRONTEND_BUILD_DIR": str(WORK / "frontend"),
            "WEBUI_SECRET_KEY": "synthetic-managed-config-check",
            "OFFLINE_MODE": "True",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "BYPASS_EMBEDDING_AND_RETRIEVAL": "True",
            "ENABLE_OLLAMA_API": "False",
            "ENABLE_OPENAI_API": "False",
            "ENABLE_VERSION_UPDATE_CHECK": "False",
            "OPEN_WEBUI_MANAGED_CONFIG": str(managed),
            **{env: value for env, value in DECLARED.values()},
        }
        if "PYTHONPATH" in os.environ:
            self.env["PYTHONPATH"] = os.environ["PYTHONPATH"]
        self.proc = None
        self.token = None

    def start(self, **extra):
        self.log = open(WORK / "serve.log", "a")
        self.proc = subprocess.Popen(
            [sys.executable, "-c", "from open_webui import app; app()", "serve", "--host", "127.0.0.1",
             "--port", str(self.port)],
            env={**self.env, **extra}, stdout=self.log, stderr=subprocess.STDOUT,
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

    def restart(self, **extra):
        self.stop()
        self.start(**extra)

    def call(self, method, path, body=None):
        headers = {"Content-Type": "application/json"}
        if self.token:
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
            return dict(db.execute("select key, value from config").fetchall())

    def effective(self):
        return self.ok("GET", "/api/v1/configs/export")

    def state(self):
        return self.rows(), self.effective()


@pytest.fixture(scope="module")
def server():
    s = Server()
    s.start()
    s.token = s.ok("POST", "/api/v1/auths/signup", {
        "name": "Synthetic Admin", "email": "admin@example.com", "password": "Synthetic-pass-1234",
    })["token"]
    s.initial = s.effective()
    yield s
    s.stop()


def refused(server, method, path, body, *keys):
    before = server.state()
    status, text = server.call(method, path, body)
    assert status == 403, (status, text[:500])
    assert json.loads(text) == refusal(*keys)
    assert SECRET not in text and "changed" not in text.replace("Nothing was changed.", "")
    assert server.state() == before


def test_declared_values_are_effective_at_startup(server):
    for key, value in EXPECTED.items():
        assert server.initial[key] == value, key
    assert server.initial["user.permissions"]["chat"]["file_upload"] is False
    assert not set(MANAGED) & set(server.rows())


def test_first_signup_made_an_admin_and_kept_declared_signup(server):
    me = server.ok("GET", "/api/v1/auths/")
    assert me["role"] == "admin"
    assert server.effective()["ui.enable_signup"] is True


@pytest.mark.parametrize("key", MANAGED)
def test_import_change_refused(server, key):
    refused(server, "POST", "/api/v1/configs/import", {"config": {key: other(server.initial[key])}}, key)


@pytest.mark.parametrize("key", MANAGED)
def test_import_mixed_write_refused_whole(server, key):
    body = {"config": {PROBE: not server.effective()[PROBE], key: other(server.initial[key])}}
    refused(server, "POST", "/api/v1/configs/import", body, key)


def test_import_several_managed_named_in_one_refusal(server):
    body = {"config": {key: other(server.initial[key]) for key in MANAGED}}
    refused(server, "POST", "/api/v1/configs/import", body, *MANAGED)


@pytest.mark.parametrize("key", MANAGED)
def test_import_unchanged_echo_passes(server, key):
    server.ok("POST", "/api/v1/configs/import", {"config": {key: server.initial[key]}})
    assert server.effective()[key] == server.initial[key]


def test_import_sandbox_engine_null_refused(server):
    refused(server, "POST", "/api/v1/configs/import", {"config": {"tools.sandbox.engine": None}},
            "tools.sandbox.engine")
    echo = {key: server.initial[key] for key in ("tools.sandbox.enable", "tools.sandbox.engine")}
    server.ok("POST", "/api/v1/configs/import", {"config": echo})
    assert {key: server.effective()[key] for key in echo} == {"tools.sandbox.enable": True,
                                                             "tools.sandbox.engine": "monty"}


@pytest.mark.parametrize("engine", ["synthetic-engine", ""])
def test_admin_form_sandbox_engine_unchanged(server, engine):
    form = server.ok("GET", "/api/v1/auths/admin/config")
    form["TOOL_SANDBOX_ENGINE"] = engine
    assert server.ok("POST", "/api/v1/auths/admin/config", form)["TOOL_SANDBOX_ENGINE"] == "monty"
    assert server.effective()["tools.sandbox.engine"] == "monty"
    assert "tools.sandbox.engine" not in server.rows()


@pytest.mark.parametrize("field", sorted(ADMIN_FORM))
def test_admin_form_change_refused(server, field):
    form = server.ok("GET", "/api/v1/auths/admin/config")
    form[field] = "pending" if field == "DEFAULT_USER_ROLE" else other(form[field])
    refused(server, "POST", "/api/v1/auths/admin/config", form, ADMIN_FORM[field])


def test_admin_form_mixed_write_refused_whole(server):
    form = server.ok("GET", "/api/v1/auths/admin/config")
    form["ENABLE_COMMENTS"] = not form["ENABLE_COMMENTS"]
    form["ENABLE_TOOL_SANDBOX"] = not form["ENABLE_TOOL_SANDBOX"]
    refused(server, "POST", "/api/v1/auths/admin/config", form, "tools.sandbox.enable")


def test_admin_form_echo_and_unmanaged_change_pass(server):
    form = server.ok("GET", "/api/v1/auths/admin/config")
    echoed = server.ok("POST", "/api/v1/auths/admin/config", form)
    assert echoed["sessions_revoked"] is False
    form["ENABLE_COMMENTS"] = not form["ENABLE_COMMENTS"]
    saved = server.ok("POST", "/api/v1/auths/admin/config", form)
    assert saved["ENABLE_COMMENTS"] == form["ENABLE_COMMENTS"]
    assert server.rows()["comments.enable"] == json.dumps(form["ENABLE_COMMENTS"])
    server.comments = form["ENABLE_COMMENTS"]


@pytest.mark.parametrize("field", sorted(CODE_FORM))
def test_code_execution_change_refused(server, field):
    form = server.ok("GET", "/api/v1/configs/code_execution")
    form[field] = other(form[field])
    refused(server, "POST", "/api/v1/configs/code_execution", form, CODE_FORM[field])


def test_code_execution_mixed_refused_and_echo_passes(server):
    form = server.ok("GET", "/api/v1/configs/code_execution")
    mixed = {**form, "CODE_INTERPRETER_PROMPT_TEMPLATE": "synthetic template", "CODE_EXECUTION_ENGINE": "pyodide"}
    refused(server, "POST", "/api/v1/configs/code_execution", mixed, "code_execution.engine")
    assert server.ok("POST", "/api/v1/configs/code_execution", form) == form


def test_ldap_switch(server):
    refused(server, "POST", "/api/v1/auths/admin/config/ldap", {"enable_ldap": True}, "ldap.enable")
    assert server.ok("POST", "/api/v1/auths/admin/config/ldap", {"enable_ldap": False}) == {"ENABLE_LDAP": False}


def test_default_permissions(server):
    permissions = server.ok("GET", "/api/v1/users/default/permissions")
    changed = json.loads(json.dumps(permissions))
    changed["chat"]["file_upload"] = True
    refused(server, "POST", "/api/v1/users/default/permissions", changed, "user.permissions")
    server.ok("POST", "/api/v1/users/default/permissions", permissions)


def test_tool_servers_route(server):
    form = server.ok("GET", "/api/v1/configs/tool_servers")
    changed = {"TOOL_SERVER_CONNECTIONS": other(form["TOOL_SERVER_CONNECTIONS"])}
    refused(server, "POST", "/api/v1/configs/tool_servers", changed, "tool_server.connections")
    server.ok("POST", "/api/v1/configs/tool_servers", form)


def test_retrieval_web_engine_refused_before_reranker_reload(server):
    refused(server, "POST", "/api/v1/retrieval/config/update", {"web": {"WEB_SEARCH_ENGINE": "duckduckgo"}},
            "web.search.engine")


def test_unmanaged_import_changes(server):
    value = not server.effective()[PROBE]
    server.ok("POST", "/api/v1/configs/import", {"config": {PROBE: value}})
    assert server.effective()[PROBE] is value
    assert server.rows()[PROBE] == json.dumps(value)
    server.probe = value


def test_user_setting_changes(server):
    server.ok("POST", "/api/v1/users/user/settings/update", {"ui": {"synthetic_setting": "synthetic"}})
    assert server.ok("GET", "/api/v1/users/user/settings")["ui"]["synthetic_setting"] == "synthetic"


def test_session_survives_refusals(server):
    assert server.ok("GET", "/api/v1/auths/")["email"] == "admin@example.com"


def test_restart_keeps_declared_and_unmanaged_values(server):
    rows = server.rows()
    server.restart()
    effective = server.effective()
    for key in MANAGED:
        assert effective[key] == server.initial[key], key
    assert effective[PROBE] is server.probe
    assert effective["comments.enable"] is server.comments
    assert server.rows() == rows
    assert not set(MANAGED) & set(rows)
    assert server.ok("GET", "/api/v1/users/user/settings")["ui"]["synthetic_setting"] == "synthetic"
    refused(server, "POST", "/api/v1/configs/import", {"config": {"tools.sandbox.enable": False}},
            "tools.sandbox.enable")


def test_reset_on_start_keeps_declared_values(server):
    server.restart(RESET_CONFIG_ON_START="True")
    effective = server.effective()
    for key in MANAGED:
        assert effective[key] == server.initial[key], key
    assert effective[PROBE] is server.initial[PROBE]
    assert not set(MANAGED) & set(server.rows())
