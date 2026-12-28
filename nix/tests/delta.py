import re
import sys
from pathlib import Path

delta, listing, patches = (open(p, errors="replace").read() for p in sys.argv[1:4])
limit, upstream, source = int(sys.argv[4]), Path(sys.argv[5]), sys.argv[6].rstrip("/") + "/"
files = [m.removeprefix(source) for m in re.findall(r"^Files \S+ and (\S+) differ$", listing, flags=re.M)]
owned = [f for f in files if (upstream / f).exists()]
added = [f for f in files if f not in owned]
parts = re.findall(r"^diff -ruN \S+ (\S+)\n(.*?)(?=^diff -ruN |\Z)", delta, flags=re.M | re.S)
lines = {
    f.removeprefix(source): sum(1 for line in p.split("\n@@", 1)[1].splitlines()[1:] if line[:1] in ("+", "-"))
    for f, p in parts
    if "\n@@" in p
}
changed = sum(n for f, n in lines.items() if f in owned)
binary = re.findall(r"^Binary files \S+ and (\S+) differ$", delta, flags=re.M)
print(f"upstream-owned files changed: {len(owned)}; files added in the upstream tree: {len(added)}; "
      f"binary files: {len(binary)}; changed lines in upstream-owned files: {changed}; "
      f"lines in added files: {sum(n for f, n in lines.items() if f not in owned)}")
for f in owned:
    print(f"  changed {f}")
for f in added:
    print(f"  added {f}")
unlisted = [f for f in files if f"`{f}`" not in patches]
assert not unlisted, f"files differing from upstream missing from PATCHES.md: {unlisted}"
assert changed <= limit, f"{changed} changed lines in upstream-owned files, over {limit}"
