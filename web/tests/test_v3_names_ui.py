"""The sender line of the page at /v3 (static/v3-names.js, v3-names.css) in a headless Chromium (skipped when none is installed; GitHub CI runs it);
test_v3_names.py holds what needs no browser.

The rule: the first reply of each run of replies has one line above it with an initial avatar and the sender's name; the owner's messages have none
and stay on the right; the renderers draw nothing different; `/` is the page it was.

Held here, against the real server with the chat session's thread answered by a stand-in (so that a thread can be any sequence of messages):
  - a thread `A A A U A U U A` (A a reply, U the owner's) has exactly three lines, before the first, fifth and eighth message;
  - a message made only of tool calls sits between two replies and leaves one run, starts none, and does not end the owner's;
  - a reply the stream adds continues a run with no second line and starts one after an owner's message; an older page read above the first message
    does not leave a second line at the join; a redraw (the language) keeps the count and words the avatar again;
  - the avatar's letter is the name's first code point (a Korean name and one that starts beyond the first plane, from the server's setting);
  - the advanced flag (`data-advanced` on <html>, set here) names the open session, and takes the flag away names the display name again;
  - a session with a picture (a file beside sala's config) wears it on the sender line and on the pill, filling the circle; one whose file
    does not load shows the letter;
  - a session that is not the chat session's draws no line in daily mode;
  - at 390 and 1280, light and dark: two lines for a run of three replies, an owner's message and a reply; a line above its reply and at its left
    edge; the second and third replies of the run with no line and within 12 px of the one before; the owner's bubble right of the pane's middle; the
    name's contrast at least 4.5:1; no sideways scroll;
  - the cost of the pass on a long transcript (the cumulative mark `v3-names:pass`), at most 30 ms in all.

Not held: a first-paint threshold (the time is printed for the CI log, not asserted: a threshold on a shared runner is a guess).

What a wrong answer costs: a thread that names its sender twice, never, or as someone else; a page that scrolls sideways. Names and texts are invented;
every temporary folder is removed as the test ends."""

from __future__ import annotations

import base64
import json
import shutil
import statistics
import time

import pytest

from bigfixture import big_transcript
from conftest import CHAT_READY, NAME, SID, register_session, transcript_file
from helpers_board_items_ui import wait_for

OWNER = "Rowan"
DISPLAY = "Ada"
PHONE, DESKTOP = (390, 844), (1280, 800)
SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]
SCHEMES = [pytest.param(True, id="dark"), pytest.param(False, id="light")]
KOREAN = "".join(map(chr, (0xD55C, 0xB098, 0xC774)))     # three Hangul syllables
ASTRAL = chr(0x1F680) + "Bot"                             # a name that starts beyond the first plane: one code point, two UTF-16 units

# the stand-in for GET api/chat/thread: `window.__thread` is the whole thread, `window.__size` how many messages one read holds (a read of the
# newest ones, or `before=<index>` for the page before that index); the rest of the page talks to the real server
THREAD_STUB = """(() => {
  const real = window.fetch.bind(window);
  window.__thread = []; window.__size = 50; window.__reads = [];
  window.fetch = (u, o) => {
    const s = String(u);
    if (!s.startsWith('api/chat/thread')) return real(u, o);
    window.__reads.push(s);
    const q = new URLSearchParams(s.split('?')[1] || '');
    const end = q.has('before') ? Number(q.get('before')) : window.__thread.length;
    const from = Math.max(0, end - window.__size);
    return Promise.resolve(new Response(JSON.stringify({ session: %s, messages: window.__thread.slice(from, end), before: from, start: from === 0, busy: false }),
      { headers: { 'Content-Type': 'application/json' } }));
  };
})()""" % json.dumps(NAME)

