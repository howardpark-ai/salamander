"""The /v3 page's floating controls (the markup and the files, none of it needing a browser; the browser's side, where the controls sit and what each
does, is test_v3_floating_top_ui.py).

What is held:
  - the page at /v3 has Reload and the ⋯ button once each, with the ids the page at `/` gives them, and the box they hang from, once; the page at `/`
    has no bar, no bar script and no bar sheet (its bytes are held by test_v3_shell.py, which cuts the v3 blocks out of index.html: every piece of
    the bar in index.html is inside such a block);
  - the bar's script comes before app.js, its sheet after the page's own; both files are served;
  - static/v3-bar.js, run under node against a small stand-in for the page, moves the page's own elements (the very objects, never a copy, and with
    `append`) into the controls: the lists' rows, Shell and Reload into the menu's first section, the ⋯ button and the menu into the top right; makes the call
    button only with the app's bridge; makes the pill and keeps its colour a function of the key alone; and leaves a page that lacks one of them alone;
  - app.js's `layoutHeader` returns first thing on /v3, so Shell and Reload do not fold into the menu a second time;
  - every rule in static/v3-bar.css sits under html[data-ui="v3"]; `node --check` passes over the script.

What a wrong answer costs: a button that no longer reloads or opens the menu (a copy has none of app.js's handlers), a bar that shows on the page the
owner uses every day, a header fold that undoes the move. All names are invented."""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from sala_web import app as A
from helpers_v3_shell import INDEX, NODE, app_client, needs_node, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

BAR_JS = A.STATIC / "v3-bar.js"
BAR_CSS = A.STATIC / "v3-bar.css"
BUTTONS = ("menu-reload", "top-menu-btn")


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def ids(page: str) -> list[str]:
    return re.findall(r'\bid="([^"]+)"', page)


# ── the markup ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", ["/", "/s/x", "/overview", "/new"])
def test_the_page_has_the_two_buttons_once_with_the_ids_the_markup_gives_them_and_the_bar_once(tmp_path, monkeypatch, path):
    monkeypatch.setenv("SALA_HELP_SESSION", "help-session")   # the help chip is in the page (the registry has a row for it); no chat session, so no boot script and no home link
    client = app_client(tmp_path, help_session="help-session")
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    page = client.get(path).text
    for i in BUTTONS:
        assert ids(page).count(i) == 1, i
    assert ids(page).count("v3-bar") == 1 and ids(page).count("v3-bar-strip") == 1 and ids(page).count("v3-bar-end") == 1
    # the markup without its v3 blocks, and without the blocks the server drops when its setting is absent (chat boot script, home link)
    plain = re.sub(r"<!--(v3|chatboot|home)-->.*?<!--/\1-->\n?", "", INDEX.read_text(), flags=re.S)
    assert sorted(set(ids(page)) - {"v3-bar", "v3-bar-strip", "v3-bar-end"}) == sorted(set(ids(plain))), "the bar adds three ids and nothing is taken away"
    assert len(ids(page)) == len(ids(plain)) + 3
    assert ids(page).index("top") < ids(page).index("v3-bar") < ids(page).index("chat-pane"), "the bar is the header's place, over the panes"


def test_every_piece_of_the_bar_in_index_html_is_inside_a_v3_block(client):
    text = INDEX.read_text()
    cut = re.sub(r"<!--v3-->.*?<!--/v3-->\n", "", text, flags=re.S)
    assert "v3-bar" not in cut and text.count("v3-bar") >= 4
    assert len(re.findall(r"<!--v3-->", text)) == len(re.findall(r"<!--/v3-->", text))


def test_the_bar_s_script_comes_before_app_js_and_its_sheet_after_the_pages_own_and_both_are_served(client):
    page = client.get("/v3").text
    assert re.findall(r'<script src="static/v3-bar\.js\?v=\w+"></script>', page) and re.findall(r'href="static/v3-bar\.css\?v=\w+"', page)
    assert page.index("static/style.css") < page.index("static/v3-bar.css")
    assert page.index("static/i18n.js") < page.index("static/v3-bar.js") < page.index("static/app.js")
    assert client.get("/static/v3-bar.js").status_code == 200 and client.get("/static/v3-bar.css").status_code == 200


