import json
import sys
from pathlib import Path

from planner_python import BUILD, call

expected = json.loads(Path(sys.argv[1]).read_text())["build"]
reply = json.loads(call(json.dumps({"protocol": 1, "op": "identity"})))
if not (BUILD == reply["build"] == expected and reply["ok"]):
    sys.exit(f"planner_python build {BUILD} does not match the planning assets build {expected}")
