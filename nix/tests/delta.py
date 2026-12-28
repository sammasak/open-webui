import re
import sys
from pathlib import Path

delta, patches, limit, upstream = open(sys.argv[1]).read(), open(sys.argv[2]).read(), int(sys.argv[3]), Path(sys.argv[4])
sections = re.split(r"^diff -ruN .*$", delta, flags=re.M)[1:]
owned, added, changed = [], [], 0
for section in sections:
    path = re.search(r"^\+\+\+ /nix/store/[^/]+/(\S+)", section, re.M).group(1)
    if not (upstream / path).exists():
        added.append(path)
        continue
    owned.append(path)
    changed += sum(1 for line in section.splitlines() if line[:1] in "+-" and not line.startswith(("+++ ", "--- ")))
print(f"upstream-owned files changed: {len(owned)}; changed lines: {changed}; files added: {len(added)}")
for f in owned:
    print(f"  changed {f}")
for f in added:
    print(f"  added {f}")
unlisted = [f for f in owned if f"`{f}`" not in patches]
assert not unlisted, f"changed upstream files missing from PATCHES.md: {unlisted}"
assert changed <= limit, f"{changed} changed lines in upstream-owned files, over {limit}"
