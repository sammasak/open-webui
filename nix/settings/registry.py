import argparse
import ast
import json
import re
import sys
from pathlib import Path

SECRET = re.compile(r"(^|_)(API_?KEYS?|SECRET|SK|PASSWORD|TOKEN|PRIVATE_KEY|KEY|API_AUTH|WEBHOOK_URL)($|_)", re.I)
NOT_SECRET = re.compile(r"_METHOD$|_ENDPOINTS?$|_EXPIRES_IN$|(?<!WEBHOOK)_URL$", re.I)
PLAIN = {"bool", "int", "float", "object"}
UNIT = re.compile(r"_(MB|KB|BYTES|AGE|TIMEOUT|INTERVAL|SECONDS|MINUTES|HOURS|DAYS|TTL|EXPIRES_IN|DURATION)(?=$|_)", re.I)
FIELDS = ("type", "env", "secret", "default", "defaults", "ambiguous", "conversion", "unit_hint", "separator")
DEPTH = 12
FILE_LINES = 1_000_000
SCOPE = (
    "keys registered in DEFAULT_CONFIG and literal environment names in config.py and env.py, read without executing "
    "them; a key here is discovered, not proven configurable, and unit_hint is taken from names only"
)


def env_call(node: ast.AST) -> str | None:
    if not isinstance(node, ast.Call) or not node.args or not isinstance(node.args[0], ast.Constant):
        return None
    f = node.func
    name = ast.unparse(f)
    if name in ("os.getenv", "os.environ.get", "getenv", "environ.get") and isinstance(node.args[0].value, str):
        return node.args[0].value
    return None


def env_default(node: ast.AST) -> object:
    if isinstance(node, ast.Call) and len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
        return node.args[1].value
    return None


def module_statements(body: list[ast.stmt], nested: bool = False):
    for node in body:
        yield node, nested
        if isinstance(node, (ast.If, ast.For, ast.While, ast.With)):
            yield from module_statements(node.body, True)
            yield from module_statements(getattr(node, "orelse", []), True)
        elif isinstance(node, ast.Try):
            for part in (node.body, node.orelse, node.finalbody, *[h.body for h in node.handlers]):
                yield from module_statements(part, True)


def bound(node: ast.AST) -> set[str]:
    names = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.comprehension):
            names |= {n.id for n in ast.walk(sub.target) if isinstance(n, ast.Name)}
        elif isinstance(sub, ast.Lambda):
            names |= {a.arg for a in sub.args.args}
    return names


