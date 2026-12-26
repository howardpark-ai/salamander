"""The chat session's own layer (static/chatlayer.js), without a browser; test_chat_layer_ui.py holds the page.

What is held:
  - the served page always holds the layer's two files (the sheet after the other sheets, the script before app.js, each with its version), and a
    leftover SALA_CHAT_LAYER (the retired switch) in the environment or sala's config file changes nothing;
  - app.js hands over in the places web/docs/spec/chat-session.md names and nowhere else;
  - a running "!" command's live block is the session view's own: the event reaches it, and the layer holds no copy of it;
  - the layer's pure functions, run in node: how a newer read joins what is held, and whether
    the card read from a pane carries a question of the transcript (what the layer then draws no second time);
  - why the layer reads the newest page and not `after`: `after` leaves out the later reply of a turn that was open at that cursor.

What a wrong answer costs: a layer missing from the page, another session's page or answers changing, messages lost or doubled as the thread grows, a reply that never arrives. Names and texts are invented; every temporary folder is
removed as the test ends."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.request

import pytest

from conftest import NAME, register_session, transcript_file
from sala_web import config as C
from sala_web import sessions as S
from sala_web import tmuxio as T
from sala_web import transcript as TR
from sala_web.app import STATIC
from test_chat_thread import get, said, write
from test_chatturns import assistant, human, peer, tool_result
from test_question_card import FIX, RULE, multi_screen

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
LAYER_JS = STATIC / "chatlayer.js"
OTHER, OTHER_SID, OTHER_CWD = "demo-other", "22222222-3333-4444-5555-666666666666", "/srv/demo/work"


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    """No setting of the machine's own: the config file is one of this test's, absent until a test writes it."""
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.delenv("SALA_CHAT_LAYER", raising=False)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def text(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode("utf-8")


# ── the page ─────────────────────────────────────────────────────────────────
def test_the_page_always_holds_the_layers_two_files_and_a_leftover_retired_setting_changes_nothing(served, monkeypatch, tmp_path):
    base = served["url"] + "/"
    page = text(base)
    lines = page.splitlines(True)
    assert len([line for line in lines if "static/chatlayer." in line]) == 2
    assert "<!--chat-layer-->" not in page and "<!--/chat-layer-->" not in page
    sheet = re.search(r'<link rel="stylesheet" href="static/chatlayer\.css\?v=[^"{}]+">', page)
    script = re.search(r'<script src="static/chatlayer\.js\?v=[^"{}]+"></script>', page)
    assert sheet and script
    assert sheet.start() > page.index('href="static/termclip.css')
    assert script.start() < page.index('<script src="static/app.js')
    # SALA_CHAT_LAYER is retired: whatever a leftover line or variable says, the page is the same and nothing fails
    (tmp_path / "sala-config").write_text("SALA_CHAT_LAYER=off   # the retired switch\n", encoding="utf-8")
    for value in ("off", "0", "maybe", "on"):
        monkeypatch.setenv("SALA_CHAT_LAYER", value)
        assert text(base) == page, value
    assert not hasattr(C, "chat_layer")


def test_the_re_ask_for_a_reply_that_waits_for_its_hooks_pauses_while_the_page_is_hidden():
    """The timer is set only on a visible page, cleared when the page hides, and set again by the read every show makes."""
    js = LAYER_JS.read_text(encoding="utf-8")
    assert "!document.hidden) mine.later = setTimeout(" in js
    assert 'document.addEventListener("visibilitychange"' in js
    assert "if (document.hidden) { clearTimeout(st.later); st.later = 0; }\n      else soon();" in js


def test_both_files_are_served(served):
    assert "window.SalaThreadLayer" in text(served["url"] + "/static/chatlayer.js")
    assert "body.chat-layer" in text(served["url"] + "/static/chatlayer.css")


def test_every_rule_of_the_layers_sheet_is_under_its_own_body_class():
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "chatlayer.css").read_text(encoding="utf-8"), flags=re.S)
    rules = [block.rsplit("{", 1)[0].strip() for block in css.split("}") if "{" in block]
    assert rules
    for selectors in rules:
        parts, depth, part = [], 0, ""
        for ch in selectors:
            depth += (ch == "(") - (ch == ")")
            if ch == "," and not depth:
                parts.append(part)
                part = ""
            else:
                part += ch
        for p in parts + [part]:
            assert p.strip().startswith("body.chat-layer "), selectors


def add_session(served, name: str, sid: str, lines: list[dict]) -> int:
    """A second live session beside the fixture's: the test runner's parent process stands for its claude."""
    claude, pid = served["settings"].claude_dir, os.getppid()
    (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": sid, "name": name, "cwd": OTHER_CWD, "status": "idle", "tmux": "y:@0.%1", "procStart": S.proc_start(pid)}))
    project = claude / "projects" / TR.project_slug(OTHER_CWD)
    project.mkdir(parents=True, exist_ok=True)
    write(project / f"{sid}.jsonl", lines)
    register_session(served, name, sid)   # outside Advanced the page opens it by its id
    return pid


# ── the shared script's handover ─────────────────────────────────────────────
def test_app_js_hands_over_in_the_named_places_and_nowhere_else():
    code = [line.split("//")[0].strip() for line in APP_JS.splitlines()]
    uses = [line for line in code if re.search(r"SalaThreadLayer|\blayer\.(takes|reset|append|status)\(|\|\| layer\)|if \(layer\b", line)]
    assert uses == [
        "SalaI18n.setLang(state.prefs.lang, () => window.SalaThreadLayer && SalaThreadLayer.reword());",   # loadPrefs: the saved language after the thread was drawn
        "if (window.SalaThreadLayer) SalaThreadLayer.sync();",
        "if (window.SalaThreadLayer) SalaThreadLayer.refresh();",      # a press of a held reply reads the thread again (pressHeld)
        "if (window.SalaThreadLayer) SalaThreadLayer.drop();",          # leaveSession: the thread drawn ahead of any selection is given up
        "const early = !!window.SalaThreadLayer && SalaThreadLayer.holds(name);",
        "thread: (doc) => window.SalaThreadLayer?.take(doc),",           # the thread's answer the page's stream brought
        "const layer = window.SalaThreadLayer && SalaThreadLayer.takes(s) ? SalaThreadLayer : null;",
        "if (layer) { layer.reset(s, d, resumed); chatStripSoon(); return; }",
        "if (layer) { layer.append(s, d); chatStripSoon(); return; }",
        "if (layer) layer.status(s);",
        "if (!window.SalaThreadLayer || !SalaThreadLayer.takes(state.byName.get(name))) selectSession(name, { force: true });",   # openAt: an entry not drawn here
        "else if (state.es === es) SalaThreadLayer.seek();",             # openAt: the layer reads the thread afresh itself, the stream stays
        "if (window.SalaThreadLayer) SalaThreadLayer.early(window.SalaFirstRead);",   # init
    ]
    for f in sorted(STATIC.glob("*.js")):
        if f.name not in ("app.js", "chatlayer.js"):
            assert "SalaThreadLayer" not in f.read_text(encoding="utf-8"), f.name


def test_a_running_commands_live_block_is_the_session_views_own():
    """The stream's `live` event reaches applyLive whether or not the layer draws the thread, and the layer holds no part of the block or of its Stop."""
    listener = APP_JS[APP_JS.index('es.addEventListener("live"'):APP_JS.index('es.addEventListener("status"')]
    assert "if (state.es !== es) return;" in listener and "applyLive(d);" in listener and "layer" not in listener, listener
    layer = LAYER_JS.read_text(encoding="utf-8") + (STATIC / "chatlayer.css").read_text(encoding="utf-8")
    assert not re.findall(r"live-(?:head|label|stop|out)\b|stopLive|app\.live\.|api/s/", layer)


