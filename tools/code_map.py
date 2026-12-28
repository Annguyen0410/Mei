"""Static function-level code map for litebrowser/. Usage: python tools/code_map.py

Writes CODE_MAP.md at the project root. Links are best-effort: dynamic calls are
missed, and a name matched only by being unique in the project is marked "?".
"""
import ast
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
funcs = {}    # id -> (class name, line, node)
imports = {}  # module -> {alias: dotted target}


def collect(mod, node, prefix="", cls=""):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef):
            collect(mod, child, f"{prefix}{child.name}.", f"{prefix}{child.name}")
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs[f"{mod}:{prefix}{child.name}"] = (cls, child.lineno, child)
            collect(mod, child, f"{prefix}{child.name}.", cls)
        else:
            collect(mod, child, prefix, cls)


for path in sorted((ROOT / "litebrowser").rglob("*.py")):
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts.pop()
    mod = ".".join(parts)
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    table = imports[mod] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.asname:
                    table[a.asname] = a.name
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level:
                package = parts if is_package else parts[:-1]
                package = package[: len(package) - n.level + 1]
                base = ".".join(package + ([base] if base else []))
            for a in n.names:
                table[a.asname or a.name] = f"{base}.{a.name}"
    collect(mod, tree)

by_name = defaultdict(list)
for fid in funcs:
    by_name[fid.split(":")[1].split(".")[-1]].append(fid)


def resolve(mod, cls, expr):
    """Return (function id, guessed) or None."""
    if isinstance(expr, ast.Name):
        fid = f"{mod}:{expr.id}"
        if fid in funcs:
            return fid, False
        target = imports[mod].get(expr.id, "")
        if "." in target:
            fid = ":".join(target.rsplit(".", 1))
            if fid in funcs:
                return fid, False
    elif isinstance(expr, ast.Attribute):
        if isinstance(expr.value, ast.Name):
            owner = expr.value.id
            if owner in ("self", "cls"):
                fid = f"{mod}:{cls}.{expr.attr}"
                if fid in funcs:
                    return fid, False
                found = by_name.get(expr.attr, [])
                return (found[0], True) if len(found) == 1 else None
            fid = f"{imports[mod].get(owner)}:{expr.attr}"
            if fid in funcs:
                return fid, False
    return None


calls = defaultdict(dict)
called_by = defaultdict(set)
for fid, (cls, _line, node) in funcs.items():
    mod = fid.split(":")[0]
    for n in ast.walk(node):
        if not isinstance(n, ast.Call):
            continue
        # Arguments cover callbacks such as signal.connect(self.on_click).
        for expr in [n.func, *n.args, *(k.value for k in n.keywords)]:
            hit = resolve(mod, cls, expr)
            if hit and hit[0] != fid:
                calls[fid][hit[0]] = hit[1]
                called_by[hit[0]].add(fid)

out = ["# Code map", "", f"{len(funcs)} functions. `->` calls, `<-` called by.", ""]
current = None
for fid in sorted(funcs, key=lambda f: (f.split(":")[0], funcs[f][1])):
    mod, name = fid.split(":")
    if mod != current:
        current = mod
        out += ["", f"## {mod}", ""]
    out.append(f"- `{name}` (L{funcs[fid][1]})")
    if calls[fid]:
        out.append("  - -> " + ", ".join(t + (" ?" if g else "") for t, g in sorted(calls[fid].items())))
    if called_by[fid]:
        out.append("  - <- " + ", ".join(sorted(called_by[fid])))

(ROOT / "CODE_MAP.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"CODE_MAP.md: {len(funcs)} functions")