class Source:
    def __init__(self, files: list[Path]):
        self.assign: dict[str, list[tuple[int, bool, ast.AST, int]]] = {}
        block = 0
        self.lines: dict[str, int] = {}
        self.env_names: set[str] = set()
        self.default_config: ast.Dict | None = None
        for index, path in enumerate(files):
            tree = ast.parse(path.read_text(), str(path))
            offset = index * FILE_LINES
            for node in ast.walk(tree):
                if hasattr(node, "lineno"):
                    node.lineno += offset
            for node in ast.walk(tree):
                name = env_call(node)
                if name:
                    self.env_names.add(name)
            for node, nested in module_statements(tree.body):
                block += not nested
                targets = []
                if isinstance(node, ast.Assign):
                    targets, value = node.targets, node.value
                elif isinstance(node, ast.AnnAssign) and node.value is not None:
                    targets, value = [node.target], node.value
                for t in targets:
                    if isinstance(t, ast.Name):
                        if t.id == "DEFAULT_CONFIG" and isinstance(value, ast.Dict):
                            self.default_config = value
                        self.assign.setdefault(t.id, []).append((node.lineno, nested, value, block))
                        self.lines.setdefault(t.id, node.lineno - offset)

    def reaching(self, name: str, line: int) -> list[tuple[int, ast.AST]]:
        before = [a for a in self.assign.get(name, []) if a[0] < line]
        top = [i for i, a in enumerate(before) if not a[1]]
        if top:
            return [(a[0], a[2]) for a in before[top[-1]:]]
        return [(a[0], a[2]) for a in before if before and a[3] == before[-1][3]]

    def lookup(self, name: str, line: int) -> ast.AST | None:
        values = [v for _, v in self.reaching(name, line)]
        if not values:
            return None
        return values[0] if len(values) == 1 else ast.BoolOp(op=ast.Or(), values=values)

    def key(self, node: ast.AST) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        value = self.lookup(node.id, node.lineno) if isinstance(node, ast.Name) else None
        if isinstance(value, ast.Constant):
            return str(value.value)
        raise ValueError(f"unresolved DEFAULT_CONFIG key {ast.unparse(node)}")

    def trace(self, node: ast.AST, depth: int = 0, limit: float = float("inf")) -> tuple[set[str], list[object]]:
        envs: set[str] = set()
        defaults: list[object] = []
        local = bound(node)
        for sub in ast.walk(node):
            name = env_call(sub)
            if name:
                envs.add(name)
                defaults.append(env_default(sub))
            elif isinstance(sub, ast.Name) and sub.id not in local and depth < DEPTH:
                for line, value in self.reaching(sub.id, min(sub.lineno, limit)):
                    e, d = self.trace(value, depth + 1, line)
                    envs |= e
                    defaults += d
        return envs, defaults

    def resolve(self, node: ast.AST) -> ast.AST:
        hops, limit = 0, float("inf")
        while isinstance(node, ast.Name) and hops < DEPTH:
            found = self.reaching(node.id, min(node.lineno, limit))
            if not found:
                break
            limit = found[-1][0]
            node = found[0][1] if len(found) == 1 else ast.BoolOp(op=ast.Or(), values=[v for _, v in found])
            hops += 1
        return node


def kind(node: ast.AST) -> str:
    if isinstance(node, (ast.BoolOp, ast.IfExp)):
        parts = node.values if isinstance(node, ast.BoolOp) else [node.body, node.orelse]
        kinds = {kind(p) for p in parts} - {"unknown", "NoneType"}
        if "json" in kinds and kinds <= {"json", "list", "object", "str"}:
            return "json"
        return kinds.pop() if len(kinds) == 1 else "unknown"
    text = ast.unparse(node)
    if isinstance(node, ast.Dict):
        return "object"
    if isinstance(node, (ast.List, ast.ListComp)) or ".split(" in text:
        return "list"
    if isinstance(node, ast.Compare) or re.search(r"==\s*'true'|in \(?'true'", text):
        return "bool"
    if isinstance(node, ast.Call):
        f = ast.unparse(node.func)
        if f in ("int", "float"):
            return f
        if f.endswith("json.loads") or f.endswith("loads"):
            return "json"
        if env_call(node):
            return "str"
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("lower", "upper", "strip"):
            return "str" if kind(node.func.value) == "str" else "unknown"
    if isinstance(node, ast.Constant):
        return type(node.value).__name__
    return "unknown"


def entry(src: Source, value: ast.AST, symbol: str | None) -> dict[str, object]:
    resolved = src.resolve(value)
    envs, defaults = src.trace(value)
    out: dict[str, object] = {"type": kind(resolved), "env": sorted(envs)}
    if symbol:
        out["symbol"] = symbol
        out["line"] = src.lines.get(symbol)
    literal = [d for d in defaults if d is not None]
    if len(envs) == 1 and len(set(literal)) == 1:
        out["default"] = literal[0]
    elif len(envs) > 1 and literal:
        out["defaults"] = [str(d) for d in literal]
    names = [*sorted(envs), *([symbol] if symbol else [])]
    if out["type"] not in PLAIN and any(SECRET.search(n) and not NOT_SECRET.search(n) for n in names):
        out["secret"] = True
    unit = next((ms[-1].group(1).upper() for n in names if (ms := list(UNIT.finditer(n)))), None)
    if out["type"] in ("int", "float", "str", "unknown") and unit:
        out["unit_hint"] = unit
    split = re.search(r"\.split\('([^']+)'\)", ast.unparse(resolved))
    if out["type"] == "list" and split:
        out["separator"] = split.group(1)
    if len(envs) > 1:
        out["ambiguous"] = True
    if any(isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Mult, ast.Div)) for n in ast.walk(resolved)):
        out["conversion"] = True
    return out


