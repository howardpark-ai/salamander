"""The chat session is sala's own view of a session with three additions (no browser here; test_chat_session_view_ui.py holds the page).

The rule: the session the server is set to talk to (SALA_CHAT_SESSION) is opened like every other session, with the same header, thread, composer (box, attach button,
image paste), spacing and buttons. What it adds is a short list, and a difference outside the list is a defect:
  - its entry, the first line of the sidebar's views above New session, with its name, a small "chat", a working dot and a red count of what waits on the owner;
  - the strip above the thread (what waits on the owner, what is in progress, the kept-back switch with its count), outside #chat because showTail replaces #chat's children;
  - the assistant's messages capped to the left (68ch).
The server marks the session with `"chat": true` in api/sessions, and only that session: every other session's payload is as it was. The kept-back switch
works (the server keeps the turns the owner did not start back: test_chatkeep.py; the page draws each as one quiet line the switch shows or hides). The page of its own that
/chat used to be is retired (test_chatpage.py holds the redirect).

What a wrong answer costs: a second page drawn to look like sala's, a strip that showTail wipes on the first stream event, a name squeezed to nothing in the narrow drawer,
two rows for one session, or a sideways scroll bar on a phone.

Held here without a browser: the payload, and the text of the page, its script and its style sheet. All names are invented."""

from __future__ import annotations

import json
import re
import urllib.request

import pytest

from sala_web import sessions as S
from sala_web.app import STATIC
from conftest import NAME

INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
ATTACH_JS = (STATIC / "attach.js").read_text(encoding="utf-8")   # builds the attach button, its menu and the file input
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
STYLE = (STATIC / "style.css").read_text(encoding="utf-8").replace(":is(#chat-strip-wait, #chat-wait-band)", "#chat-strip-wait")   # the rows and the help are the strip's and the band's: one rule set, read as the strip's
EN = (STATIC / "i18n-en.js").read_text(encoding="utf-8")
KO = (STATIC / "i18n-ko.js").read_text(encoding="utf-8")


def session(name: str) -> S.Session:
    return S.Session(pid=4242, session_id="s-1", name=name, cwd="/srv/demo", status="idle", tmux="x:@0.%0")


def body_of(src: str, head: str) -> str:
    """The text of the function whose declaration starts with `head`, up to the closing brace at the start of a line."""
    i = src.index(head)
    return src[i:src.index("\n}\n", i)]


