import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "registry.py"


def run(backend: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), str(backend), "--version", "0.0.0", *extra],
                          capture_output=True, text=True, check=False)


def check(name: str, got: object, want: object) -> None:
    if got != want:
        print(f"FAIL {name}: got {got!r}, want {want!r}", file=sys.stderr)
        sys.exit(1)
    print(f"PASS {name}")


with tempfile.TemporaryDirectory() as d:
    work = Path(d) / "backend"
    shutil.copytree(HERE / "fixture", work, copy_function=shutil.copyfile)
    for f in work.iterdir():
        f.chmod(0o644)
    work.chmod(0o755)
    done = run(work)
    check("fixture generates", done.returncode, 0)
    reg = json.loads(done.stdout)
    s = reg["settings"]
    check("keys", sorted(s), sorted(["ui.name", "auth.signup", "net.timeout", "file.max_size", "tool_server.connections",
                                      "openai.api_key", "ui.prompt_suggestions", "user.permissions",
                                      "openai.keys", "x.max", "x.conf", "x.engine"]))
    check("constant key resolves through env.py", s["ui.name"]["env"], ["WEBUI_NAME"])
    check("bool", s["auth.signup"]["type"], "bool")
    check("default", s["auth.signup"]["default"], "True")
    check("int", s["net.timeout"]["type"], "int")
    check("conversion flagged", s["file.max_size"].get("conversion"), True)
    check("unit hints", (s["net.timeout"].get("unit_hint"), s["file.max_size"].get("unit_hint")), ("TIMEOUT", "MB"))
    check("env names listed", "AIOHTTP_CLIENT_TIMEOUT" in reg["env_names"], True)
    check("try branch traced", (s["tool_server.connections"]["env"], s["tool_server.connections"]["type"]),
          (["TOOL_SERVER_CONNECTIONS"], "json"))
    check("alias is ambiguous and secret", (s["openai.api_key"].get("ambiguous"), s["openai.api_key"].get("secret")),
          (True, True))
    check("gap listed", reg["gaps"], ["ui.prompt_suggestions"])
    check("comprehension variable is not traced", (s["openai.keys"]["env"], s["openai.keys"].get("separator")),
          (["KEYS"], ";"))
    check("alias defaults kept", s["openai.api_key"].get("defaults"), [""])
    check("re-read keeps one default", (s["x.max"]["type"], s["x.max"].get("default")), ("int", "4"))
    check("lowered env string is a str", (s["x.engine"]["type"], s["x.engine"].get("default")), ("str", "Alpha"))
    check("temp name stays in its block", s["x.conf"]["env"], ["CONF_JSON"])
    check("nested permission expanded", reg["nested"]["user.permissions.chat.delete"]["env"],
          ["USER_PERMISSIONS_CHAT_DELETE"])
    baseline = Path(d) / "baseline.json"
    baseline.write_text(done.stdout)
    check("no drift against itself", run(work, "--check", str(baseline)).returncode, 0)

    config = (work / "config.py").read_text()
    seeded = {
        "addition": (config.replace("    'auth.signup': ENABLE_SIGNUP,\n",
                                    "    'auth.signup': ENABLE_SIGNUP,\n    'auth.extra': ENABLE_SIGNUP,\n"),
                     "added settings auth.extra"),
        "removal": (config.replace("    'net.timeout': TIMEOUT,\n", ""), "removed settings net.timeout"),
        "type change": (config.replace("TIMEOUT = int(os.getenv('AIOHTTP_CLIENT_TIMEOUT', '300'))",
                                       "TIMEOUT = os.getenv('AIOHTTP_CLIENT_TIMEOUT', '300')"),
                        "changed settings net.timeout type: 'int' -> 'str'"),
        "default change": (config.replace("'AIOHTTP_CLIENT_TIMEOUT', '300'", "'AIOHTTP_CLIENT_TIMEOUT', '30'"),
                           "changed settings net.timeout default: '300' -> '30'"),
        "conversion": (config.replace("TIMEOUT = int(os.getenv('AIOHTTP_CLIENT_TIMEOUT', '300'))",
                                      "TIMEOUT = int(os.getenv('AIOHTTP_CLIENT_TIMEOUT', '300')) * 60"),
                       "changed settings net.timeout conversion: None -> True"),
        "alias default": (config.replace("os.getenv('OPENAI_KEY_ALIAS', '')", "os.getenv('OPENAI_KEY_ALIAS', 'sk')"),
                          "changed settings openai.api_key defaults: [''] -> ['sk']"),
        "re-read default": (config.replace("os.getenv('MAXC', '4')", "os.getenv('MAXC', '5')"),
                            "changed settings x.max default: '4' -> '5'"),
        "startup env name": (config + "\nSTARTUP = os.getenv('NEW_STARTUP_FLAG', '')\n", "added env NEW_STARTUP_FLAG"),
    }
    for name, (text, want) in seeded.items():
        (work / "config.py").write_text(text)
        done = run(work, "--check", str(baseline))
        check(f"seeded {name}: fails", done.returncode, 1)
        check(f"seeded {name}: reported", want in done.stdout, True)
    (work / "config.py").write_text(config)
