"""No new place finds a session by its name.

A session's name changes (`sala rename`) and a name can be held by two sessions over time; its registry id does not change. Code that matches `row.name == typed`
or keys a dict, a path or a stored key on `row.name` loses the session at the next rename. The ones that were left are listed in name_lookup_allow.txt, one line
each (`file:function:reason`); this test fails on a lookup that is not listed, and on a listed line that no longer matches anything.

What counts as a lookup (every web/src/sala_web/*.py is parsed with `ast`; a "session variable" is `s`, `x`, `sess`, `session`, `row`, `r`, `found` or `self`):
  - a comparison (==, !=, in, not in) of a session's name (`v.name`, `v["name"]`, `v.get("name")`) with anything but a string constant;
  - a session's name used as a dict key (`d[v.name]`, `d.get(v.name)`, `d.pop(...)`, `d.setdefault(...)`, `{v.name: ...}`), as a path part (`dir / v.name`),
    inside `quote(...)`, or after a `:` or `/` in an f-string (`f"tag:{v.name}"`, an address or a key);
  - the same three uses (comparison with a non-constant, dict key, path part) of a plain variable `name` or `session`, in a function that handles sessions
    (an identifier in it says session or role, or its own name says agent): `roles.get(name)`, `out[name] = ...`. A plain `name` elsewhere (an env var, a header) is no hit.
In static/*.js: a `"salaweb.` storage key built with `+ name`; the page's map of sessions by name (`state.byName`, `byName.get(` / `.set(`); a record filled under
a name (`out[p.session] = ...`) in a function that writes browser storage.
The fix for a hit is to key on the session id, or to resolve a typed name to the id at the edge (sessionref.find / pick / is_ref) and list that one function."""

from __future__ import annotations

import ast
import functools
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src" / "sala_web"
ALLOW = HERE / "name_lookup_allow.txt"
SESSION_VARS = {"s", "x", "sess", "session", "row", "r", "found", "self"}
HOW = "key on the session id or resolve a typed name at the edge (sessionref.find / pick / is_ref), then list that function in web/tests/name_lookup_allow.txt"
KEY_CALLS = {"get", "pop", "setdefault"}
CAP = 77   # the most lines name_lookup_allow.txt holds; it falls as the pending sites are fixed, and is never raised for a new site
BARE_CONTEXT = ("session", "role")
BARE_NAMES = {"name", "session"}   # a plain variable that holds a session's name: a hit as a key, a path part or in a comparison, not in a label


@functools.lru_cache(maxsize=None)
def _about_sessions(fn_node: ast.AST | None) -> bool:
    """A plain `name` or `session` variable is a session's name only in a function that handles sessions (an identifier in it says session or role, or its own name says agent); elsewhere it is an env var, a header, a file."""
    if fn_node is None:
        return False
    if "agent" in fn_node.name.lower():
        return True
    words = [fn_node.name] + [n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else n.arg
                              for n in ast.walk(fn_node) if isinstance(n, (ast.Name, ast.Attribute, ast.arg))]
    return any(c in w.lower() for w in words for c in BARE_CONTEXT)


def _name_var(n: ast.AST, bare: bool = False) -> str | None:
    """The session variable whose name `n` reads (`v.name`, `v["name"]`, `v.get("name")`), else None. With `bare`, a plain variable `name` or `session` is a name too."""
    if bare and isinstance(n, ast.Name) and n.id in BARE_NAMES:
        return n.id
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


def _root(n: ast.AST) -> str | None:
    """The plain variable a chain of attributes, calls and subscripts starts from."""
    while isinstance(n, (ast.Attribute, ast.Call, ast.Subscript)):
        n = n.func if isinstance(n, ast.Call) else n.value
    return n.id if isinstance(n, ast.Name) else None


