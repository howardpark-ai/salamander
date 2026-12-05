"""The /v3 page's item sheet (static/v3-item.js, v3-item.css), the part that needs no browser (test_v3_item_ui.py holds the rest). Names are invented.

Held:
  - the script's pure parts, run under node from the marked block: a board text is split into text and `[text](url)` links (http and https only, nothing
    else is read as markup, a script address is no link), a link of this site's `/mockup/<n>` is told from another origin's, a board's time is read as
    seconds, ms or a date, and the parts of an item with words are told from the empty ones (a blank string is empty, a canvas needs an address or a number), and the mover line shows the chat session's display name for the chat session's own name (or no mover) and any other
    mover as the board's word;
  - the page at /v3 loads the script after the rail's and before app.js and the sheet after the rail's, the page at `/` loads neither, both files are served;
  - every rule of the sheet sits under html[data-ui="v3"], and the sheet sets no colour of its own (the page's variables, so both schemes and the menu's choice);
  - `node --check` passes; the script never writes HTML (no innerHTML, no insertAdjacentHTML), binds no hover listener, and every link it makes has `rel`;
  - app.js has exactly one `defineLayer("item", ...)` line, guarded by the script's object, and reads the page's v3 mark in no new place;
  - chatanswer.js offers the sheet a frame of its own and touches no frame of a row or a card;
  - every word the script names is in both tables, the Korean written as escapes.

What a wrong answer costs: a sheet that renders a board text as markup (a link to a script), a rule that leaks into the page the owner uses every day."""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from sala_web import app as A
from test_i18n import EN, KO
from helpers_v3_shell import NODE, app_client, needs_node, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

ITEM_JS = A.STATIC / "v3-item.js"
ITEM_CSS = A.STATIC / "v3-item.css"
APP_JS = A.STATIC / "app.js"
ANSWER_JS = A.STATIC / "chatanswer.js"


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def words(expr: str, arg=None):
    """`expr` evaluated in node after the script's marked block, with the JSON `arg` as `a`; its JSON answer."""
    m = re.search(r"// <item-words>[^\n]*\n([\s\S]*?)// </item-words>", ITEM_JS.read_text())
    assert m, "the marked block is gone"
    prog = f"{m.group(1)}\nconst a = {json.dumps(arg)};\nconsole.log(JSON.stringify({expr}));\n"
    return json.loads(subprocess.run([NODE, "-e", prog], check=True, capture_output=True, text=True).stdout)


@needs_node
def test_a_board_text_splits_into_text_and_links_and_only_http_links_count():
    text = "Pick one.\n- see [the supplier sheet](https://items.example.test/4390) now\n- [x](javascript:alert(1)) and [y](//evil.example/z)"
    got = words("textParts(a)", text)
    assert got[0] == {"text": "Pick one.\n- see "}
    assert got[1] == {"text": "the supplier sheet", "url": "https://items.example.test/4390"}
    assert [p for p in got if "url" in p] == [got[1]], "a script address or a bare // address is no link"
    assert "".join(p["text"] for p in got) == text.replace("[the supplier sheet](https://items.example.test/4390)", "the supplier sheet")
    assert words("textParts(a)", "") == [] and words("textParts(a)", None) == [] and words("textParts(a)", 7) == []
    assert words("textParts(a)", "plain") == [{"text": "plain"}]


@needs_node
@pytest.mark.parametrize("url,n", [("https://sala.test/mockup/12", 12), ("https://sala.test/mockup/12/", 12), ("https://sala.test/p/mockup/7", 7), ("/mockup/9", 9),
                                   ("https://other.test/mockup/12", 0), ("https://sala.test/mockup/0", 0), ("https://sala.test/mockup/x", 0), ("https://sala.test/item/12", 0), ("", 0)])
def test_a_link_to_a_canvas_page_of_this_site_is_told_from_any_other(url, n):
    assert words("mockupOf(a.url, 'https://sala.test')", {"url": url}) == n


@needs_node
@pytest.mark.parametrize("value,ms", [(1_700_000_000, 1_700_000_000_000), (1_700_000_000_000, 1_700_000_000_000), ("2026-11-27T09:30:00Z", 1_795_771_800_000),
                                      ("", 0), ("no date", 0), (None, 0), (0, 0), (-5, 0), (True, 0)])
def test_the_boards_time_is_read_as_seconds_ms_or_a_date(value, ms):
    assert words("updatedMs(a)", value) == ms


@needs_node
def test_the_parts_of_an_item_with_words_are_told_from_the_empty_ones():
    full = {"brief": "b", "description": "d", "ask": "a", "step": "s", "canvases": [{"number": 1, "title": "t", "url": ""}, {"url": "https://x.test/"}, {}, None, 3]}
    got = words("shape(a)", full)
    assert "brief" not in got, "the sheet no longer shapes a brief"
    assert (got["description"], got["ask"], got["step"]) == (True, True, True) and len(got["canvases"]) == 2
    empty = words("shape(a)", {"brief": "  \n", "description": "", "ask": None, "step": 5, "canvases": "x"})
    assert empty == {"description": False, "ask": False, "step": False, "canvases": []}
    assert words("shape(a)", None)["canvases"] == []