def test_the_bar_needs_no_word_of_its_own(client):
    """The two buttons keep the labels the page gives them, so the bar adds no key to either table (test_i18n.py holds the tables)."""
    bar = re.search(r'<div id="v3-bar".*?</div></div>', client.get("/v3").text, re.S).group(0)
    assert re.sub(r"<[^>]+>", "", bar).strip() == "" and "data-i18n" not in bar


# ── the guard in app.js ──────────────────────────────────────────────────────
def test_layout_header_returns_first_thing_on_v3():
    js = (A.STATIC / "app.js").read_text()
    m = re.search(r"function layoutHeader\(\) \{\n(  .*)\n", js)
    assert m and m.group(1).startswith('  if (document.documentElement.dataset.ui === "v3") return;'), m and m.group(1)
    assert js.count("dataset.ui") == 1, "app.js knows about v3 in this one place"


# ── the sheet ────────────────────────────────────────────────────────────────
def test_every_rule_of_the_sheet_sits_under_the_v3_attribute():
    css = re.sub(r"/\*.*?\*/", "", BAR_CSS.read_text(), flags=re.S)
    assert "@" not in css, "no at-rule: a rule inside one would need the same check"
    rules = re.findall(r"([^{}]+)\{[^{}]*\}", css)
    assert rules
    for selectors in rules:
        for s in selectors.split(","):
            assert s.strip().startswith('html[data-ui="v3"]'), s.strip()


def test_the_header_is_hidden_and_the_controls_are_round_buttons_a_finger_can_hit_in_the_sheet():
    css = re.sub(r"/\*.*?\*/", "", BAR_CSS.read_text(), flags=re.S)
    assert re.search(r'html\[data-ui="v3"\] #top \{ display: none; \}', css)
    assert re.search(r"--v3-ctl: 36px", css) and re.search(r"--v3-float: 48px", css)
    assert re.search(r'#v3-bar \{[^}]*height: 0', css), "the bar takes no height: nothing is stacked above the thread"


def test_the_shell_row_and_the_reload_row_are_rows_of_the_menu_not_buttons_of_a_bar():
    css = re.sub(r"/\*.*?\*/", "", BAR_CSS.read_text(), flags=re.S)
    assert "#v3-bar #shell-btn" not in css and "#v3-bar-end #menu-reload" not in css, "no rule draws them as round buttons of the bar any more"
    assert "#menu-quick" in css and "#v3-bar-strip" in css
    assert "v3.bar.shell" not in BAR_JS.read_text(), "the row keeps the page's own label"


