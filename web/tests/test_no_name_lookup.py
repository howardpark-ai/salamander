"""No new place finds a session by its name.

A session's name changes (`sala rename`) and a name can be held by two sessions over time; its registry id does not change. Code that matches `row.name == typed`
or keys a dict, a path or a stored key on `row.name` loses the session at the next rename. The ones that were left are listed in name_lookup_allow.txt, one line
each (`file:function:reason`); this test fails on a lookup that is not listed, and on a listed line that no longer matches anything.

What counts as a lookup (every web/src/sala_web/*.py is parsed with `ast`; a "session variable" is `s`, `x`, `sess`, `session`, `row`, `r`, `found` or `self`):
  - a comparison (==, !=, in, not in) of a session's name (`v.name`, `v["name"]`, `v.get("name")`) with anything but a string constant;
  - a session's name used as a dict key (`d[v.name]`, `d.get(v.name)`, `d.pop(...)`, `d.setdefault(...)`, `{v.name: ...}`), as a path part (`dir / v.name`),
    inside `quote(...)`, or after a `:` or `/` in an f-string (`f"tag:{v.name}"`, an address or a key).
In static/*.js: a `"salaweb.` storage key built with `+ name`.
The fix for a hit is to key on the session id, or to resolve a typed name to the id at the edge (sessionref.find / pick / is_ref) and list that one function."""

from __future__ import annotations

import ast
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src" / "sala_web"
ALLOW = HERE / "name_lookup_allow.txt"
SESSION_VARS = {"s", "x", "sess", "session", "row", "r", "found", "self"}
HOW = "key on the session id or resolve a typed name at the edge (sessionref.find / pick / is_ref), then list that function in web/tests/name_lookup_allow.txt"
KEY_CALLS = {"get", "pop", "setdefault"}


def _name_var(n: ast.AST) -> str | None:
    """The session variable whose name `n` reads (`v.name`, `v["name"]`, `v.get("name")`), else None."""
    if isinstance(n, ast.Attribute) and n.attr == "name" and isinstance(n.value, ast.Name):
        v = n.value.id
    elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, ast.Constant) and n.slice.value == "name":
        v = n.value.id
    elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and isinstance(n.func.value, ast.Name)
          and len(n.args) >= 1 and isinstance(n.args[0], ast.Constant) and n.args[0].value == "name"):
        v = n.func.value.id
    else:
        return None
    return v if v in SESSION_VARS else None


def _constant(n: ast.AST) -> bool:
    """A literal: a string or number, or a tuple, list or set of them."""
    return isinstance(n, ast.Constant) or (isinstance(n, (ast.Tuple, ast.List, ast.Set)) and all(_constant(e) for e in n.elts))


def _walk(node: ast.AST, fn: str):
    for c in ast.iter_child_nodes(node):
        inner = c.name if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
        yield c, inner
        yield from _walk(c, inner)


def scan_source(source: str, filename: str) -> list[tuple[str, str, int, str]]:
    """The name lookups of one module: (file, function, line, source text)."""
    out = []
    for n, fn in _walk(ast.parse(source), "<module>"):
        hit = False
        if isinstance(n, ast.Compare) and all(isinstance(o, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)) for o in n.ops):
            sides = [n.left, *n.comparators]
            named = [_name_var(x) for x in sides]
            hit = any(named) and any(v is None and not _constant(x) for x, v in zip(sides, named))
            hit = hit or sum(1 for v in named if v) == 2
        elif isinstance(n, ast.Subscript):
            hit = _name_var(n.slice) is not None
        elif isinstance(n, ast.Call):
            f = n.func
            hit = bool(n.args) and _name_var(n.args[0]) is not None and (
                (isinstance(f, ast.Attribute) and f.attr in KEY_CALLS) or (isinstance(f, ast.Name) and f.id == "quote") or (isinstance(f, ast.Attribute) and f.attr == "quote"))
        elif isinstance(n, ast.Dict):
            hit = any(k is not None and _name_var(k) is not None for k in n.keys)
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
            hit = _name_var(n.right) is not None
        elif isinstance(n, ast.JoinedStr):
            for before, part in zip(n.values, n.values[1:]):
                if (isinstance(part, ast.FormattedValue) and _name_var(part.value) is not None and isinstance(before, ast.Constant)
                        and str(before.value).rstrip().endswith((":", "/"))):
                    hit = True
        if hit:
            out.append((filename, fn, n.lineno, ast.unparse(n)[:100]))
    return out