def registry(backend: Path, version: str) -> dict[str, object]:
    src = Source([backend / "env.py", backend / "config.py"])
    if src.default_config is None:
        raise ValueError("no DEFAULT_CONFIG dict in config.py")
    settings: dict[str, object] = {}
    nested: dict[str, object] = {}
    for k, v in zip(src.default_config.keys, src.default_config.values, strict=True):
        key = src.key(k)
        if key in settings:
            raise ValueError(f"duplicate DEFAULT_CONFIG key {key}")
        symbol = v.id if isinstance(v, ast.Name) else None
        settings[key] = entry(src, v, symbol)
        resolved = src.resolve(v)
        if isinstance(resolved, ast.Dict):
            stack = [(key, resolved)]
            while stack:
                prefix, d = stack.pop()
                for nk, nv in zip(d.keys, d.values, strict=True):
                    if not isinstance(nk, ast.Constant):
                        continue
                    path = f"{prefix}.{nk.value}"
                    inner = src.resolve(nv)
                    if isinstance(inner, ast.Dict):
                        stack.append((path, inner))
                    else:
                        nested[path] = entry(src, nv, nv.id if isinstance(nv, ast.Name) else None)
    gaps = sorted(k for k, v in settings.items() if not v["env"])
    untyped = sorted(k for k, v in settings.items() if v["type"] == "unknown")
    units = sorted(k for k, v in {**settings, **nested}.items() if "unit_hint" in v)
    return {
        "format_version": 1,
        "version": version,
        "scope": SCOPE,
        "counts": {
            "default_config": len(settings),
            "nested_leaves": len(nested),
            "without_env": len(gaps),
            "untyped": len(untyped),
            "distinct_literal_env_names": len(src.env_names),
            "unit_hints": len(units),
        },
        "gaps": gaps,
        "untyped": untyped,
        "units": units,
        "env_names": sorted(src.env_names),
        "settings": dict(sorted(settings.items())),
        "nested": dict(sorted(nested.items())),
    }


def drift(old: dict[str, object], new: dict[str, object]) -> list[str]:
    a_env, b_env = set(old["env_names"]), set(new["env_names"])
    out = [f"added env {n}" for n in sorted(b_env - a_env)] + [f"removed env {n}" for n in sorted(a_env - b_env)]
    for scope in ("settings", "nested"):
        a, b = old[scope], new[scope]
        assert isinstance(a, dict) and isinstance(b, dict)
        out += [f"added {scope} {k}" for k in sorted(b.keys() - a.keys())]
        out += [f"removed {scope} {k}" for k in sorted(a.keys() - b.keys())]
        for k in sorted(a.keys() & b.keys()):
            for field in FIELDS:
                if a[k].get(field) != b[k].get(field):
                    out.append(f"changed {scope} {k} {field}: {a[k].get(field)!r} -> {b[k].get(field)!r}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(prog="settings-registry")
    parser.add_argument("backend", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    new = registry(args.backend, args.version)
    if args.check is None:
        json.dump(new, sys.stdout, indent=1, sort_keys=False, default=str)
        print()
        return 0
    changes = drift(json.loads(args.check.read_text()), new)
    for c in changes:
        print(c)
    print(f"settings registry: {len(changes)} drift entries against {args.check.name}")
    return 1 if changes else 0


if __name__ == "__main__":
    sys.exit(main())