KINDS = """[...document.querySelectorAll('#chat > .msg')].map((m) => m.classList.contains('user') ? 'U' : m.classList.contains('tools-only') ? 'T' : 'A').join('')"""
LABELLED = """[...document.querySelectorAll('#chat > .msg')].map((m, i) => m.querySelector(':scope > .v3-who') ? i : -1).filter((i) => i >= 0)"""
WHO = """[...document.querySelectorAll('#chat .v3-who')].map((w) => ({ name: w.querySelector('.v3-name').textContent, letter: w.querySelector('.v3-avatar').textContent,
  label: w.querySelector('.v3-avatar').getAttribute('aria-label'), first: w === w.parentElement.firstElementChild }))"""


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    """The chat session is the fixture's, named DISPLAY; no setting of the machine's own; the test's folder removed at its end."""
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_CHAT_NAME", DISPLAY)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def say(i: int, who: str, text: str = "") -> dict:
    """Message i of a thread: a reply (A), the owner's (U) or one of tool calls alone (T)."""
    base = {"uuid": f"m-{i}", "ts": f"2026-11-20T10:{i % 60:02d}:00.000Z"}
    if who == "U":
        return {**base, "role": "user", "blocks": [{"kind": "text", "text": text or f"Question {i}", "truncated": False}]}
    if who == "T":
        return {**base, "role": "assistant", "model": "claude-opus-5-5",
                "blocks": [{"kind": "tool_use", "id": f"t{i}", "name": "Bash", "summary": "true", "input": "{}", "truncated": False}]}
    return {**base, "role": "assistant", "model": "claude-opus-5-5", "blocks": [{"kind": "text", "text": text or f"Reply {i}", "truncated": False}]}


def thread(kinds: str, start: int = 0) -> list[dict]:
    return [say(start + i, k) for i, k in enumerate(kinds)]


def open_v3(browser, served, size=PHONE, dark=True, path=None, msgs=None, page=None, ready=True) -> None:
    """The page at `path` (default: the chat session under /v3) at `size` in a dark or light palette, its thread `msgs` (None: the stand-in answers
    an empty one) read `page` messages at a time."""
    browser.send("Page.enable")
    browser.send("Page.navigate", {"url": "about:blank"})                    # a second open in one test is a real load
    assert wait_for(browser, "location.href === 'about:blank'", 10.0)
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": THREAD_STUB})
    init = f"window.__thread = {json.dumps(msgs or [])}; window.__size = {page or 50};"
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": f"(() => {{ {init} }})()"})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
    browser.send("Page.navigate", {"url": f"{served['url']}/{path if path is not None else 'v3/chat'}"})
    browser.wait_ready(CHAT_READY if ready else "")


def labelled(browser, want: list[int], timeout: float = 20.0) -> None:
    ok = wait_for(browser, f"JSON.stringify({LABELLED}) === '{json.dumps(want, separators=(',', ':'))}'", timeout)
    assert ok, (browser.evaluate(KINDS), browser.evaluate(LABELLED), want)


# ── the unit predicates ──────────────────────────────────────────────────────
def test_a_thread_of_a_a_a_u_a_u_u_a_has_three_lines_before_the_first_fifth_and_eighth(browser, served):
    open_v3(browser, served, msgs=thread("AAAUAUUA"))
    assert browser.evaluate(KINDS) == "AAAUAUUA"
    labelled(browser, [0, 4, 7])
    who = browser.evaluate(WHO)
    assert who == [{"name": DISPLAY, "letter": "A", "label": f"Avatar of {DISPLAY}", "first": True}] * 3
    assert browser.evaluate("document.querySelectorAll('#chat > .msg.user .v3-who').length") == 0, "the owner's messages have none"


@pytest.mark.parametrize("kinds,want", [("ATA", [0]), ("TA", [1]), ("UTA", [2]), ("ATTAUTA", [0, 6]), ("AUTA", [0, 3])],
                         ids=["between-replies", "first", "after-owner", "two-rows", "owner-then-tools"])
