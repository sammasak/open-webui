import re
import sys
from pathlib import Path

delta, patches, limit = open(sys.argv[1]).read(), open(sys.argv[2]).read(), int(sys.argv[3])
upstream, source = Path(sys.argv[4]), sys.argv[5].rstrip("/") + "/"
parts = re.split(r"^diff -ruN \S+ (\S+)\n", delta, flags=re.M)[1:]
owned, added, changed = [], [], 0
for target, section in zip(parts[0::2], parts[1::2], strict=True):
    path = target.removeprefix(source)
    (owned if (upstream / path).exists() else added).append(path)
    hunks = section.split("\n@@", 1)[1] if "\n@@" in section else ""
    changed += sum(1 for line in hunks.splitlines()[1:] if line[:1] in ("+", "-"))
print(f"upstream-owned files changed: {len(owned)}; files added in the upstream tree: {len(added)}; changed lines: {changed}")
for f in owned:
    print(f"  changed {f}")
for f in added:
    print(f"  added {f}")
unlisted = [f for f in owned + added if f"`{f}`" not in patches]
assert not unlisted, f"files differing from upstream missing from PATCHES.md: {unlisted}"
assert changed <= limit, f"{changed} changed lines against upstream, over {limit}"