# ── the pure functions, in node ──────────────────────────────────────────────
PROGRAM = r"""
const fs = require('fs');
globalThis.window = {};
eval(fs.readFileSync(process.argv[1], 'utf8'));
const { mergePage, withHit } = window.SalaThreadLayer;
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify({ merge: cases.merge.map(([h, p]) => mergePage(h, p)), hit: (cases.hit || []).map(([items, hit]) => withHit(items, hit)) }));
"""


def run(merge=(), hit=()) -> dict:
    out = subprocess.run([NODE, "-e", PROGRAM, str(LAYER_JS)], input=json.dumps({"merge": list(merge), "hit": list(hit)}),
                         capture_output=True, text=True, check=True, timeout=60).stdout
    return json.loads(out)


def held(ids: str, before: int | None, start: bool = False) -> dict:
    return {"items": [{"uuid": i, "v": "held"} for i in ids], "before": before, "start": start}


def page(ids: str, before: int, start: bool = False) -> dict:
    return {"messages": [{"uuid": i, "v": "page"} for i in ids], "before": before, "start": start}


@needs_node
def test_a_newer_read_joins_what_is_held_by_uuid():
    cases = [
        (held("", None), page("ab", 0, True)),          # the first read
        (held("abc", 10), page("bcd", 20)),             # the end moved on: what is older stays, with its cursor
        (held("cd", 30), page("bcd", 20)),              # the read reaches further back
        (held("bc", 10), page("bcd", 20)),              # from the same message on
        (held("bc", 10), page("bcd", 0, True)),         # the same, and the file's start
        (held("ab", 10), page("xy", 90)),               # nothing in common: what was read stands
        (held("abc", 10), page("cd", 40)),
        (held("ab", 10), page("", 99)),                 # an empty page with more before it says nothing
        (held("ab", 10), page("", 0, True)),            # an empty thread
    ]
    got = run(merge=cases)["merge"]
    flat = [("".join(m["uuid"] for m in g["items"]), g["before"], g["start"]) for g in got]
    assert flat == [("ab", 0, True), ("abcd", 10, False), ("bcd", 20, False), ("bcd", 10, False), ("bcd", 0, True), ("xy", 90, False),
                    ("abcd", 10, False), ("ab", 10, False), ("", 0, True)]
    assert [m["v"] for m in got[1]["items"]] == ["held", "page", "page", "page"]     # the newer copy of a message wins