@needs_node
def test_the_mover_line_shows_the_chat_sessions_display_name_and_any_other_mover_as_the_board_words_it():
    args = lambda mover, session="chat-main", display="Maple": {"m": mover, "s": session, "d": display}  # noqa: E731
    word = lambda a: words("moverWord(a.m, a.s, a.d)", a)  # noqa: E731
    assert word(args("chat-main")) == "Maple", "the chat session's own name on the board shows its display name"
    assert word(args("  chat-main ")) == "Maple"
    assert word(args("")) == "Maple" and word(args(None)) == "Maple", "no mover at all shows the display name too"
    assert word(args("worker-two")) == "worker-two", "a mover with no known display name is the board's word as is"
    assert word(args(" worker-two ")) == "worker-two"
    assert word(args("chat-main", display="")) == "chat-main" and word(args("chat-main", session="")) == "chat-main", "no display name known"
    assert word(args("", display="")) == ""


def test_the_page_at_v3_loads_the_script_after_the_rails_and_before_app_js_and_the_old_page_loads_neither(client):
    page = client.get("/v3").text
    assert page.index("static/v3-rail.js") < page.index("static/v3-item.js") < page.index("static/app.js")
    assert page.index("static/v3-rail.css") < page.index("static/v3-item.css")
    for path in ("/old/", "/old/s/x", "/old/overview"):
        assert "v3-item" not in client.get(path).text, path
    for name in ("v3-item.js", "v3-item.css"):
        assert client.get("/static/" + name).status_code == 200, name


def test_the_sheets_markup_is_made_by_the_script_the_page_holds_none():
    assert 'id="v3-item"' not in (A.STATIC / "index.html").read_text()


def test_every_rule_of_the_sheet_sits_under_the_v3_attribute_the_media_query_s_too_and_it_sets_no_colour_of_its_own():
    css = re.sub(r"/\*.*?\*/", "", ITEM_CSS.read_text(), flags=re.S)
    flat = re.sub(r"@media[^{]*\{", "", css)
    flat = re.sub(r"@keyframes[^{]*\{", "", flat)
    flat = re.sub(r"\}\s*\}", "}", flat)
    rules = re.findall(r"([^{}]+)\{[^{}]*\}", flat)
    assert len(rules) > 20
    for head in rules:
        for s in head.split(","):
            s = s.strip()
            assert s.startswith('html[data-ui="v3"]') or s in ("from", "to"), s
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", css), "colours come from the page's variables"


@needs_node
def test_the_script_passes_node_check_writes_no_html_binds_no_hover_and_every_link_has_a_rel():
    subprocess.run([NODE, "--check", str(ITEM_JS)], check=True, capture_output=True)
    src = re.sub(r"/\*.*?\*/", "", ITEM_JS.read_text(), flags=re.S)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function", src)
    assert not re.search(r"mouseover|mouseenter|pointerenter|pointerover", src)
    assert src.count('target: "_blank"') == src.count('rel: "noopener noreferrer"') == 3, "the text link, a foreign canvas link and the board link"


def test_app_js_has_one_item_layer_guarded_by_the_scripts_object_and_reads_the_v3_mark_in_no_new_place():
    app = APP_JS.read_text()
    lines = [line for line in app.splitlines() if 'defineLayer("item"' in line]
    assert len(lines) == 1 and lines[0].startswith('if (window.SalaV3Item) defineLayer("item", SalaV3Item.layer(pushLayer, popLayer));'), lines
    assert app.index('defineLayer("drawer"') < app.index('defineLayer("item"')
    assert "dataset.ui" not in lines[0]


def test_chatanswer_offers_a_frame_of_its_own_and_moves_no_frame():
    src = ANSWER_JS.read_text()
    body = src[src.index("function attach("):]
    body = body[:body.index("\n  }\n")]
    assert "make(it)" in body and "slot.append(box.frame)" in body
    assert not re.search(r"insertBefore|\.replaceWith|\.after\(|\.before\(|row\.box|cards\.", body), "no frame of a row or card is touched"
    assert "drop(box)" in src[src.index("return { frame: box.frame"):][:120]
    assert "attach," in src[src.rindex("return { strip"):]


def test_the_inline_canvas_frame_is_sandboxed_without_same_origin_and_is_filled_by_srcdoc_never_by_markup():
    src = re.sub(r"/\*.*?\*/", "", ITEM_JS.read_text(), flags=re.S)
    assert 'sandbox: "allow-scripts"' in src and "allow-same-origin" not in src and "allow-top-navigation" not in src and "allow-popups" not in src
    assert "frame.srcdoc = d.html" in src and "api/v3/canvas/" in src


def test_every_word_the_script_names_is_in_both_tables_and_the_korean_is_escaped():
    keys = set(re.findall(r"""["'](v3\.item\.[A-Za-z0-9_.]*[A-Za-z0-9_])["']""", ITEM_JS.read_text()))
    assert not [k for k in EN.keys() | KO.keys() if "item.brief" in k], "the brief block's word is gone from both tables"
    assert keys == {"v3.item.back", "v3.item.description", "v3.item.canvas", "v3.item.ask", "v3.item.step", "v3.item.board",
                    "v3.item.loading", "v3.item.failed", "v3.item.missing", "v3.item.retry",
                    "v3.item.canvas.expand", "v3.item.canvas.collapse", "v3.item.canvas.none", "v3.item.canvas.frame"}, keys
    for k in keys:
        assert EN[k].strip() and KO[k].strip() and EN[k] != KO[k], k
    assert re.search(r"[^\x00-\x7f]", (A.STATIC / "i18n-ko.js").read_text()) is None
