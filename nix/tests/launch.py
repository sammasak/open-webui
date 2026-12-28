import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

package, version, work = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
port = 18080
base = f"http://127.0.0.1:{port}"
env = {
    "PATH": os.environ["PATH"],
    "HOME": str(work / "home"),
    "DATA_DIR": str(work / "data"),
    "WEBUI_SECRET_KEY": "open-webui-launch-check",
    "OFFLINE_MODE": "True",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "BYPASS_EMBEDDING_AND_RETRIEVAL": "True",
    "ENABLE_OLLAMA_API": "False",
    "ENABLE_OPENAI_API": "False",
    "ENABLE_VERSION_UPDATE_CHECK": "False",
}
for d in ("home", "data"):
    (work / d).mkdir(parents=True, exist_ok=True)
log = open(work / "serve.log", "w")
server = subprocess.Popen(
    [str(package / "bin/open-webui"), "serve", "--host", "127.0.0.1", "--port", str(port)],
    env=env, stdout=log, stderr=subprocess.STDOUT,
)


def get(path: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(base + path, timeout=10) as r:
        return r.status, r.read()


try:
    deadline = time.monotonic() + 600
    while True:
        if server.poll() is not None:
            raise SystemExit(f"open-webui exited {server.returncode}:\n" + (work / "serve.log").read_text()[-4000:])
        try:
            if get("/health")[0] == 200:
                break
        except OSError:
            pass
        if time.monotonic() > deadline:
            raise SystemExit("open-webui did not answer /health in 600 s:\n" + (work / "serve.log").read_text()[-4000:])
        time.sleep(1)
    started = round(600 - (deadline - time.monotonic()))
    status, body = get("/api/version")
    served = json.loads(body)["version"]
    assert status == 200 and served == version, (status, served, version)
    status, index = get("/")
    assert status == 200 and b"<title>Open WebUI</title>" in index, index[:300]
    status, favicon = get("/static/favicon.png")
    assert status == 200 and favicon.startswith(b"\x89PNG"), favicon[:8]
    print(json.dumps({"version": served, "index_bytes": len(index), "favicon_bytes": len(favicon), "seconds_to_health": started}))
finally:
    server.terminate()
    try:
        server.wait(30)
    except subprocess.TimeoutExpired:
        server.kill()