def _constant(n: ast.AST) -> bool:
    """A literal: a string or number, or a tuple, list or set of them."""
    return isinstance(n, ast.Constant) or (isinstance(n, (ast.Tuple, ast.List, ast.Set)) and all(_constant(e) for e in n.elts))


def _walk(node: ast.AST, fn: str, owner: ast.AST | None = None):
    """(node, name of its function, that function's node) for every node under `node`."""
    for c in ast.iter_child_nodes(node):
        is_fn = isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))
        inner, inner_node = (c.name, c) if is_fn else (fn, owner)
        yield c, inner, inner_node
        yield from _walk(c, inner, inner_node)


def scan_source(source: str, filename: str) -> list[tuple[str, str, int, str]]:
    """The name lookups of one module: (file, function, line, source text)."""
    out = []
    for n, fn, fn_node in _walk(ast.parse(source), "<module>"):
        hit = False
        bare = _about_sessions(fn_node)
        if isinstance(n, ast.Compare) and all(isinstance(o, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)) for o in n.ops):
            sides = [n.left, *n.comparators]
            named = [_name_var(x, bare) for x in sides]
            hit = any(named) and any(v is None and not _constant(x) for x, v in zip(sides, named))
            roots = [_root(x) for x in sides if not _constant(x)]
            hit = hit and not (bare and len(roots) >= 2 and len(set(roots)) == 1 and roots[0] in BARE_NAMES)   # `session.strip() != session` checks one variable against itself
            hit = hit or sum(1 for v in named if v) == 2
        elif isinstance(n, ast.Subscript):
            hit = _name_var(n.slice, bare) is not None
        elif isinstance(n, ast.Call):
            f = n.func
            is_key = isinstance(f, ast.Attribute) and f.attr in KEY_CALLS
            is_quote = (isinstance(f, ast.Name) and f.id == "quote") or (isinstance(f, ast.Attribute) and f.attr == "quote")
            hit = bool(n.args) and ((is_key and _name_var(n.args[0], bare) is not None) or (is_quote and _name_var(n.args[0]) is not None))
        elif isinstance(n, ast.Dict):
            hit = any(k is not None and _name_var(k, bare) is not None for k in n.keys)
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
            hit = _name_var(n.right, bare) is not None and not (bare and isinstance(n.left, ast.Name) and n.left.id.isupper() and _name_var(n.right) is None)   # `STATIC / name` is a file under a fixed folder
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
# the page's map of sessions by name: read, written or rebuilt (`state.byName.get(`, `state.byName = `, or a local `byName.set(`)
JS_BYNAME = re.compile(r"\bbyName\.(?:get|set|has|keys|delete)\(|\bstate\.byName\s*=(?!=)")
# a record filled under a session's name (`out[p.session] = ...`, `rec[name] ||= ...`), which counts where the same function writes browser storage
JS_RECORD = re.compile(r"\b\w+\[(?:\w+\.)?(?:name|session)\]\s*(?:=(?!=)|\|\|)")
JS_STORE = re.compile(r"\b(?:local|session)Storage\.setItem\(")
JS_DECL = re.compile(r"^(?:export\s+)?(?:async\s+)?(?:function\*?\s+|(?:const|let|var)\s+)(\w+)")
JS_INNER_FN = re.compile(r"^ {2}(?:async\s+)?function\*?\s+(\w+)")          # a function declared two spaces in
JS_INNER_CONST = re.compile(r"^ {2}const\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>")   # an arrow function two spaces in: a function only inside a wrapped script