# ── the payload ──────────────────────────────────────────────────────────────
def test_only_the_chat_session_carries_the_chat_key_and_no_other_key_changes(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    plain = session("demo-other").to_json()
    assert "chat" not in plain
    chat = session("demo-chat").to_json()
    assert chat["chat"] is True
    assert {k: v for k, v in chat.items() if k != "chat"} == {**plain, "name": "demo-chat"}   # nothing else differs between the two


@pytest.mark.parametrize("value", [None, "", "not a name!", "demo-chat-2"])
def test_no_session_carries_it_when_none_is_configured_or_the_name_differs(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    else:
        monkeypatch.setenv("SALA_CHAT_SESSION", value)
    assert "chat" not in session("demo-chat").to_json()


def test_a_sleeping_chat_session_carries_it_too(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    s = session("demo-chat")
    s.sleeping = "2026-10-14T03:00:00Z"
    assert s.to_json()["chat"] is True and s.to_json()["sleeping"] == s.sleeping


def groups(served) -> list[dict]:
    with urllib.request.urlopen(served["url"] + "/api/sessions", timeout=10) as r:
        d = json.load(r)
    return [x for g in d["groups"] for x in g["sessions"]]


def test_api_sessions_marks_the_configured_session_only(served, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    assert all("chat" not in x for x in groups(served))
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-someone-else")
    assert all("chat" not in x for x in groups(served))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    marked = [x for x in groups(served) if x.get("chat")]
    assert [x["name"] for x in marked] == [NAME]


# ── the markup ───────────────────────────────────────────────────────────────
def test_the_entry_is_the_first_line_of_the_views_above_new_session():
    top = INDEX[INDEX.index('<nav class="side-top"'):INDEX.index("</nav>", INDEX.index('<nav class="side-top"'))]
    ids = re.findall(r'<(?:a|button) id="(side-[a-z]+)"', top)
    assert ids[0] == "side-chat" and ids.index("side-chat") < ids.index("side-new") < ids.index("side-ovw"), ids
    entry = re.search(r'<a id="side-chat"[^>]*>.*?</a>', top, re.S).group(0)
    assert 'class="sess side-ovw side-chat"' in entry and entry.split(">", 1)[0].endswith(" hidden"), "a row like the others, hidden until api/chat says a session is set"
    assert re.search(r'<svg width="18" height="18" viewBox="0 0 24 24"[^>]*stroke-width="2" stroke-linecap="round" stroke-linejoin="round"', entry)
    assert entry.count('class="label"') == 1 and 'class="role"' in entry and 'class="dot busy" hidden' in entry and 'class="wchip" hidden' in entry
    assert entry.index('class="wchip"') < entry.index('class="ucount" hidden'), "the waiting count sits left of the unread count, which is the row's far right"
    assert 'data-i18n="ui.side.chatRole"' in entry
    assert " title=" not in entry.split(">", 1)[0] and "data-i18n-title" not in entry, "the tooltip takes the served group's name: only paintChatEntry sets it"
    assert "#chat" not in entry, "its href is the session's own s/<name>, set from api/chat"


def test_the_strip_is_a_sibling_before_chat_and_not_inside_it():
    pane = INDEX[INDEX.index('<section id="chat-pane"'):INDEX.index("</section>", INDEX.index('<section id="chat-pane"'))]
    strip, chat = pane.index('<div id="chat-strip"'), pane.index('<div id="chat">')
    assert strip < chat
    assert re.search(r'<div id="chat-strip"[^>]*hidden></div>', pane), "closed before #chat opens: not a parent of it, and not inside it"
    assert len(re.findall(r'id="chat-strip"', INDEX)) == 1
    # showTail and leaveSession replace #chat's children; nothing there touches the strip
    assert "chat-strip" not in body_of(APP_JS, "function showTail(") and "chat-strip" not in body_of(APP_JS, "function leaveSession(")


def test_what_waits_on_the_owner_is_in_a_pinned_bar_before_the_strip_in_the_pane():
    pane = INDEX[INDEX.index('<section id="chat-pane"'):INDEX.index("</section>", INDEX.index('<section id="chat-pane"'))]
    assert re.search(r'<div id="chat-strip-wait"[^>]*hidden></div>', pane), "closed until the page has something to say"
    assert pane.index('<div id="chat-strip-wait"') < pane.index('<div id="chat-strip"') < pane.index('<div id="chat">'), "a direct child of the scrolling pane, first"
    pin = " ".join(b for s, b in rules(STYLE) if s == "#chat-strip-wait")
    assert "position: sticky" in pin and "top: 0" in pin and "max-height: 40vh" in pin, pin
    assert re.search(r"#chat-strip-wait \.wait \{[^}]*overflow-y: auto", STYLE) and re.search(r"#chat-strip-wait \.wait \{[^}]*overflow-x: hidden", STYLE)
    build = body_of(APP_JS, "function buildChatStrip()")
    assert 'class: "wait-tabs", role: "tablist"' in build and 'el("span", { class: "chev", "aria-hidden": "true" })' in build
    assert "wait-chev" not in build and "wait-chev" not in STYLE, "no chevron button at the far end: each tab carries its own"
    assert 'class: "wait", id: "chat-strip-wait-panel", hidden: true' in build, "a page load starts closed"
    assert 'id: "chat-strip-onit-panel", role: "region"' in build and '<div id="chat-wait-band"' in INDEX and "hidden></div>" in INDEX[INDEX.index('<div id="chat-wait-band"'):][:80], "the band starts hidden, in the composer"
    paint = body_of(APP_JS, "function paintChatWait()")
    assert '$("#chat-strip-wait").hidden = !chatEntryOn();' in paint and '"chat.strip.line"' in paint and '"aria-expanded"' in body_of(APP_JS, "function paintChatBar(")
    assert "shown" not in paint and "length > 0" not in paint, "both lists empty: the bar and both tabs still show (a count of 0 never hides them)"


def test_the_composer_is_sala_s_own_and_nothing_here_draws_another():
    # the page's markup is index.html plus what attach.js builds into the composer row (the attach control)
    ids = re.findall(r'\sid="([^"]+)"', INDEX + ATTACH_JS)
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})
    for one in ("composer", "composer-editor", "attach", "file-input", "send", "chips"):
        assert ids.count(one) == 1, one
    assert "<textarea" not in re.search(r'<div id="chat-strip".*?</div>', INDEX).group(0)
    assert "static/chat.js" not in INDEX and "static/chat.css" not in INDEX, "no second page's script and sheet are loaded into sala's page"
    assert "static/chat.js" not in APP_JS and "SalaChat" not in APP_JS


# ── the script ───────────────────────────────────────────────────────────────
def test_the_flag_decides_the_strip_and_the_body_class_and_the_entry_hides_the_sessions_own_row():
    assert "const chatSelected = () =>" in APP_JS and "s.chat === true" in APP_JS
    sync = body_of(APP_JS, "function chatSync()")
    assert 'document.body.classList.toggle("chat-session", flagged)' in sync and "strip.hidden = !on" in sync
    # opening, leaving and a refreshed list all re-decide it
    for head in ("function selectSession(", "function leaveSession()", "function sessionsRead("):
        assert "chatSync()" in body_of(APP_JS, head), head
    for head in ("function takeSessions(data)", "async function loadSessionRows("):
        assert "sessionsRead(" in body_of(APP_JS, head), head
    assert "takeSessions(data)" in body_of(APP_JS, "async function loadSessions()")
    vis = body_of(APP_JS, "const visibleSessions = (g, p = state.prefs) => {").replace("\n};", "")
    assert "!isChatRow(s)" in vis
    assert "const isChatRow = (s) => !!s && s.chat === true && !!chatLabel();" in APP_JS, "the row stays visible while no entry exists"


def test_the_chat_sessions_unread_count_stays_out_of_the_unread_total():
    assert "unreadTotal(unreadSessions(), state.selected)" in body_of(APP_JS, "function paintUnreadEntry()")
    assert "unreadTotal(unreadSessions(), state.selected)" in body_of(APP_JS, "function renderSidebar()")
    assert "liveSessions().filter((s) => !isChatRow(s))" in APP_JS


def test_the_marks_come_from_api_chat_on_a_timer_that_pauses_while_the_page_is_hidden():
    ms = int(re.search(r"const CHAT_MARKS_MS = (\d+)", APP_JS).group(1))
    assert 20000 <= ms <= 30000
    assert re.search(r"function pollChatMarks\(\) \{ if \(!document\.hidden\) loadChatMarks\(\); \}", APP_JS)
    assert "setInterval(() => { if (!resting()) pollChatMarks(); }, CHAT_MARKS_MS)" in APP_JS, "runs whether or not the chat session is open"
    assert 'sent ? await sent : await fetch("api/chat"' in body_of(APP_JS, "async function loadChatMarks(sent)"), "reads api/chat itself unless handed a read already on its way"
    # the open strip is read again after stream activity, debounced
    soon = body_of(APP_JS, "function chatStripSoon()")
    assert "setTimeout" in soon and "CHAT_STRIP_MS" in soon and "!chatSelected()" in soon
    assert APP_JS.count("chatStripSoon();") >= 3, "after a reset, an append and a status event of the stream"


def test_the_entry_names_the_session_from_api_chat_and_the_drawer_closes_after_it():
    paint = body_of(APP_JS, "function paintChatEntry()")
    assert '"s/" + encodeURIComponent(d.session))' in paint and 'SalaAddress.path("#chat")' in paint
    assert 'a.classList.toggle("selected", here)' in paint and 'a.setAttribute("aria-current", "page")' in paint and 'a.removeAttribute("aria-current")' in paint
    assert "a.hidden = !on" in paint and "dot.hidden = !busy" in paint and "chip.hidden = !waiting" in paint
    assert 'for (const id of ["#side-chat", "#side-ovw", "#side-new", "#side-harness"])' in APP_JS


def test_the_switch_works_and_the_count_floors_with_a_plus():
    build = body_of(APP_JS, "function buildChatStrip()")
    assert "disabled" not in build and "keptOff" not in build and "not active" not in build, "the switch is live: nothing says it is off"
    assert 'addEventListener("change"' in build and "chatView.kept = sw.checked" in build and 'class: "kept-toggle"' in build
    paint = body_of(APP_JS, "function paintChatStrip()")
    assert '"chat.kept.floor" : "chat.kept.count"' in paint and "d.keptLines ?? d.keptToday" in paint
    assert 'classList.toggle("chat-kept-on", flagged && chatView.kept)' in body_of(APP_JS, "function chatSync()")
    for key in ("chat.wait.note", "chat.wait.new", "chat.onit.note", "chat.kept.toggle",
                "chat.strip.line"):
        assert f'"{key}"' in APP_JS, key


# ── the style sheet ──────────────────────────────────────────────────────────
def rules(css: str) -> list[tuple[str, str]]:
    """(selector, body) of every flat rule of a style sheet (a rule inside an @media block is read as the rule it is)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        sel = m.group(1).strip()
        if sel.startswith("@media"):          # "@media (...) { sel" arrives as one selector: the part after the media query's own bracket
            sel = sel.split(")", 1)[1].strip() if ")" in sel else sel
        out.append((sel, m.group(2)))
    return out


def test_the_left_cap_is_one_rule_on_the_assistants_text_under_the_chat_session_class():
    caps = [(s, b) for s, b in rules(STYLE) if "chat-session" in s and ".msg.assistant .md" in s]
    assert len(caps) == 1 and "max-width: 68ch" in caps[0][1] and "#chat" in caps[0][0], caps


def test_the_strip_is_not_drawn_above_a_thread_that_is_still_loading():
    key = "app.loadingTranscript"
    hide = [(s, " ".join(b.split())) for s, b in rules(STYLE) if key in s]
    assert hide == [(f'body.chat-session #chat-strip:has(+ #chat > .empty[data-i18n="{key}"])', "display: none;")], "one rule, on the strip alone: the pinned bar stays"
    # what the selector matches is what app.js draws, for a live session and for a sleeping one, and no other place writes that line
    line = f'el("div", {{ class: "empty", text: tl("{key}"), "data-i18n": "{key}" }})'
    assert line in body_of(APP_JS, "function selectSession(") and line in body_of(APP_JS, "async function showSleeping(")
    assert APP_JS.count(line) == 2 and APP_JS.count(f'"{key}"') == 4
    assert '$("#chat-strip").replaceChildren(kept);' in APP_JS      # what the rule takes away: the switch; the pinned part is another element
    assert re.search(r'<div id="chat-strip"[^>]*></div>\s*<div id="chat">', INDEX), "`+ #chat`: the strip is the element right before the thread"


def test_the_strip_s_rules_are_scoped_to_it_and_the_entry_has_a_floor_for_its_name():
    bare_names = re.compile(r"\.(wait|wait-\w+|sec-head|back-row|kept-toggle|kept-row|answer|new|count)(?![\w-])")
    start = STYLE.index("The strip (app.js buildChatStrip)")
    block = STYLE[STYLE.index("*/", start) + 2:STYLE.index("@media (pointer: coarse) { #chat-strip")]
    for sel, _ in rules(block):
        sel = sel.strip()
        assert sel.startswith("#chat-strip") and ", " not in re.sub(r"\([^)]*\)", "", sel).replace(", #chat-strip", ""), sel
    for sel, _ in rules(STYLE):                 # and the strip's bare class names are nowhere else in the sheet
        for part in re.sub(r"\([^)]*\)", "()", sel).split(","):
            assert not bare_names.match(part.strip()), part
    entry = " ".join(b for s, b in rules(STYLE) if s == ".side-chat .label")
    assert "min-width: 48px" in entry, "a long name gives way to its ellipsis, never to nothing"
    chip = " ".join(b for s, b in rules(STYLE) if s.startswith(".wchip") and "hidden" not in s)
    assert "var(--waiting)" in chip and "var(--waiting-text)" in chip, "the red of what waits on the owner, not the orange unread count"
    assert any(s.startswith(".chip-tip") for s, _ in rules(STYLE)) and any(".side-chat .ucount[hidden]" in s for s, _ in rules(STYLE))


def test_nothing_the_chat_session_adds_scrolls_sideways():
    mine = [(s, b) for s, b in rules(STYLE) if "#chat-strip" in s or "chat-session" in s or ".side-chat" in s or ".wchip" in s or "#chat-pane" in s and "chat-session" in s]
    assert len(mine) > 20
    for sel, body in mine:
        assert not re.search(r"overflow(-x)?\s*:\s*(scroll|auto)", body), (sel, body)
    strip = " ".join(b for s, b in rules(STYLE) if "#chat-strip" in s)
    assert "overflow-wrap: anywhere" in strip and "min-width: 0" in strip


# ── the words ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("key", ["ui.side.chatRole", "ui.side.chatTip", "ui.side.chatWait.one", "ui.side.chatWait.other"])
def test_the_new_strings_are_in_english_and_in_korean_as_escapes(key):
    ko_key = key.replace(".one", ".other")
    assert f'"{key}": ' in EN and f'"{ko_key}": ' in KO
    line = next(l for l in KO.splitlines() if l.lstrip().startswith(f'"{ko_key}":'))
    assert re.search(r"\\u[0-9a-f]{4}", line) and line.isascii(), line


@pytest.mark.parametrize("key", ["chat.wait.note", "chat.wait.new", "chat.wait.none", "chat.onit.note", "chat.onit.help", "chat.onit.working", "chat.onit.ready", "chat.strip.line",
                                 "chat.kept.toggle", "chat.kept.count", "chat.kept.floor", "chat.kept.open", "chat.state.busy",
                                 "chat.src.sala", "chat.src.board", "chat.src.session", "chat.src.task", "chat.src.system", "chat.src.other"])
def test_the_strips_strings_are_in_both_languages(key):
    assert f'"{key}": ' in EN and f'"{key}": ' in KO


# The second list's help line is behind a (?), not drawn under the list (the browser side is test_chat_onit_ui.py).
def test_the_second_lists_help_line_is_the_one_the_owner_chose_in_both_languages_as_escapes():
    en = re.search(r'"chat\.onit\.note": "([^"]*)"', EN).group(1)
    assert en == "What the assistant has said it will report back on in this chat. When it is done, the line leaves this list; what waits for you is in the {group} list. Tap a line marked Reply ready and the session checks where it stands now and answers at the bottom of the chat. The tap shows only a short bubble marked with an arrow on your side. If no session is running, nothing is sent and the original message is shown under this list instead."
    assert re.search(r'"chat\.onit\.help": "About this list"', EN)
    ko_note = re.search(r'"chat\.onit\.note": "([^"]*)"', KO).group(1)
    ko_help = re.search(r'"chat\.onit\.help": "([^"]*)"', KO).group(1)
    assert ko_note.isascii() and ko_help.isascii() and "\\u" in ko_note and "\\u" in ko_help, "Korean stays escapes in the file"
    # the first sentence, the owner's own, in code points (the file holds no Hangul)
    want = "".join(chr(c) for c in (0xC774, 0x20, 0xCC44, 0xD305, 0xC5D0, 0xC11C, 0x20, 0xACB0, 0xACFC, 0xB97C, 0x20, 0xC54C, 0xB824, 0x20, 0xB4DC, 0xB9AC, 0xAE30, 0xB85C, 0x20, 0xD55C, 0x20,
                                    0xC77C, 0xC785, 0xB2C8, 0xB2E4, 0x2E, 0x20))
    # and, once done, that the line leaves this list and what waits for the owner is in the first one, by its served name
    want += "".join(chr(c) for c in (0xB05D, 0xB098, 0xBA74, 0x20, 0xC774, 0x20, 0xBAA9, 0xB85D, 0xC5D0, 0xC11C, 0x20, 0xC0AC, 0xB77C, 0xC9D1, 0xB2C8, 0xB2E4, 0x2E, 0x20, 0xB0B4, 0xAC00, 0x20, 0xD560, 0x20, 0xC77C, 0xC740, 0x20)) + "{group}" + "".join(chr(c) for c in (0x20, 0xBAA9, 0xB85D, 0xC5D0, 0x20, 0xC788, 0xC2B5, 0xB2C8, 0xB2E4, 0x2E))
    want += " \ub2f5\ubcc0 \uc900\ube44\ub428 \uc904\uc744 \ub204\ub974\uba74 \uc138\uc158\uc774 \uadf8 \uc77c\uc758 \uc9c0\uae08 \uc0c1\ud0dc\ub97c \ud655\uc778\ud574 \ucc44\ud305 \ub9e8 \uc544\ub798\uc5d0 \ub2f5\ud569\ub2c8\ub2e4. \ub204\ub978 \uc904\uc740 \ud654\uc0b4\ud45c\uac00 \ubd99\uc740 \uc9e7\uc740 \ub9d0\ud48d\uc120\uc73c\ub85c\ub9cc \ubcf4\uc785\ub2c8\ub2e4. \uc2e4\ud589 \uc911\uc778 \uc138\uc158\uc774 \uc5c6\uc73c\uba74 \uc544\ubb34\uac83\ub3c4 \ubcf4\ub0b4\uc9c0 \uc54a\uace0 \uc6d0\ub798 \uba54\uc2dc\uc9c0\ub97c \uc774 \ubaa9\ub85d \uc544\ub798\uc5d0 \ubcf4\uc5ec \uc90d\ub2c8\ub2e4."
    assert json.loads('"' + ko_note + '"') == want


def test_the_help_line_is_a_pressed_button_and_a_hidden_box_never_a_line_under_the_list():
    build = body_of(APP_JS, "function buildChatStrip()")
    onit = build[build.index('id: "chat-strip-onit-panel"'):]
    onit = onit[:onit.index("const tab = ")]
    assert "chat.onit.note" not in onit and "wait-cap" not in onit, "no always-visible version under the band's list"
    assert 'class: "wait-help", hidden: true, "aria-expanded": "false", "aria-controls": "chat-strip-onit-help"' in build
    assert 'tx("chat.onit.help", null, "aria-label")' in body_of(APP_JS, "function chatHelpText("), "the label is set with the box's text"
    assert 'class: "wait-pop", id: "chat-strip-onit-help", role: "note", hidden: true });' in build, "the box's text comes from chatHelpText"
    assert "wait-cap" not in build and 'chat.wait.note' not in build, "the first list's note is behind the (?) too"
    assert 'help.addEventListener("click", () => chatHelp(pop.hidden || help.dataset.tip === "peek"))' in build, "a press on the (?) toggles, and keeps a box the focus opened"
    assert 'document.addEventListener("click"' in build and 'e.key === "Escape"' in build, "a press elsewhere and Escape shut it"
    assert "bar = el(\"div\", { class: \"wait-bar\" }, tabs, help, pop)" in build, "in the bar, not among the tabs"
    paint_bar = body_of(APP_JS, "function paintChatBar(")
    assert "u.help.hidden = !open;" in paint_bar and "chatHelp(false)" in paint_bar, "it goes with its list"
    assert "parts = chatHelpParts(group)" in paint_bar and "chatHelpText(parts)" in paint_bar, "the list says its own lines"
    assert 'u.pop.getAttribute("data-says") !== JSON.stringify(parts)' in paint_bar, "a box whose lines are no longer these is shut"
    pick = body_of(APP_JS, "function chatHelpParts(")
    assert 'return [["chat.wait.note"]];' in pick and "chat.mine" not in pick, "the first says the moves' note only: no done lines wait for the owner"
    assert 'el("span", tx(key, vars))' in body_of(APP_JS, "function chatHelpText("), "worded again on a language change"
    # the band's own (?): a pressed button of the band's head, with the note of the waiting list and the first list's served name
    assert 'id: "chat-wait-band-help", role: "note", hidden: true' in build and '"aria-controls": "chat-wait-band-help"' in build
    band = body_of(APP_JS, "function paintChatBand(")
    assert '[["chat.onit.note", { group }], ["chat.onit.arrivedNote"]]' in band and 'el("span", tx(key, vars))' in band, "the band says its note with the first list's name and what Arrived means, worded again on a language change"
    matters = '[["chat.matters.help", { group }], ["chat.matters.helpReady"]]'
    assert matters in band, "with the matters drawn, their note is behind the same (?)"
    # the server sends no `matters` with no row to list (test_chat_matters.py), so they never leave an empty band
    show = "show = (chatSelected() || chatAhead()) && (!!m || onIt.length > 0);"
    assert show in band, "drawn only in the chat view (drawn ahead included), and only with a waiting message or a matter"


def test_the_help_box_is_hidden_by_default_wraps_and_stays_inside_the_bar():
    rule = " ".join(b for s, b in rules(STYLE) if s == "#chat-strip-wait .wait-pop")
    assert "position: absolute" in rule and "top: 100%" in rule and "right: 12px" in rule, rule
    assert "max-width: min(320px, calc(100% - 24px))" in rule and "overflow-wrap: anywhere" in rule and "white-space" not in rule, rule
    assert any(s == "#chat-strip-wait .wait-pop[hidden]" and "display: none" in b for s, b in rules(STYLE)), "it is not drawn until pressed"
    assert any(s == "#chat-strip-wait .wait-help[hidden]" and "display: none" in b for s, b in rules(STYLE))
    assert "position: relative" in " ".join(b for s, b in rules(STYLE) if s == "#chat-strip-wait .wait-bar")
    assert not re.search(r"#chat-strip-wait \.wait-pop[^{]*\{[^}]*overflow-x: (auto|scroll)", STYLE), "no sideways scroll"


def test_the_answer_link_is_gone_and_the_title_is_the_one_link_to_the_item():
    # the strings: no "Answer" in either table, and the page asks for none (a leftover key is a dead string; a use of a missing key shows its raw name)
    assert '"chat.wait.answer"' not in EN and '"chat.wait.answer"' not in KO and "chat.wait.answer" not in APP_JS
    assert not re.search(r"\.answer\b", STYLE), "no rule of the old Answer link stays in the style sheet"
    assert 'class: "answer"' not in APP_JS
    row = body_of(APP_JS, "function chatWaitRow(")
    # the id as stackshot wrote it, set as text, before the title; the whole title is the link, opening in a new tab the safe way; with no address the title is plain text
    assert 'const label = w.board && !w.id.includes("#") ? w.board + "#" + w.id : w.id;' in row and 'el("span", { class: "wait-id", text: label })' in row and "if (w.id && w.subject && !w.named)" in row
    assert row.index("wait-id") < row.index("wait-link")
    assert 'class: "wait-link", href: w.url, target: "_blank", rel: "noopener noreferrer", text: title' in row
    assert 'class: "wait-title", text: title' in row and "w.subject || w.id" in row
    assert "innerHTML" not in row, "what the board wrote is set as text"
    # one link a row beside the title, never a second: the only other `a` is the second list's id label (idLink, from a row's own url), which is the id and not a second title
    assert row.count('el("a"') == 1, "the title's link alone"
    # the look: the title link keeps the visible focus ring, on a touch screen its box is padded to the 44 px target and lifted above the line under it; the id wraps inside the row
    assert "#chat-strip-wait a:focus-visible" in STYLE
    assert re.search(r"@media \(pointer: coarse\) \{[^\n]*#chat-strip-wait \.wait-row \{ padding-block: 4px 0; \} #chat-strip-wait \.wait-line \{ grid-template-rows: 20px 44px; \} #chat-strip-wait \.wait-subj \.wait-link \{ align-self: center; padding-block: 12px; \}", STYLE)
    idrule = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait-id")
    assert "white-space: nowrap" in idrule and "max-width: 14em" in idrule and "user-select" not in idrule, idrule     # the id is never wrapped; it is cut only past 14em, far over any item number
    linkrule = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait-subj :is(.wait-title, .wait-link)")
    assert "text-overflow: ellipsis" in linkrule and "white-space: nowrap" in linkrule and "grid-row: 2" in linkrule, "the title has the second row to itself, cut with an ellipsis, never wrapped"


def test_the_open_list_has_no_heading_and_the_panel_is_named_by_its_tab_s_words():
    for table_ in (EN_T, KO_T):
        assert "chat.wait.h" not in table_ and "chat.wait.sub" not in table_, "the heading's strings are gone from both tables"
    assert "chat.wait.h" not in APP_JS and "chat.wait.sub" not in APP_JS and "sec-head" not in APP_JS
    assert not re.search(r"\.sec-head\b", STYLE), "no rule of the old heading row stays"
    build = body_of(APP_JS, "function buildChatStrip()")
    assert '"aria-labelledby": "chat-strip-tab-move" }, waitList, moveNone, waitNote);' in build, "the panel starts with the list, no heading (its empty line follows it)"
    assert 'u.wait.setAttribute("aria-label", u.moveLine.textContent)' in body_of(APP_JS, "function paintChatWait()")
    assert EN_T["chat.wait.note"] and KO_T["chat.wait.note"], "the note is in both tables"
    assert '"chat.wait.note"' in body_of(APP_JS, "function chatHelpParts("), "the first list's note is behind the (?), not under the list"


def test_a_row_is_two_rows_and_the_box_is_a_clean_cover():
    row = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait-row")
    assert "display: grid" not in row and "padding: 8px 12px" in row, "a card with 8px above and below its two rows"
    line = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait-line")
    assert "display: grid" in line and "grid-template-rows: 20px 20px" in line, "the line is a grid of two rows of 20px"
    subj = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait-subj")
    assert "line-height: 20px" in subj and "grid-template-columns: subgrid" in subj and "grid-row: 1 / 3" in subj, "the label, the tag and the title are cells of the line's own grid"
    chip = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .new")
    assert "grid-row: 1" in chip and "line-height: 20px" in chip, "the tag is on the first row, as high as the number beside it"
    assert not [sel for sel, _ in rules(STYLE) if sel in ("#chat-strip-wait .wait-row::before", "#chat-strip-wait .wait-subj::before")], "no dot"
    box = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait")
    assert "background: var(--panel)" in box and "border-bottom: 1px solid var(--border)" in box and "box-shadow: var(--shadow-pop)" in box and "max-height: 40vh" in box
    wait = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait")
    assert re.search(r"padding: \d+px 16px 12px", wait) and "overflow-y: auto" in wait, "the list's own scroll ends with 12px of room under the last row"


def test_the_open_list_shows_that_it_scrolls_with_a_bottom_band_that_the_end_of_the_list_wipes_out():
    wait = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait")
    bg = re.search(r"background:\s*([^;]+);", wait)
    assert bg, "the list's own scroll has a cue: background layers on the list itself"
    cover, shadow = (x.strip() for x in re.split(r",\s*(?=linear-gradient)", bg.group(1)))
    # the cover is the first layer (painted over the shadow), attached to the content (local), at its end, in the panel colour, as high as it needs to wipe the shadow out
    cover_h = int(re.search(r"bottom / 100% (\d+)px no-repeat local$", cover).group(1))
    solid = int(re.search(r"var\(--panel\) (\d+)%", cover).group(1))
    # the shadow is the second: fixed to the visible box's bottom edge (scroll), 24 px of the text colour fading in towards the edge
    shadow_h = int(re.search(r"bottom / 100% (\d+)px no-repeat scroll$", shadow).group(1))
    assert shadow_h == 24 and "color-mix(in srgb, var(--text)" in shadow and shadow.startswith("linear-gradient(to bottom, transparent,"), shadow
    assert cover.startswith("linear-gradient(to top, var(--panel)"), cover
    assert cover_h * solid / 100 >= shadow_h, "at the end of the list the cover's solid part is at least as high as the shadow, so nothing of the band is left"
    assert cover_h % 4 == 0 and shadow_h % 4 == 0, "the 4 px grid"
    # nothing is added over the rows: no pseudo-element on the list, no mask, no new box; the sideways scroll stays off
    assert not [sel for sel, _ in rules(STYLE) if re.match(r"#chat-strip-wait \.wait(-list)?::(before|after)", sel)]
    assert "mask" not in wait and "overflow-x: hidden" in wait and "overflow-y: auto" in wait
    assert "var(--panel)" in next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait"), "the cover's colour is the box's own"


def test_a_new_tag_stands_on_the_first_row_after_the_number_and_never_wraps():
    tag = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .new")
    assert "grid-column: 2" in tag and "grid-row: 1" in tag and "white-space: nowrap" in tag and "margin-inline-start" not in tag, "the tag is the second cell of the first row, with no margin before it"
    assert "margin-inline-end: 8px" in tag, "8 px between the tag and what follows it on the row"
    assert not [sel for sel, _ in rules(STYLE) if ":has(+ .new)" in sel], "the title is on the second row: it keeps no gap for a tag"
    # the number's own end margin keeps the tag off it
    assert "margin-inline-end: 8px" in next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait-id")
    assert 'subj.append(el("span", { class: "new", ...tx("chat.wait.new") }))' in body_of(APP_JS, "function chatWaitRow(") and "new Text" not in body_of(APP_JS, "function chatWaitRow(")


def test_an_open_list_with_no_rows_says_so_in_one_line_in_the_cards_style():
    build, paint = body_of(APP_JS, "function buildChatStrip()"), body_of(APP_JS, "function paintChatWait()")
    # the move list holds a line of its own, between its rows and its note; it shows exactly when the list has no rows
    assert 'moveNone = el("p", { class: "wait-empty", hidden: true })' in build and "waitList, moveNone, waitNote" in build
    assert "u.moveNone.hidden = n > 0;" in paint
    # its words name the group as the tab does (not a name written into the page), in both languages
    assert 'u.moveNone.textContent = tl("chat.wait.none", { group });' in paint
    assert "{group}" in re.search(r'"chat\.wait\.none": "([^"]*)"', EN).group(1) and "{group}" in re.search(r'"chat\.wait\.none": "([^"]*)"', KO).group(1)
    # the card's own fill, border and corner as a row's, and the one line is not drawn when it is hidden
    line = next(b for sel, b in rules(STYLE) if sel == "#chat-strip-wait .wait-empty")
    for part in ("background: var(--strip-row)", "border: 1px solid var(--border)", "border-radius: 8px", "padding: 8px 12px"):
        assert part in line, part
    assert any(sel == "#chat-strip-wait .wait-empty[hidden]" and "display: none" in b for sel, b in rules(STYLE))


def test_the_kept_lines_are_drawn_by_one_function_in_sala_s_own_renderer_and_hidden_unless_the_switch_is_on():
    assert 'if (m.role === "kept") return renderKept(m, into);' in body_of(APP_JS, "function renderMessage(")
    kept = body_of(APP_JS, "function renderKept(")
    assert "m.gone" in kept and "old.replaceWith(box)" in kept and "appendToChat(box, into)" in kept and "return false" in kept   # never counted as a new message
    assert "innerHTML" not in kept, "what a session wrote is set as text"
    assert APP_JS.count("function renderMessage(") == 1 and "chat.js" not in INDEX and "chat.css" not in INDEX, "no second renderer, no second page"
    shown = [b for s, b in rules(STYLE) if s == "#chat .msg.kept"]
    assert shown and "display: none" in shown[0], "off by default, whatever the session"
    on = [b for s, b in rules(STYLE) if s == "body.chat-kept-on #chat .msg.kept"]
    assert on and "display: flex" in on[0] and not re.search(r"overflow(-x)?\s*:\s*(scroll|auto)", on[0])


# ── stackshot's name for the group: "Your move" ──────────────────────────────
# The strip, the list heading, their titles and the sidebar chip name the owner's group as stackshot does ("Your move"; Korean: its own
# label), in both languages. The retired wording ("Waiting on you" and the Korean phrase built on "waiting") is in neither table for them.
def cp(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


MY_TURN = cp(0xB0B4, 0x20, 0xCC28, 0xB840)                   # stackshot's own Korean label for the group
RETIRED_KO = cp(0xAE30, 0xB2E4, 0xB9AC, 0xB294)               # the stem of the retired Korean phrase
MOVE_KEYS = ["chat.strip.line", "ui.side.chatTip", "ui.side.chatWait.one", "ui.side.chatWait.other"]


def table(src: str) -> dict[str, str]:
    """Key -> text of an i18n table; the Korean one holds its text as \\uXXXX escapes, which JSON reads back."""
    return {m.group(1): json.loads(f'"{m.group(2)}"') for m in re.finditer(r'^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)",?\s*$', src, flags=re.M)}


EN_T, KO_T = table(EN), table(KO)


def test_the_english_words_are_the_fallback_name_and_a_parameter_for_the_served_one():
    assert EN_T["chat.group"] == "Your move"                      # sala's own copy: the fallback only
    assert EN_T["chat.strip.line"] == "{group} \u00b7 {n}"
    assert "chat.strip.expand" not in EN_T and "chat.strip.collapse" not in EN_T, "the tab's own aria-expanded says it: no hover title for the chevron"
    assert EN_T["ui.side.chatWait.one"].format(n=1, group="Your move") == "1 item in Your move"
    assert EN_T["ui.side.chatWait.other"].format(n=3, group="Your move") == "3 items in Your move"
    assert EN_T["ui.side.chatTip"] == "Open the chat session, with the list: {group}"


def test_the_korean_words_are_the_fallback_label_and_a_parameter_for_the_served_one():
    assert KO_T["chat.group"] == MY_TURN
    assert KO_T["chat.strip.line"] == "{group} \u00b7 {n}"
    assert "chat.strip.expand" not in KO_T and "chat.strip.collapse" not in KO_T
    assert KO_T["ui.side.chatWait.other"].format(n=3, group=MY_TURN) == MY_TURN + " 3" + cp(0xAC74)
    assert KO_T["ui.side.chatTip"].count("{group}") == 1 and MY_TURN not in KO_T["ui.side.chatTip"]
    assert "ui.side.chatWait.one" not in KO_T, "Korean has one plural form"


@pytest.mark.parametrize("key", MOVE_KEYS)
def test_neither_language_still_holds_the_retired_phrase_for_these_keys(key):
    if key in EN_T:
        assert not re.search(r"waiting on you|waits on you|move waiting|moves waiting", EN_T[key], flags=re.I), (key, EN_T[key])
    if key in KO_T:
        assert RETIRED_KO not in KO_T[key], (key, KO_T[key])
    assert key in EN_T or key.replace(".one", ".other") in KO_T


def test_no_string_of_either_table_says_waiting_on_you():
    for name, t in (("en", EN_T), ("ko", KO_T)):
        for key, text in t.items():
            assert not re.search(r"waiting on you|waits on you", text, flags=re.I), (name, key, text)
    assert not [k for k, v in KO_T.items() if k.startswith(("chat.strip.", "chat.wait.", "ui.side.chatWait", "ui.side.chatTip")) and RETIRED_KO in v]


def test_the_page_words_the_line_the_titles_and_the_chip_through_those_keys():
    paint = body_of(APP_JS, "function paintChatWait()")
    assert 'tl("chat.strip.line", { n, group })' in paint
    assert 'tab.setAttribute("aria-expanded", String(open))' in body_of(APP_JS, "function paintChatBar(")
    entry = body_of(APP_JS, "function paintChatEntry()")
    assert "const group = chatGroupName(d.group);" in entry
    assert 'a.title = tl("ui.side.chatTip", { group });' in entry and 'tl("ui.side.chatWait", { n: waiting, group })' in entry
    assert "chat.wait.h" not in APP_JS, "the open list has no heading of its own: its tab says it"


def test_the_minute_refresh_decides_the_pinned_lists_by_the_entry_alone_and_the_kept_row_by_the_chat_view():
    """paintChatWait runs from refreshChatOnit every 60 s on every page: the lists in the bar (the shell's) follow the entry alone, and the kept-back row follows the chat view (chatSync)."""
    paint, sync = body_of(APP_JS, "function paintChatWait()"), body_of(APP_JS, "function chatSync()")
    assert "const strip = $(\"#chat-strip\"), was = !strip.hidden, on = flagged && chatEntryOn();" in sync and "flagged = chatSelected()" in sync
    assert "hidden = !chatEntryOn()" in paint and "chatSelected" not in paint and "hidden = false" not in paint