# a "salaweb.<what>." storage key with the session's name appended (`"salaweb.draft." + name`, or in a template string)
JS_KEY = re.compile(r"""["'`]salaweb\.[\w.:-]*["'`]\s*\+\s*(?:\w+\.)?name\b|`salaweb\.[^`]*\$\{\s*(?:\w+\.)?name\s*\}""")
JS_FN = re.compile(r"(?:const|let|var|function)\s+(\w+)")


def scan_js(source: str, filename: str) -> list[tuple[str, str, int, str]]:
    out = []
    for i, line in enumerate(source.splitlines(), 1):
        if JS_KEY.search(line):
            m = JS_FN.search(line)
            out.append((filename, m.group(1) if m else "<top>", i, line.strip()[:100]))
    return out


def allowed() -> dict[str, str]:
    """{file:function: reason} of name_lookup_allow.txt."""
    got = {}
    for raw in ALLOW.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        file, fn, reason = line.split(":", 2)
        assert reason.strip(), f"{ALLOW.name}: `{line}` has no reason"
        assert f"{file}:{fn}" not in got, f"{ALLOW.name}: {file}:{fn} is listed twice"
        got[f"{file}:{fn}"] = reason.strip()
    return got


def all_hits() -> list[tuple[str, str, int, str]]:
    hits = []
    for f in sorted(SRC.glob("*.py")):
        hits += scan_source(f.read_text(encoding="utf-8"), f.name)
    for f in sorted((SRC / "static").glob("*.js")):
        hits += scan_js(f.read_text(encoding="utf-8"), f.name)
    return hits


def test_every_name_lookup_is_listed():
    allow = allowed()
    new = [h for h in all_hits() if f"{h[0]}:{h[1]}" not in allow]
    assert not new, "a session found by its name:\n" + "\n".join(f"  {f}:{ln} in {fn}: {src}" for f, fn, ln, src in new) + f"\n{HOW}"


def test_every_listed_lookup_still_exists():
    live = {f"{f}:{fn}" for f, fn, _, _ in all_hits()}
    stale = sorted(set(allowed()) - live)
    assert not stale, f"listed in {ALLOW.name} and no longer in the code (delete the line): {stale}"


def test_the_list_is_small_and_names_no_whole_file():
    allow = allowed()
    assert len(allow) <= 40, "the list grows only with the fixes pending: fix a site instead of listing another"
    assert all(not k.endswith(":") and not k.endswith(":*") and ":<module>" not in k for k in allow), "list a function, never a whole file"
    kinds = ("edge", "in-memory", "display", "id now, fix pending")
    assert all(r.startswith(kinds) for r in allow.values()), f"a reason starts with one of {kinds}"


def test_a_name_comparison_added_to_a_module_fails_the_check(tmp_path):
    mod = tmp_path / "newmod.py"
    mod.write_text("def find_chat(rows, name):\n    return next((x for x in rows if x.name == name), None)\n", encoding="utf-8")
    got = scan_source(mod.read_text(encoding="utf-8"), "newmod.py")
    assert [(f, fn, ln) for f, fn, ln, _ in got] == [("newmod.py", "find_chat", 2)]
    assert "newmod.py:find_chat" not in allowed()


def test_a_name_used_as_a_key_or_a_path_part_is_a_hit():
    src = (
        "def a(s, d, base):\n"
        "    d[s.name] = 1\n"
        "    d.get(s.name)\n"
        "    return base / s.name, {s.name: 1}, f'tag:{s.name}', quote(s.name)\n"
    )
    assert [ln for _, _, ln, _ in scan_source(src, "m.py")] == [2, 3, 4, 4, 4, 4]


def test_a_name_used_as_a_label_or_compared_with_a_constant_is_no_hit():
    src = (
        "def a(s, r, roles):\n"
        "    if s.name == 'worker-a' or r['name'] in ('x', 'y'):\n"
        "        return f'pane of session {s.name}', roles.get(s.session_id), s.agent_id == r['id']\n"
    )
    assert scan_source(src, "m.py") == []


def test_a_storage_key_built_with_a_name_in_a_script_is_a_hit():
    src = 'const draftKey = (name) => "salaweb.draft." + name;\nconst HELD_KEY = "salaweb.held";\nconst k = `salaweb.pin.${p.name}`;\n'
    assert [(fn, ln) for _, fn, ln, _ in scan_js(src, "x.js")] == [("draftKey", 1), ("k", 3)]