# ── the script ───────────────────────────────────────────────────────────────
@needs_node
def test_the_script_passes_node_check():
    r = subprocess.run([NODE, "--check", str(BAR_JS)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


HARNESS = r"""
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
class Node {
  constructor(id, tag) { this.id = id || ""; this.tag = tag || "div"; this.kids = []; this.parent = null; this.classes = new Set(); this.attrs = {}; this.hidden = false; this.handlers = {};
    this.style = { props: {}, setProperty(k, v) { this.props[k] = v; } }; this.text = ""; }
  detach(n) { if (n.parent) n.parent.kids.splice(n.parent.kids.indexOf(n), 1); n.parent = this; }
  append(...nodes) { for (const n of nodes) { this.detach(n); this.kids.push(n); } }
  prepend(...nodes) { for (const n of nodes.reverse()) { this.detach(n); this.kids.unshift(n); } }
  setAttribute(k, v) { this.attrs[k] = v; }
  removeAttribute(k) { delete this.attrs[k]; }
  toggleAttribute(k, on) { if (on) this.attrs[k] = ""; else delete this.attrs[k]; }
  addEventListener(t, f) { this.handlers[t] = f; }
  set className(v) { this.classes = new Set(String(v).split(" ").filter(Boolean)); }
  get className() { return [...this.classes].join(" "); }
  set textContent(v) { this.text = String(v); }
  get textContent() { return this.text; }
  set innerHTML(h) { this.kids = []; const mk = (cls) => { const k = new Node("", "span"); k.className = cls; k.parent = this; this.kids.push(k); }; if (/menu-list-name/.test(h)) { mk("menu-dot"); mk("menu-list-name"); mk("menu-list-count"); } }
  querySelector(sel) { const c = sel.slice(1); return this.kids.find((k) => k.classes.has(c)) || null; }
  get classList() { const s = this.classes; return { add: (c) => s.add(c), contains: (c) => s.has(c), toggle: (c, on) => { on ? s.add(c) : s.delete(c); return on; } }; }
}
const make = (...ids) => Object.fromEntries(ids.map((i) => [i, new Node(i)]));
let page = make("v3-bar", "v3-bar-strip", "v3-bar-end", "chat-strip-wait", "menu-reload", "top-menu-btn", "top-tools", "chat-pane", "shell-btn");
page["chat-strip-wait"].append(new Node("tabs"));
page["chat-pane"].append(page["chat-strip-wait"]);
page["shell-btn"].attrs = { title: "Shell (Ctrl+`)", "data-i18n-title": "x", "data-i18n-aria-label": "common.shell" };
const headerEnd = new Node("top-end"); headerEnd.append(page["menu-reload"], page["shell-btn"], page["top-menu-btn"]);
const observers = [], calls = [];
const timers = [];
function run(omit, bridge) {
  const watcher = class { constructor(f) { this.f = f; observers.push(this); } observe(n) { this.node = n.id; } };
  const win = { MutationObserver: watcher };
  if (bridge) win.salaApp = { postMessage: (m) => calls.push(["post", m]) };
  const ctx = { document: { createElement: (t) => new Node("", t), querySelector: (s) => { const id = s.slice(1); return id === omit ? null : page[id] || null; } },
                window: win, setTimeout: (f) => timers.push(f), setTopMenu: (v) => calls.push(["menu", v]), chatOpenList: (l) => calls.push(["list", l]) };
  win.window = win;
  vm.runInNewContext(code, Object.assign(ctx, { window: win }));
  return win;
}
const names = (n) => n.kids.map((k) => k.id);
"""


def run_node(body: str):
    r = subprocess.run([NODE, "-e", HARNESS % json.dumps(str(BAR_JS)) + body], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_the_script_moves_the_pages_own_elements_into_the_floating_controls_and_copies_none():
    got = run_node("""
      run();
      const quick = page["top-tools"].kids[0];
      console.log(JSON.stringify([names(page["v3-bar-strip"]), names(page["v3-bar-end"]), names(page["chat-pane"]), names(headerEnd),
        quick.id, quick.kids.map((k) => k.id), page["shell-btn"].parent === quick, page["menu-reload"].parent === quick, page["top-menu-btn"].parent === page["v3-bar-end"],
        names(page["chat-strip-wait"]), names(page["v3-bar"])]));""")
    assert got == [["chat-strip-wait"], ["top-menu-btn", "top-tools"], [], [], "menu-quick", ["menu-move", "menu-onit", "shell-btn", "menu-reload"], True, True, True, ["tabs"], ["v3-who"]], got


@needs_node
def test_the_shell_row_keeps_its_own_name_and_loses_the_native_title():
    got = run_node("""
      run();
      console.log(JSON.stringify(page["shell-btn"].attrs));""")
    assert got == {"data-i18n-aria-label": "common.shell", "data-i18n-title": "x"}, got


@needs_node
def test_a_page_without_a_shell_button_still_gets_its_menu_section():
    got = run_node("""
      run("shell-btn");
      console.log(JSON.stringify([names(page["top-tools"].kids[0]), names(headerEnd)]));""")
    assert got == [["menu-move", "menu-onit", "menu-reload"], ["shell-btn"]], got


@needs_node
def test_the_call_button_is_made_only_with_the_apps_bridge_and_posts_the_one_message():
    got = run_node("""
      run();
      const without = names(page["v3-bar-end"]);
      page = make("v3-bar", "v3-bar-strip", "v3-bar-end", "chat-strip-wait", "menu-reload", "top-menu-btn", "top-tools");
      run(null, true);
      const call = page["v3-bar-end"].kids[0];
      call.handlers.click();
      console.log(JSON.stringify([without, names(page["v3-bar-end"]), call.attrs["data-i18n-aria-label"], page["v3-bar"].classes.has("v3-has-call"), calls.filter((c) => c[0] === "post")]));""")
    assert got == [["top-menu-btn", "top-tools"], ["call-btn", "top-menu-btn", "top-tools"], "v3.bar.call", True, [["post", '{"type":"call"}']]], got


@needs_node
def test_the_lists_rows_show_the_counts_a_dot_on_the_button_and_open_their_list():
    got = run_node("""
      const win = run();
      const q = page["top-tools"].kids[0], move = q.kids[0], onit = q.kids[1];
      const before = [move.hidden, onit.hidden];
      win.SalaV3Bar.waits({ on: true, n: 2, onit: 1, group: "Mine" });
      const shown = [move.hidden, onit.hidden];
      const txt = [move.kids[2].text, onit.kids[2].text, move.kids[1].text, "data-dot" in page["top-menu-btn"].attrs, move.classes.has("has-move")];
      win.SalaV3Bar.waits({ on: true, n: 0, onit: 1, group: "Mine" });
      const none = ["data-dot" in page["top-menu-btn"].attrs];
      win.SalaV3Bar.waits({ on: false, n: 0, onit: 0, group: "" });
      move.handlers.click(); onit.handlers.click(); for (const f of timers) f();
      console.log(JSON.stringify([before, shown, txt, none, move.hidden, calls]));""")
    assert got == [[True, True], [False, False], ["2", "1", "Mine", True, True], [False], True, [["menu", False], ["menu", False], ["list", "move"], ["list", "onit"]]], got


@needs_node
def test_the_pill_takes_its_letter_from_the_name_and_its_colour_from_the_key_alone():
    got = run_node("""
      const win = run();
      const who = page["v3-bar"].kids[0], face = who.kids[0], word = who.kids[1];
      const start = who.hidden;
      win.SalaV3Bar.who("id-one", "alpha");
      const a = [who.hidden, face.text, word.text, face.style.props["--v3-hue"]];
      win.SalaV3Bar.who("id-one", "Zed");
      const b = [face.text, word.text, face.style.props["--v3-hue"]];
      win.SalaV3Bar.who("id-two", "Zed");
      const c = face.style.props["--v3-hue"];
      win.SalaV3Bar.who("id-two", "");
      console.log(JSON.stringify([start, a, b, c, who.hidden, win.SalaV3Bar.hueOf("id-one"), win.SalaV3Bar.hueOf("id-one")]));""")
    start, a, b, c, hidden_after, h1, h2 = got
    assert start is True and a[:3] == [False, "A", "alpha"] and b[:2] == ["Z", "Zed"], got
    assert a[3] == b[2] == str(h1) and h1 == h2 and c != a[3] and hidden_after is True, "the colour follows the key, not the name"


@needs_node
@pytest.mark.parametrize("missing", ["v3-bar", "v3-bar-strip", "v3-bar-end", "chat-strip-wait", "menu-reload", "top-menu-btn", "top-tools"])
def test_a_page_that_lacks_one_of_the_elements_is_left_as_it_is(missing):
    got = run_node(f"""
      run({json.dumps(missing)});
      console.log(JSON.stringify([names(page["v3-bar-strip"]), names(page["v3-bar-end"]), names(page["chat-pane"]), names(headerEnd)]));""")
    assert got == [[], [], ["chat-strip-wait"], ["menu-reload", "shell-btn", "top-menu-btn"]]