@needs_node
def test_a_pinned_reply_stays_where_it_was_drawn_when_the_thread_stops_sending_it():
    """chatthread.py pins a reply the page has not drawn at the bottom of the newest page; once the page has reported it the server stops sending it, and the
    screen must keep it (after the message that stood before it)."""
    def pin(held_page):
        return {**held_page, "items": [({**m, "pinned": True} if m["uuid"] == "p" else m) for m in held_page["items"]]}
    cases = [
        (pin(held("abp", 10)), page("bc", 20)),         # the next read has no pin: it stays after b, before the new c
        (pin(held("abp", 10)), page("abp", 20)),        # the next read still has it: the server's copy
        (pin(held("p", 10)), page("xy", 90)),           # nothing in common: what was read stands, the pin with it
        (held("abp", 10), page("bc", 20)),              # a message that was never pinned is let go as before
    ]
    got = run(merge=cases)["merge"]
    assert ["".join(m["uuid"] for m in g["items"]) for g in got] == ["abpc", "abp", "xyp", "abc"]
    assert [m["v"] for m in got[0]["items"]] == ["held", "page", "held", "page"]


# ── a question and the card read from the pane ───────────────────────────────
CARRIES = r"""
const fs = require('fs');
globalThis.window = {};
eval(fs.readFileSync(process.argv[1], 'utf8'));
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const layer = window.SalaThreadLayer;
console.log(JSON.stringify(cases.map(([q, card]) => [layer.onCard(q, card), layer.cardAnswers(q, card)])));
"""
FOOT = "Enter to select · ↑/↓ to navigate · Esc to cancel"


def question(asked: str, *options: tuple, multi: bool = False, preview: str = "") -> dict:
    """A question block of the thread, as chatthread._questions makes it."""
    q = {"kind": "question", "header": "Pick", "question": asked,
         "options": [{"label": label, "description": desc, "preview": preview} for label, desc in options]}
    return q | {"multiSelect": True} if multi else q


def pane(*lines: str) -> str:
    return "\n".join(["● Asking.", "", RULE, *lines])


