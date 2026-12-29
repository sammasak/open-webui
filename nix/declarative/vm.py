import json

DB = "/var/lib/open-webui/data/webui.db"
SECRET = "synthetic-deepgram-credential"


def up():
    machine.wait_until_succeeds("curl -sf http://127.0.0.1:8080/health", timeout=900)
    return json.loads(machine.succeed("curl -sf http://127.0.0.1:8080/api/config"))["features"]


def single():
    units = machine.succeed("systemctl list-units --all --plain --no-legend 'open-webui*'").strip().splitlines()
    assert len(units) == 1 and " running " in f" {units[0]} ", units
    listeners = machine.succeed("ss -Hltn 'sport = :8080'").strip().splitlines()
    assert len(listeners) == 1, listeners


machine.wait_for_unit("multi-user.target")
machine.succeed(f"install -d -m 0700 /run/keys && printf {SECRET} > /run/keys/deepgram")
machine.succeed("systemctl start open-webui")
features = up()
assert features["enable_ldap"] is True and features["enable_login_form"] is True, features
assert machine.succeed(f"sqlite3 {DB} 'select count(*) from user'").strip() == "0"
preset = f"sqlite3 {DB} \"select name || ' ' || json_extract(meta, '$.managed_by') from model\""
assert machine.succeed(preset).strip() == "Synthetic VM Preset open-webui-declarative"
assert machine.succeed(f"sqlite3 {DB} \"select count(*) from config where key = 'ldap.enable'\"").strip() == "0"
single()

token = json.loads(machine.succeed(
    "curl -sf -H 'Content-Type: application/json' http://127.0.0.1:8080/api/v1/auths/signup "
    "-d '{\"name\": \"Admin\", \"email\": \"admin@example.com\", \"password\": \"Synthetic-pass-1234\"}'"
))["token"]
status = machine.succeed(
    f"curl -s -o /tmp/ldap.json -w '%{{http_code}}' -H 'Authorization: Bearer {token}' "
    "-H 'Content-Type: application/json' "
    "http://127.0.0.1:8080/api/v1/auths/admin/config/ldap -d '{\"enable_ldap\": false}'"
).strip()
refused = json.loads(machine.succeed("cat /tmp/ldap.json"))
assert status == "403" and "ldap.enable" in refused["detail"], (status, refused)
assert up()["enable_ldap"] is True
assert machine.succeed(f"sqlite3 {DB} \"select count(*) from config where key = 'ldap.enable'\"").strip() == "0"

pid = machine.succeed("systemctl show -P MainPID open-webui").strip()
machine.succeed(f"tr '\\0' '\\n' < /proc/{pid}/environ | grep -qx DEEPGRAM_API_KEY={SECRET}")
machine.fail(f"systemctl show -P Environment open-webui | grep -q {SECRET}")
machine.fail(f"grep -rqs {SECRET} /etc/systemd /run/current-system/ $(systemctl show -P Environment open-webui | tr ' ' '\\n' | sed -n 's/^OPEN_WEBUI_MANAGED_CONFIG=//p')")

machine.succeed(
    f"sqlite3 {DB} \"insert or replace into config(key, value, updated_at) values "
    "('ldap.enable', 'false', 0), ('ui.enable_login_form', 'false', 0)\""
)
machine.succeed("systemctl restart open-webui")
features = up()
assert features["enable_ldap"] is True, features
assert features["enable_login_form"] is False, features
single()

base = machine.succeed("readlink -f /run/current-system").strip()
machine.succeed("/run/current-system/specialisation/plain/bin/switch-to-configuration test")
features = up()
assert features["enable_ldap"] is False and features["enable_login_form"] is False, features
single()

machine.succeed(f"{base}/bin/switch-to-configuration test")
features = up()
assert features["enable_ldap"] is True and features["enable_login_form"] is False, features
single()
print(json.dumps({"rolled_back_to": base, "features": {k: features[k] for k in ("enable_ldap", "enable_login_form")}}))