def test_a_message_of_tool_calls_alone_neither_breaks_nor_starts_a_run(browser, served, kinds, want):
    open_v3(browser, served, msgs=thread(kinds))
    assert browser.evaluate(KINDS) == kinds
    labelled(browser, want)
    assert browser.evaluate("document.querySelectorAll('#chat > .msg.tools-only .v3-who').length") == 0


def test_a_reply_the_stream_adds_continues_a_run_and_one_after_the_owner_starts_one(browser, served):
    open_v3(browser, served, msgs=thread("UA"))
    labelled(browser, [1])
    for kinds, want in (("UAA", [1]), ("UAAT", [1]), ("UAATA", [1]), ("UAATAU", [1]), ("UAATAUA", [1, 6]), ("UAATAUAA", [1, 6])):
        browser.evaluate(f"window.__thread = {json.dumps(thread(kinds))}; SalaThreadLayer.refresh(); ''")
        assert wait_for(browser, f"{KINDS} === {json.dumps(kinds)}", 20.0), kinds
        labelled(browser, want)


def test_an_older_page_read_above_the_first_message_leaves_no_second_line_at_the_join(browser, served):
    msgs = thread("AAAUAUUA")
    open_v3(browser, served, msgs=msgs, page=7)
    # the page read first holds seven messages, the first of them a reply that opens a run; the one before it joins that run
    assert wait_for(browser, f"{KINDS} === 'AAAUAUUA'", 30.0), browser.evaluate(KINDS)
    labelled(browser, [0, 4, 7])
    assert [r for r in browser.evaluate("window.__reads") if "before=" in r], "the older page was read"
    assert browser.evaluate("document.querySelector('#chat > .msg').getAttribute('data-uuid')") == "m-0"


def test_a_redraw_keeps_the_count_and_the_avatar_follows_the_language(browser, served):
    open_v3(browser, served, msgs=thread("AAAUAUUA"))
    labelled(browser, [0, 4, 7])
    browser.evaluate("window.__same = document.querySelector('#chat > .msg'); SalaI18n.setLang('ko'); ''")
    labelled(browser, [0, 4, 7])
    assert browser.evaluate("window.__same === document.querySelector('#chat > .msg')")
    ko = browser.evaluate(WHO)
    assert len(ko) == 3 and all(w["label"] != f"Avatar of {DISPLAY}" and DISPLAY in w["label"] for w in ko), ko
    browser.evaluate("SalaI18n.setLang('en'); SalaThreadLayer.refresh(); ''")
    labelled(browser, [0, 4, 7])
    assert {w["label"] for w in browser.evaluate(WHO)} == {f"Avatar of {DISPLAY}"}


@pytest.mark.parametrize("name", [KOREAN, ASTRAL, "ada"], ids=["korean", "beyond-the-first-plane", "lower-case"])
def test_the_avatars_letter_is_the_names_first_code_point(browser, served, monkeypatch, name):
    monkeypatch.setenv("SALA_CHAT_NAME", name)
    open_v3(browser, served, msgs=thread("AUA"))
    labelled(browser, [0, 2])
    who = browser.evaluate(WHO)
    assert [w["name"] for w in who] == [name, name] and [w["letter"] for w in who] == [list(name)[0]] * 2, who

def test_the_advanced_flag_names_the_open_session_and_taking_it_away_names_the_display_name(browser, served):
    open_v3(browser, served, msgs=thread("AAUA"))
    labelled(browser, [0, 3])
    browser.evaluate("document.documentElement.setAttribute('data-advanced', '1'); ''")
    assert wait_for(browser, f"[...document.querySelectorAll('#chat .v3-name')].every((n) => n.textContent === {json.dumps(NAME)})", 10.0)
    labelled(browser, [0, 3])
    assert {w["letter"] for w in browser.evaluate(WHO)} == {NAME[0]}
    browser.evaluate("document.documentElement.removeAttribute('data-advanced'); ''")
    assert wait_for(browser, f"[...document.querySelectorAll('#chat .v3-name')].every((n) => n.textContent === {json.dumps(DISPLAY)})", 10.0)
    labelled(browser, [0, 3])