@needs_node
def test_the_card_carries_a_question_it_shows_whole_and_answers_one_only_where_its_buttons_can():
    letters = (("Alpha", "The first letter option"), ("Beta", "The second letter option"), ("Gamma", "The third letter option"))
    many = question("Which letters?", *letters, multi=True)
    colours = (("Red", "warm, and it is described at length so that the pane wraps it"), ("Blue", "cool"))
    one = question("Which `colour` should the **long** demo box have?", *colours)
    captured = T.card((FIX / "capture-ask-multi.txt").read_text(encoding="utf-8"))
    choice = T.card(pane(" ☐ Pick", "", "Which colour should the long", "demo box have?", "", "❯ 1. Red", "     warm, and it is described at",
                         "     length so that the pane wraps it", "  2. Blue", "     cool", "  3. Type something.", RULE, "  4. Chat about this", "", FOOT))
    review = T.card(pane("←  ☒ Pick  ☒ Colour  ✔ Submit  →", "", "Review your answers", "", " ● Which letters?", "   → Alpha, Gamma", "",
                         "Ready to submit your answers?", "", "❯ 1. Submit answers", "  2. Cancel", "", FOOT))
    # a question of several answers that is not the call's last has "Next" where the last one has "Submit": the card's `button` says which
    not_last = T.card((FIX / "synthetic-ask-multi-next.txt").read_text(encoding="utf-8"))
    preview = T.card(pane(" ☐ Pick", "", "Which colour should the long demo box have?", "", "❯ 1. Red                ┌────────┐",
                          "  2. Blue               │ swatch │", "                        └────────┘", "", RULE, "  Chat about this", "",
                          FOOT.replace("Esc", "n to add notes · Esc")))
    permission = T.card((FIX / "capture-dialog.txt").read_text(encoding="utf-8"))
    assert [c["kind"] for c in (captured, choice, review, not_last, preview, permission)] == ["multi", "choice", "choice", "multi", "choice", "choice"]
    assert (captured["button"], not_last["button"], preview["preview"]) == ("Submit", "Next", True)
    # alone: the card shows the question whole and answers it; beside: it answers it and the thread still draws it; none: it cannot answer it
    alone, beside, none = [True, True], [False, True], [False, False]
    previewed = question(one["question"], *colours, preview="swatch")
    cases = [
        (many, captured, alone),
        (many, T.card(multi_screen({1}, 3)), alone),
        (one, choice, alone),                                                                    # wrapped lines and markdown's marks change nothing
        (many, review, alone),                                                                   # the review lists it with its answer
        (one, review, none),                                                                     # a question the review does not list
        (many, not_last, alone),                                                                 # its Send goes on through the Next row
        (previewed, preview, beside),                                                            # the card draws no preview, and its buttons answer
        (question(one["question"], *colours, multi=True, preview="swatch"), preview, none),      # several answers, a card of one
        (question(many["question"], *letters, multi=True, preview="swatch"), captured, beside),  # several answers: the card of several, as without previews
        (previewed, choice, none),                                                               # not read as that layout: a number may only move the focus
        (question(one["question"], ("Red", ""), ("Green", ""), preview="swatch"), preview, none),   # the same words over other options
        (one, preview, none),                                                                    # a question without previews, whose descriptions it lacks
        (previewed, None, none),
        (one, permission, none),                                                                 # another dialog
        (many, choice, none),                                                                    # another question
        (question(one["question"], *colours, multi=True), choice, none),                         # several answers, a card of one
        (question(one["question"], ("Red", "warm"), ("Green", "calm")), choice, none),           # the same words over other options
        (question(one["question"], *colours, ("Green", ""), ("Grey", ""), ("Gold", "")), choice, none),   # options the screen does not hold
        (question(one["question"], ("Red", "warm, and a sentence the screen cut off"), colours[1]), choice, none),
        (many, None, none),
    ]
    out = subprocess.run([NODE, "-e", CARRIES, str(LAYER_JS)], input=json.dumps([[q, card] for q, card, _ in cases]),
                         capture_output=True, text=True, check=True, timeout=60).stdout
    assert json.loads(out) == [want for _, _, want in cases]


# ── why the newest page ──────────────────────────────────────────────────────
def test_after_a_cursor_leaves_out_the_later_reply_of_an_open_turn_and_the_newest_page_has_it(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    path = transcript_file(served)
    write(path, [human("go", 1), assistant("Working.", 1, stop="tool_use", tool=True), tool_result(1)])
    base = served["url"] + "/api/chat/thread"
    first = get(base)[2]
    assert said(first["messages"]) == [("user", "go"), ("assistant", "Working.")]
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(assistant("Done.", 2)) + "\n")
    assert said(get(f"{base}?after={first['offset']}")[2]["messages"]) == []
    assert said(get(base + "?n=40")[2]["messages"]) == [("user", "go"), ("assistant", "Working."), ("assistant", "Done.")]



@needs_node
def test_a_message_a_search_result_named_is_put_where_its_time_puts_it():
    def m(uuid, ts):
        return {"uuid": uuid, "ts": ts}
    items = [m("a", "2026-10-14T10:01:00.000Z"), m("b", "2026-10-14T10:05:00.000Z"), m("c", "2026-10-14T10:09:00.000Z")]
    cases = [
        (items, m("x", "2026-10-14T10:06:00.000Z")),     # between two
        (items, m("x", "2026-10-13T08:00:00.000Z")),     # older than all: first
        (items, m("x", "2026-10-15T08:00:00.000Z")),     # newer than all: last
        (items, m("b", "2026-10-14T10:05:00.000Z")),     # the thread holds it: unchanged
        (items, None),                                   # none
        ([], m("x", "2026-10-14T10:06:00.000Z")),        # an empty thread
    ]
    got = run(hit=cases)["hit"]
    ids = [[x["uuid"] for x in g] for g in got]
    assert ids == [["a", "b", "x", "c"], ["x", "a", "b", "c"], ["a", "b", "c", "x"], ["a", "b", "c"], ["a", "b", "c"], ["x"]]
