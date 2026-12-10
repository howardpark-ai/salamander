"""The /v3 page's bar (the second stage of the second page): the markup and the files, none of it needing a browser (the browser's side, where the
buttons sit and what a reload keeps, is test_v3_bar_ui.py).

What is held:
  - the page at /v3 has Reload and the ⋯ button once each, with the ids the page at `/` gives them, and the bar they move into, once; the page at `/`
    has no bar, no bar script and no bar sheet (its bytes are held by test_v3_shell.py, which cuts the v3 blocks out of index.html: every piece of
    the bar in index.html is inside such a block);
  - the bar's script comes before app.js, its sheet after the page's own; both files are served;
  - static/v3-bar.js, run under node against a small stand-in for the page, moves the page's own elements (the very objects, never a copy, and with
    `append`) into the bar in the order Strip, Reload, ⋯ button, menu, and leaves a page that lacks one of them alone; a strip the page rebuilds
    leaves the buttons where they are; the strip is dropped from the bar where the chat pane has no box, and drawn again with it;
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
LIST_IDS = {"list-pane", "list-title", "list-show-all", "list-show-sleeping", "list-unread-only", "list-rows", "list-legend"}   # the Session list (v3 only, v3-list.js)
SHELL_ROW_IDS = {"v3-sec-shell", "v3-shell-row"}   # the Shell entry the menu holds on a phone (v3 only)


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def ids(page: str) -> list[str]:
    return re.findall(r'\bid="([^"]+)"', page)


# ── the markup ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", ["/", "/s/x", "/overview", "/new"])
def test_the_page_has_the_two_buttons_once_with_the_ids_the_markup_gives_them_and_the_bar_once(client, monkeypatch, path):
    monkeypatch.setenv("SALA_HELP_SESSION", "help-session")   # the help chip is in the page; no chat session, so no boot script and no home link
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    page = client.get(path).text
    for i in BUTTONS:
        assert ids(page).count(i) == 1, i
    assert ids(page).count("v3-bar") == 1 and ids(page).count("v3-bar-strip") == 1 and ids(page).count("v3-bar-end") == 1
    # the markup without its v3 blocks, and without the blocks the server drops when its setting is absent (chat boot script, home link)
    plain = re.sub(r"<!--(v3|chatboot|home)-->.*?<!--/\1-->\n?", "", INDEX.read_text(), flags=re.S)
    assert sorted(set(ids(page)) - {"v3-bar", "v3-bar-strip", "v3-bar-end"} - LIST_IDS - SHELL_ROW_IDS) == sorted(set(ids(plain))), "the bar adds three ids, the Session list its own and the menu its Shell entry, and nothing is taken away"
    assert len(ids(page)) == len(ids(plain)) + 3 + len(LIST_IDS) + len(SHELL_ROW_IDS)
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


def test_the_header_is_hidden_and_the_buttons_are_at_least_as_big_as_a_finger_needs_in_the_sheet():
    css = re.sub(r"/\*.*?\*/", "", BAR_CSS.read_text(), flags=re.S)
    assert re.search(r'html\[data-ui="v3"\] #top \{ display: none; \}', css)
    assert re.search(r"width: 36px;[^}]*height: 36px", css)


def test_the_shell_button_is_drawn_on_the_bar_as_an_icon_with_a_44_px_tap_area_and_is_not_hidden_with_the_header():
    css = re.sub(r"/\*.*?\*/", "", BAR_CSS.read_text(), flags=re.S)
    rules = {s.strip(): body for sels, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) for s in sels.split(",")}
    btn = rules['html[data-ui="v3"] #v3-bar #shell-btn']
    assert "width: 36px" in btn and "height: 36px" in btn and "order: 0" in btn
    assert "height: 44px" in rules['html[data-ui="v3"] #v3-bar #shell-btn::after'], "the tap area is 44 px high"
    assert "display: none" in rules['html[data-ui="v3"] #v3-bar #shell-btn .shell-label'], "an icon only: the word is the aria-label"
    assert "v3.bar.shell" in BAR_JS.read_text()


# ── the script ───────────────────────────────────────────────────────────────
@needs_node
def test_the_script_passes_node_check():
    r = subprocess.run([NODE, "--check", str(BAR_JS)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


HARNESS = r"""
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
class Node {
  constructor(id) { this.id = id; this.kids = []; this.parent = null; this.classes = new Set(); this.boxes = 1; }
  append(...nodes) { for (const n of nodes) { if (n.parent) n.parent.kids.splice(n.parent.kids.indexOf(n), 1); n.parent = this; this.kids.push(n); } }
  replaceChildren(...nodes) { for (const k of this.kids) k.parent = null; this.kids = []; this.append(...nodes); }
  cloneNode() { throw new Error("cloneNode"); }
  setAttribute(k, v) { (this.attrs = this.attrs || {})[k] = v; }
  removeAttribute(k) { if (this.attrs) delete this.attrs[k]; }
  getClientRects() { return { length: this.boxes }; }
  get classList() { const s = this.classes; return { toggle: (c, on) => { on ? s.add(c) : s.delete(c); return on; }, contains: (c) => s.has(c) }; }
}
const make = (...ids) => Object.fromEntries(ids.map((i) => [i, new Node(i)]));
let page = make("v3-bar", "v3-bar-strip", "v3-bar-end", "chat-strip-wait", "menu-reload", "top-menu-btn", "top-tools", "chat-pane", "shell-btn");
page["chat-strip-wait"].append(new Node("tabs"));
page["chat-pane"].append(page["chat-strip-wait"]);
page["shell-btn"].attrs = { title: "Shell (Ctrl+`)", "data-i18n-title": "x", "data-i18n-aria-label": "common.shell" };
const headerEnd = new Node("top-end"); headerEnd.append(page["menu-reload"], page["shell-btn"], page["top-menu-btn"]);
const observers = [], watched = [];
const body = new Node("body");
function run(omit) {
  const watcher = (kind) => class { constructor(f) { this.f = f; this.kind = kind; observers.push(this); } observe(n) { this.node = n.id; watched.push(kind + ":" + n.id); } };
  const ctx = { document: { body, querySelector: (s) => { const id = s.slice(1); return id === omit ? null : page[id] || null; } },
                window: { ResizeObserver: watcher("size"), MutationObserver: watcher("class") } };
  vm.runInNewContext(code, ctx);
}
const names = (n) => n.kids.map((k) => k.id);
"""


def run_node(body: str):
    r = subprocess.run([NODE, "-e", HARNESS % json.dumps(str(BAR_JS)) + body], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_the_script_moves_the_pages_own_elements_into_the_bar_in_order_and_copies_none():
    got = run_node("""
      run();
      console.log(JSON.stringify([names(page["v3-bar-strip"]), names(page["v3-bar-end"]), names(page["chat-pane"]), names(headerEnd),
        page["menu-reload"].parent === page["v3-bar-end"], page["top-menu-btn"].parent === page["v3-bar-end"], page["top-tools"].parent === page["v3-bar-end"],
        names(page["chat-strip-wait"])]));""")
    assert got == [["chat-strip-wait"], ["shell-btn", "menu-reload", "top-menu-btn", "top-tools"], [], [], True, True, True, ["tabs"]]


@needs_node
def test_the_shell_button_goes_first_in_the_bar_with_its_own_name_and_no_native_title():
    got = run_node("""
      run();
      const s = page["shell-btn"];
      console.log(JSON.stringify([s.parent === page["v3-bar-end"], names(page["v3-bar-end"])[0], s.attrs]));""")
    assert got == [True, "shell-btn", {"data-i18n-aria-label": "v3.bar.shell"}], got


@needs_node
def test_a_page_without_a_shell_button_still_gets_its_bar():
    got = run_node("""
      run("shell-btn");
      console.log(JSON.stringify([names(page["v3-bar-end"]), names(headerEnd)]));""")
    assert got == [["menu-reload", "top-menu-btn", "top-tools"], ["shell-btn"]], got


@needs_node
def test_a_strip_the_page_rebuilds_leaves_the_buttons_where_they_are():
    got = run_node("""
      run();
      const buttons = [page["menu-reload"], page["top-menu-btn"]];
      page["chat-strip-wait"].replaceChildren(new Node("bar"), new Node("wait"), new Node("onit"));   // buildChatStrip
      page["chat-strip-wait"].replaceChildren(new Node("again"));                                      // a repaint
      console.log(JSON.stringify([names(page["v3-bar-end"]), buttons[0] === page["menu-reload"] && buttons[0].parent === page["v3-bar-end"],
        buttons[1].parent === page["v3-bar-end"], names(page["chat-strip-wait"])]));""")
    assert got == [["shell-btn", "menu-reload", "top-menu-btn", "top-tools"], True, True, ["again"]]


@needs_node
@pytest.mark.parametrize("missing", ["v3-bar", "v3-bar-strip", "v3-bar-end", "chat-strip-wait", "menu-reload", "top-menu-btn", "top-tools"])
def test_a_page_that_lacks_one_of_the_elements_is_left_as_it_is(missing):
    got = run_node(f"""
      run({json.dumps(missing)});
      console.log(JSON.stringify([names(page["v3-bar-strip"]), names(page["v3-bar-end"]), names(page["chat-pane"]), names(headerEnd)]));""")
    assert got == [[], [], ["chat-strip-wait"], ["menu-reload", "shell-btn", "top-menu-btn"]]


@needs_node
def test_the_strip_is_left_out_of_the_bar_where_the_chat_pane_has_no_box_and_comes_back_with_it():
    got = run_node("""
      run();
      const bar = page["v3-bar"], mark = () => bar.classes.has("v3-nostrip");
      const out = [mark()];
      const paneObservers = observers.filter((o) => o.node !== "shell-btn");   // the Shell button's own (its title kept off) is not the pane's
      for (const o of paneObservers) {   // each of the two, alone: the overview makes the pane display: none, the next view brings it back
        page["chat-pane"].boxes = 0; o.f(); out.push(mark());
        page["chat-pane"].boxes = 1; o.f(); out.push(mark());
      }
      console.log(JSON.stringify([out, paneObservers.map((o) => o.kind), watched.filter((w) => w !== "class:shell-btn")]));""")
    assert got == [[False] + [True, False] * 2, ["class", "size"], ["class:body", "class:chat-pane", "size:chat-pane"]]