# an invented picture: one red square
PICTURE = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 2" width="2" height="2"><rect width="2" height="2" fill="#c33"/></svg>'
DRAWN = """[...document.querySelectorAll('#chat .v3-avatar, #v3-pill .v3-pill-face')].map((box) => { const i = box.querySelector('img'), a = box.getBoundingClientRect(),
  b = i && i.getBoundingClientRect(); return { letter: box.textContent, src: i && i.getAttribute('src'), ok: !!i && i.complete && i.naturalWidth > 0,
  fills: !!i && a.width === b.width && a.height === b.height, shown: a.width > 0 }; })"""


def picture(tmp_path, monkeypatch, data: str) -> None:
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    (tmp_path / "avatars").mkdir()
    (tmp_path / "avatars" / f"{NAME}.svg").write_text(data, encoding="utf-8")


@pytest.mark.parametrize("dark", SCHEMES)
def test_a_session_with_a_picture_wears_it_on_the_line_and_the_pill(browser, served, monkeypatch, tmp_path, dark):
    picture(tmp_path, monkeypatch, PICTURE)
    open_v3(browser, served, dark=dark, msgs=thread("AUA"))
    labelled(browser, [0, 2])
    assert wait_for(browser, f"(() => {{ const d = {DRAWN}; return d.length === 3 && d.every((x) => x.ok); }})()", 10.0), browser.evaluate(DRAWN)
    # the chat session's picture is drawn from the served page's own copy of it (app.py _chat_face), which names the address api/config gives it
    carried = browser.evaluate("(() => { const m = document.querySelector('meta[name=chat-face]'); return [m.dataset.at, m.content]; })()")
    assert carried[0].startswith(f"api/avatar/{NAME}?v=") and carried[1].startswith("data:image/svg+xml;base64,"), carried[0]
    assert base64.b64decode(carried[1].split(",", 1)[1]) == PICTURE.encode("utf-8"), "the embedded picture is the file's own bytes"
    for d in browser.evaluate(DRAWN):
        assert d["letter"] == "" and d["src"] == carried[1] and d["fills"] and d["shown"], d


# the answers about the sessions (the chat view's row, the list) are held until window.__release(), so the thread is drawn with no session selected yet (chatlayer.js early)
HELD_LIST = """(() => { const real = window.fetch.bind(window); let release; const gate = new Promise((r) => { release = r; });
  window.__release = () => { release(); return ''; };
  window.fetch = (url, opts) => (String(url) === 'api/sessions' || String(url).startsWith('api/chat/session')) ? gate.then(() => real(url, opts)) : real(url, opts); })()"""


def test_a_thread_drawn_before_any_session_is_selected_wears_the_picture(browser, served, monkeypatch, tmp_path):
    picture(tmp_path, monkeypatch, PICTURE)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HELD_LIST})
    open_v3(browser, served, msgs=thread("AUA"), ready=False)
    lines = f"(() => {{ const d = {DRAWN}.filter((x) => x.src || x.letter); return d.length === 2 && d.every((x) => x.ok); }})()"
    assert wait_for(browser, lines, 20.0), browser.evaluate(DRAWN)
    assert browser.evaluate("state.selected") is None
    browser.evaluate("window.__release()")
    assert wait_for(browser, f"(() => {{ const d = {DRAWN}; return state.selected !== null && d.length === 3 && d.every((x) => x.ok); }})()", 20.0), browser.evaluate(DRAWN)