def scan_js(source: str, filename: str) -> list[tuple[str, str, int, str]]:
    """The name lookups of one script: (file, function, line, source text). A function is the nearest declaration at the start of a line before the hit."""
    owner, lines, wrapped = "<top>", [], False
    for line in source.splitlines():
        if line.startswith("("):
            wrapped = True
        elif line.startswith("})"):
            wrapped = False
        m = JS_DECL.match(line) or JS_INNER_FN.match(line) or (JS_INNER_CONST.match(line) if wrapped else None)
        owner = m.group(1) if m else owner
        lines.append((owner, line))
    stores: dict[str, bool] = {}
    for fn, line in lines:
        stores[fn] = stores.get(fn, False) or bool(JS_STORE.search(line))
    out = []
    for i, (fn, line) in enumerate(lines, 1):
        if line.lstrip().startswith(("//", "/*", "*")):
            continue
        if JS_KEY.search(line) or JS_BYNAME.search(line) or (JS_RECORD.search(line) and stores[fn]):
            out.append((filename, fn, i, line.strip()[:100]))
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
    assert len(allow) <= CAP, "the list grows only with the fixes pending: fix a site instead of listing another"
    assert all(not k.endswith(":") and not k.endswith(":*") and ":<module>" not in k and ":<top>" not in k for k in allow), "list a function, never a whole file"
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


def test_a_plain_name_variable_used_as_a_key_is_a_hit():
    src = (
        "def a(name, roles, base, d):\n"
        "    roles.get(name)\n"
        "    d[name] = 1\n"
        "    return base / name, {name: 1}\n"
    )
    assert [ln for _, _, ln, _ in scan_source(src, "m.py")] == [2, 3, 4, 4]


def test_a_plain_session_variable_compared_with_a_variable_is_a_hit():
    src = "def a(session, other):\n    return session == other\n"
    assert [(fn, ln) for _, fn, ln, _ in scan_source(src, "m.py")] == [("a", 2)]


def test_a_plain_name_variable_used_as_a_label_or_compared_with_a_constant_is_no_hit():
    src = (
        "def a(name, session, log):\n"
        "    log(f'tag:{name}', quote(name))\n"
        "    return name == 'alpha' or session in ('a', 'b'), name.strip(), len(name)\n"
    )
    assert scan_source(src, "m.py") == []


def test_the_page_map_of_sessions_by_name_is_a_hit():
    src = "function paint(s) {\n  state.byName = new Map();\n  const m = new Map(); byName.set(s.id, s);\n  return state.byName.has(k) || byName.get(k);\n}\n"
    assert [(fn, ln) for _, fn, ln, _ in scan_js(src, "x.js")] == [("paint", 2), ("paint", 3), ("paint", 4)]


def test_a_script_without_the_page_map_is_no_hit():
    src = (
        "const state = { byName: new Map(), byId: new Map() };\n"
        "function f(id) { return state.byId.get(id) || nobyName.get(id) || [...state.byName.values()].length; }\n"
        "// state.byName.get(x) in a comment\n"
    )
    assert scan_js(src, "x.js") == []


def test_a_stored_record_filled_under_a_name_is_a_hit():
    src = (
        "function persist(p) {\n"
        "  const e = out[p.session] || (out[p.session] = { msgs: [] });\n"
        "  localStorage.setItem(KEY, JSON.stringify(out));\n"
        "}\n"
    )
    assert [(fn, ln) for _, fn, ln, _ in scan_js(src, "x.js")] == [("persist", 2)]


def test_a_record_filled_under_a_name_that_is_never_stored_is_no_hit():
    src = "function tally(p) {\n  out[p.session] = 1;\n  seen[name] = true;\n}\nfunction save(v) { localStorage.setItem(KEY, v); }\n"
    assert scan_js(src, "x.js") == []


def test_a_plain_name_variable_in_a_function_that_handles_no_session_is_no_hit():
    src = "def setting(name, env):\n    return env.get(name) or env[name]\n"
    assert scan_source(src, "m.py") == []


def test_a_plain_name_under_a_fixed_folder_is_no_hit():
    src = "def page(name, session_id, STATIC):\n    return STATIC / name\n"
    assert scan_source(src, "m.py") == []


def test_a_plain_name_checked_against_itself_is_no_hit():
    src = "def check(session):\n    return session.strip() != session\n"
    assert scan_source(src, "m.py") == []