def test_a_moved_session_wears_the_picture_of_its_name(browser, served, monkeypatch, tmp_path):
    picture(tmp_path, monkeypatch, PICTURE)
    open_v3(browser, served, msgs=thread("A"))
    face = ("(() => { const b = document.createElement('span'); SalaAvatar(b, %s, 'X');"
            " return b.querySelector('img') ? 'picture' : b.textContent; })()")
    assert browser.evaluate(face % json.dumps(f"{NAME}@vm-a")) == "picture"
    assert browser.evaluate(face % json.dumps("nobody@vm-a")) == "X"


def test_a_picture_that_does_not_load_leaves_the_letter(browser, served, monkeypatch, tmp_path):
    picture(tmp_path, monkeypatch, "not a picture")
    open_v3(browser, served, msgs=thread("AUA"))
    labelled(browser, [0, 2])
    assert wait_for(browser, f"{DRAWN}.every((x) => !x.src && x.letter)", 10.0), browser.evaluate(DRAWN)
    assert [w["letter"] for w in browser.evaluate(WHO)] == [DISPLAY[0]] * 2


def test_a_session_that_is_not_the_chat_session_draws_no_line_in_daily_mode(browser, served, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION")
    open_v3(browser, served, path="v3/s/" + register_session(served, NAME, SID))   # in daily mode (Advanced off) a session's address is its id
    assert browser.evaluate("document.documentElement.dataset.ui") == "v3"
    assert not browser.evaluate("document.body.classList.contains('chat-layer')")
    assert browser.evaluate("document.querySelectorAll('#chat .msg.assistant').length") >= 1
    time.sleep(0.5)
    assert browser.evaluate("document.querySelectorAll('.v3-who').length") == 0
    browser.evaluate("document.documentElement.setAttribute('data-advanced', '1'); ''")
    assert wait_for(browser, "document.querySelectorAll('#chat .msg.assistant .v3-who').length >= 1", 10.0), "advanced mode names the session"


# ── the live predicates ──────────────────────────────────────────────────────
# the contrast of a text against what is behind it: the colours as the page computes them, the backgrounds laid over each other up the tree
CONTRAST = """(() => {
  const parse = (c) => { const m = c.match(/[\\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
  const over = (top, under) => ({ r: top.r * top.a + under.r * (1 - top.a), g: top.g * top.a + under.g * (1 - top.a), b: top.b * top.a + under.b * (1 - top.a), a: 1 });
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const el = document.querySelector('#chat .v3-name');
  const layers = [];
  for (let e = el; e; e = e.parentElement) layers.push(parse(getComputedStyle(e).backgroundColor));
  let bg = { r: 255, g: 255, b: 255, a: 1 };
  for (const l of layers.reverse()) bg = over(l, bg);
  const fg = over(parse(getComputedStyle(el).color), bg);
  const hi = Math.max(lum(fg), lum(bg)), lo = Math.min(lum(fg), lum(bg));
  return (hi + 0.05) / (lo + 0.05);
})()"""

# the boxes of the thread: each message's top, bottom and left, its line's and its first reply text's, and the owner's bubble's right edge from the middle of the chat pane (the thread is centered in the room beside the docked sidebar, so the edge itself moves by half the sidebar's width)
BOXES = """(() => {
  const r = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right }; };
  const msgs = [...document.querySelectorAll('#chat > .msg')];
  return { msgs: msgs.map((m) => ({ box: r(m), who: m.querySelector(':scope > .v3-who') ? r(m.querySelector(':scope > .v3-who')) : null,
                                     text: m.querySelector(':scope > :not(.v3-who)') ? r(m.querySelector(':scope > :not(.v3-who)')) : null })),
           owner: msgs.filter((m) => m.classList.contains('user')).map((m) => r(m.querySelector('.bubble')).r - (document.getElementById('chat-pane').getBoundingClientRect().left + document.getElementById('chat-pane').clientWidth / 2)),
           scrollW: document.documentElement.scrollWidth, innerW: innerWidth, paneW: [document.getElementById('chat-pane').scrollWidth, document.getElementById('chat-pane').clientWidth] };
})()"""


@pytest.mark.parametrize("dark", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_a_run_of_three_replies_an_owner_message_and_a_reply_has_two_lines_placed_as_the_rule_says(browser, served, size, dark):
    msgs = thread("AAAUA")
    open_v3(browser, served, size=size, dark=dark, msgs=msgs)
    labelled(browser, [0, 4])
    browser.settle("document.getElementById('chat')")
    got = browser.evaluate(BOXES)
    assert browser.evaluate("document.querySelectorAll('#chat .v3-who').length") == 2
    ms = got["msgs"]
    for i in (0, 4):
        who, text = ms[i]["who"], ms[i]["text"]
        assert who["b"] <= text["t"] + 2, (i, who, text)
        assert abs(who["l"] - text["l"]) <= 1, (i, who, text)
    for i in (1, 2):
        assert ms[i]["who"] is None
        assert 0 <= ms[i]["box"]["t"] - ms[i - 1]["box"]["b"] <= 12, (i, ms[i]["box"], ms[i - 1]["box"])
    assert ms[3]["who"] is None
    assert len(got["owner"]) == 1 and got["owner"][0] > 0, got["owner"]   # the owner's bubble ends right of the pane's middle: it stays on the right
    assert browser.evaluate(CONTRAST) >= 4.5
    assert got["scrollW"] <= got["innerW"] and got["paneW"][0] <= got["paneW"][1], got


# ── the cost of the pass ─────────────────────────────────────────────────────
def as_chat_turns(text: str) -> str:
    """The long transcript of the load tests, as the chat session's thread reads it: its prompts typed by the owner, its text-only replies final."""
    out = []
    for line in text.splitlines():
        d = json.loads(line)
        blocks = d["message"]["content"]
        kinds = {b["type"] for b in blocks}
        if d["type"] == "user" and not d.get("isMeta") and kinds == {"text"}:
            d["origin"], d["promptSource"] = {"kind": "human"}, "typed"
        elif d["type"] == "assistant" and "tool_use" not in kinds:
            d["message"]["stop_reason"] = "end_turn"
        out.append(json.dumps(d))
    return "\n".join(out) + "\n"


def test_the_pass_costs_the_long_transcript_less_than_30_ms(browser, served, capsys):
    """The pass writes one mark, `v3-names:pass`, whose detail holds its count and the milliseconds of all of them. The load of the thread is timed in
    the same run and printed, not asserted."""
    transcript_file(served).write_text(as_chat_turns(big_transcript(600, scale=0.4)))

    def load(path: str) -> tuple[float, dict | None]:
        browser.send("Page.enable")
        browser.send("Page.navigate", {"url": "about:blank"})
        assert wait_for(browser, "location.href === 'about:blank'", 10.0)
        browser.width, browser.height = PHONE
        browser.send("Emulation.setDeviceMetricsOverride", {"width": PHONE[0], "height": PHONE[1], "deviceScaleFactor": 1, "mobile": True})
        browser.send("Page.navigate", {"url": f"{served['url']}/{path}"})
        browser.wait_ready("document.querySelectorAll('#chat > .msg').length >= 100")
        browser.settle("document.getElementById('chat')")
        drawn = browser.evaluate("(() => { const m = performance.getEntriesByName('sessions:painted')[0]; return m ? m.startTime : performance.now(); })()")
        mark = browser.evaluate("(() => { const m = performance.getEntriesByName('v3-names:pass').pop(); return m ? m.detail : null; })()")
        return drawn, mark

    new, last = [], None
    for _ in range(3):
        t, last = load("v3/chat")
        new.append(t)
    assert last is not None and last["passes"] >= 1, "the pass ran and wrote its mark"
    assert last["ms"] <= 30, last
    with capsys.disabled():
        print(f"\nv3-names: pass {last['ms']:.1f} ms over {last['passes']} passes; painted median {statistics.median(new):.0f} ms (not asserted)")
