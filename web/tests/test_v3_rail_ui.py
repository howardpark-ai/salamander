"""The /v3 page's rail in a headless Chromium (skipped when none is installed; GitHub CI runs it). The model under node, the files and the sheet's scope
are test_v3_rail.py. All names are invented.

The world: the chat session (the front agent, shown as "Ada") and nine other sessions, three of them at work, in the real server's session list; the
list's answer for the front agent carries a count of 4 unread replies (a stand-in over api/sessions: the count is what unread.py would send). Each
check is held at 390 x 844 and 1280 x 800 where it has a width, in the light and the dark scheme:
  - the rail is one list: a title, the front agent's row first, then one collapsed group holding the nine others; the group opens on a press; the three
    busy sessions have a dot with no text and the others none; the old list (project groups, drag, fork, Unread-only) is not drawn;
  - the front agent's row shows the count of unread replies while another session is open, and none while it is open itself;
  - a row opens its session in the same page: the address becomes /v3/s/<name>, the page's own selectSession runs, its thread and stream and composer
    are that session's, the row is marked, and the front agent's row brings the daily look back (no label in the bar, no advanced flag);
  - another session in the bar: a label names it, the sender line over its replies names it, a busy one shows the spinner;
  - Advanced off: the sidebar is there (docked on a desktop, the ☰ drawer on a phone) but has no sessions rail and no row in it, no scrim, nothing of
    the rail takes a tab stop; the switch in the sidebar's lower part brings the rail and takes it away again, in place, twice;
  - a wide window: the rail is docked, 240 to 300 px wide, and the thread keeps at least 640 px; every row and the group's button are 44 px high;
  - a phone: the rail is a drawer opened by a button in the bar row; it closes on a row, the scrim and Back; no sideways scroll, drawer open or shut;
  - the tooltip: a hover leaves it closed, a press opens it, a second press, a press outside and Escape close it;
  - the words follow the language in place; the text and the count have at least 4.5:1 against their ground in both schemes, and the palettes differ;
  - the paint of 60 sessions is no slower than the old sidebar's by more than 10 percent (and 1 ms), and asks for nothing from the server;
  - `/` is the page it was: its sidebar draws the old list and has no rail.
Not held here: the installed app's drawer gesture, a rail over the real fleet's sessions, a long-task count during a poll (a shared runner is not steady
enough for a threshold; v3_probe.py prints them)."""

from __future__ import annotations

import json
import subprocess
import urllib.request

import pytest

from conftest import CHAT_READY, NAME, transcript_line
from sala_web import sessions as S
from sala_web import transcript as TR
from test_board_items_ui import wait_for
from test_chat_session_view_ui import DESKTOP, PHONE, api_chat
from test_i18n import EN, KO
from test_v3_bar_ui import SCHEMES, SIZES, key, open_at
from test_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

PEERS = [f"peer-{i}" for i in range(1, 10)]
BUSY = {"peer-2", "peer-5", "peer-8"}
UNREAD = 4

# api/sessions as the server answers it, with the front agent's count and role set (what unread.py would send for a session with replies not yet read)
SESSIONS_STUB = """(() => {
  const real = window.fetch.bind(window);
  window.fetch = (u, o) => !String(u).startsWith('api/sessions') ? real(u, o) : real(u, o).then((r) => r.json()).then((d) => {
    for (const sc of d.scopes || []) for (const g of sc.groups || []) for (const s of g.sessions || [])
      if (s.name === %s) { s.role = 'front'; s.unread_count = %d; s.unread = true; }
    return new Response(JSON.stringify(d), { headers: { 'Content-Type': 'application/json' } });
  });
})()""" % (json.dumps(NAME), UNREAD)

ROWS = "[...document.querySelectorAll('#v3-rail .v3-rail-row')]"
SHOWN = "((e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden')"
SAVED = "document.documentElement.hasAttribute('data-v3-advanced')"


PROCS: list = []


@pytest.fixture(autouse=True)
def reap():
    """The peers' stand-in processes (one `sleep` each: a session's record needs a live process of its own, and two sessions on one process
    share a thread); ended by the handle that started each, on every exit."""
    try:
        yield
    finally:
        while PROCS:
            p = PROCS.pop()
            try:
                p.terminate()
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=10)
            except OSError:
                pass


def add_peers(served) -> None:
    """Nine more live sessions beside the fake one, each on a process and a thread of its own; three are mid-turn, so the server reads them as busy."""
    claude = served["settings"].claude_dir
    for i, name in enumerate(PEERS, 1):
        proc = subprocess.Popen(["sleep", "600"])
        PROCS.append(proc)
        sid = f"bbbbbbbb-0000-4000-8000-{i:012d}"
        cwd = f"/work/{name}"
        (claude / "sessions" / f"{proc.pid}.json").write_text(json.dumps(
            {"pid": proc.pid, "sessionId": sid, "name": name, "cwd": cwd, "status": "busy" if name in BUSY else "idle", "tmux": f"x:@{i}.%{i}",
             "procStart": S.proc_start(proc.pid)}))
        proj = claude / "projects" / TR.project_slug(cwd)
        proj.mkdir(parents=True, exist_ok=True)
        text = transcript_line("user", [{"type": "text", "text": f"hello from {name}"}], f"{name}-u", human=True)
        if name not in BUSY:
            text += transcript_line("assistant", [{"type": "text", "text": f"I am {name}"}], f"{name}-a", model="claude-opus-5-5")
        (proj / f"{sid}.jsonl").write_text(text)


def save_advanced(served, on: bool) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": on}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def rail_at(browser, served, monkeypatch, size=DESKTOP, scheme="dark", path=None, on=True, v3=True, ready=CHAT_READY) -> None:
    """The page at `path` (default: the front agent's) in `size` and `scheme`, Advanced saved `on`; with it on, waits until the rail has its ten rows."""
    add_peers(served)
    save_advanced(served, on)
    open_at(browser, served, monkeypatch, path or ("/chat" if v3 else f"/old/s/{NAME}"), size, scheme, doc=api_chat(), scripts=[SESSIONS_STUB], ready=ready)
    if v3 and on:
        assert wait_for(browser, f"{ROWS}.length === 10", 20.0), browser.evaluate(f"JSON.stringify({ROWS}.map((r) => r.dataset.key))")


def press(browser, selector: str) -> None:
    browser.evaluate(f"document.querySelector({json.dumps(selector)}).click(); ''")


def open_group(browser) -> None:
    if browser.evaluate("document.getElementById('v3-rail-others').getAttribute('aria-expanded')") != "true":
        press(browser, "#v3-rail-others")
    assert wait_for(browser, f"{SHOWN}(document.getElementById('v3-rail-list')) && document.getElementById('v3-rail-others').getAttribute('aria-expanded') === 'true'", 5.0)


def open_drawer(browser) -> None:
    press(browser, "#v3-rail-open")
    assert wait_for(browser, "document.body.classList.contains('side-open')", 5.0)
    # the slide takes .18 s; a headless page with no frame to draw holds it at its start, so it is finished by hand before anything is measured
    assert wait_for(browser, "(document.getAnimations().forEach((a) => a.finish()), document.getElementById('sidebar').getBoundingClientRect().left === 0)", 5.0)


def thread_has(browser, text: str) -> bool:
    return wait_for(browser, f"document.getElementById('chat').textContent.includes({json.dumps(text)})", 20.0)


# ── the list ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_the_rail_is_one_list_with_the_front_agent_first_and_the_others_in_one_collapsed_group(served, browser, monkeypatch, size):
    rail_at(browser, served, monkeypatch, size)
    parts = browser.evaluate("[...document.querySelectorAll('#v3-rail > *')].map((e) => e.tagName.toLowerCase() + '.' + e.className.split(' ')[0])")
    assert parts == ["h2.v3-rail-title", "a.v3-rail-row", "div.v3-rail-group"], parts
    front = browser.evaluate("(() => { const a = document.querySelector('#v3-rail > .v3-rail-row'); return { key: a.dataset.key, text: a.textContent, label: a.getAttribute('aria-current') }; })()")
    assert front == {"key": NAME, "text": "Ada", "label": "page"}, front   # the front agent is open: marked, and no count
    assert browser.evaluate("document.getElementById('v3-rail-others').getAttribute('aria-expanded')") == "false"
    assert browser.evaluate(f"!{SHOWN}(document.getElementById('v3-rail-list')) && document.getElementById('v3-rail-list').children.length") == 9
    assert sorted(browser.evaluate("[...document.querySelectorAll('#v3-rail-list > a')].map((a) => a.dataset.key)")) == PEERS
    assert not browser.evaluate(f"{ROWS}.slice(1).some((r) => {SHOWN}(r))"), "a collapsed row is not drawn"
    if size == PHONE:
        open_drawer(browser)
    press(browser, "#v3-rail-others")
    assert wait_for(browser, f"{ROWS}.slice(1).every((r) => {SHOWN}(r))", 5.0)
    assert browser.evaluate("document.querySelector('#v3-rail-others .v3-rail-n').textContent") == "9"
    press(browser, "#v3-rail-others")
    assert wait_for(browser, f"!{ROWS}.slice(1).some((r) => {SHOWN}(r))", 5.0), "a second press folds it again"


def test_busy_sessions_have_a_dot_with_no_text_and_the_others_none(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    dots = browser.evaluate("[...document.querySelectorAll('#v3-rail .v3-rail-dot')].map((d) => ({ key: d.closest('a').dataset.key, text: d.textContent, kids: d.children.length }))")
    assert sorted(d["key"] for d in dots) == sorted(BUSY) and all(d["text"] == "" and d["kids"] == 0 for d in dots), dots
    assert browser.evaluate(f"{ROWS}[0].querySelector('.v3-rail-dot')") is None
    assert browser.evaluate("document.querySelectorAll('#v3-rail .v3-rail-dot[aria-label]').length") == 3
    assert browser.evaluate("document.querySelector('#v3-rail-others .v3-rail-any') !== null"), "folded, the group says that one inside is at work"
    open_group(browser)
    assert browser.evaluate("document.querySelector('#v3-rail-others .v3-rail-any') === null || !" + SHOWN + "(document.querySelector('#v3-rail-others .v3-rail-any'))")


def test_the_old_list_is_not_drawn_no_grouping_no_drag_no_fork_no_filters(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    open_group(browser)
    gone = browser.evaluate("""({
      list: document.querySelectorAll('#session-list *').length,
      grouping: document.querySelectorAll('#sidebar .scope, #sidebar .group, #sidebar .group-title, #sidebar .scope-title').length,
      drag: document.querySelectorAll('#v3-rail [draggable], #v3-rail .sess-more, #v3-rail [role=menu], #v3-rail a[href*="from"]').length,
      sess: document.querySelectorAll('#v3-rail .sess').length,
      views: [...document.querySelectorAll('#sidebar .side-top, #sidebar .toggle, #side-foot, #side-note')].filter(%s).length })""" % SHOWN)
    assert gone == {"list": 0, "grouping": 0, "drag": 0, "sess": 0, "views": 0}, gone
    assert browser.evaluate("document.querySelectorAll('#v3-rail a, #v3-rail button').length") == 1 + 1 + 1 + 9


def test_the_front_agents_row_shows_the_count_of_unread_replies_while_another_session_is_open(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, path="/v3/s/peer-1")
    assert browser.evaluate("document.querySelector('#v3-rail > .v3-rail-row .v3-rail-count') === null") is False
    chip = browser.evaluate("(() => { const c = document.querySelector('#v3-rail > .v3-rail-row .v3-rail-count'); return { text: c.textContent, label: c.getAttribute('aria-label'), at: c.closest('a').dataset.key }; })()")
    assert chip == {"text": str(UNREAD), "label": f"{UNREAD} unread replies", "at": NAME}, chip
    assert browser.evaluate(f"{ROWS}.filter((r) => r.querySelector('.v3-rail-count')).length") == 1
    assert browser.evaluate("document.querySelector('#v3-rail-others').getAttribute('aria-expanded')") == "true", "the open session is never hidden in the folded group"
    assert browser.evaluate("document.querySelector('#v3-rail a[aria-current=page]').dataset.key") == "peer-1"


# ── selecting a row ──────────────────────────────────────────────────────────
def test_a_row_opens_its_session_in_the_same_page_and_the_front_agents_row_brings_the_daily_look_back(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    calls = browser.evaluate("window.__sel = []; const was = selectSession; selectSession = (...a) => { window.__sel.push(a[0]); return was(...a); }; ''")
    open_group(browser)
    press(browser, "#v3-rail-list a[data-key='peer-3']")
    assert wait_for(browser, "location.pathname.endsWith('/s/peer-3')", 10.0), browser.evaluate("location.pathname")
    assert thread_has(browser, "I am peer-3")
    got = browser.evaluate("""({ sel: state.selected, calls: window.__sel, stream: !!state.es && state.es.readyState !== 2, composer: %s(document.getElementById('composer')),
      thread: document.getElementById('chat').textContent.includes(%s), mark: document.querySelector('#v3-rail a[aria-current=page]').dataset.key,
      advanced: document.documentElement.hasAttribute('data-advanced'), who: document.getElementById('v3-rail-who').textContent, shown: %s(document.getElementById('v3-rail-who')) })""" % (SHOWN, json.dumps("hello from " + NAME), SHOWN))
    assert got["sel"] == "peer-3" and got["calls"] == ["peer-3"] and got["stream"] and got["composer"] and not got["thread"], got
    assert got["mark"] == "peer-3" and got["advanced"] is True and got["who"] == "peer-3" and got["shown"], got
    press(browser, f"#v3-rail a[data-key='{NAME}']")
    assert wait_for(browser, f"location.pathname.endsWith('/chat') && state.selected === {json.dumps(NAME)}", 10.0)
    assert wait_for(browser, "!document.documentElement.hasAttribute('data-advanced') && document.getElementById('v3-rail-who').hidden", 5.0)
    assert browser.evaluate("document.documentElement.hasAttribute('data-v3-advanced')"), "the rail stays; only the look is the daily one"


def test_another_session_is_named_in_the_bar_and_over_its_replies_and_a_busy_one_shows_the_spinner(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    open_group(browser)
    press(browser, "#v3-rail-list a[data-key='peer-1']")
    assert thread_has(browser, "I am peer-1")
    assert wait_for(browser, "[...document.querySelectorAll('#chat .v3-who .v3-name')].map((n) => n.textContent).join() === 'peer-1'", 10.0), browser.evaluate("document.getElementById('chat').innerHTML")
    assert browser.evaluate("document.getElementById('v3-work')") is None
    assert browser.evaluate("document.getElementById('v3-bar').contains(document.getElementById('v3-rail-who')) && document.getElementById('v3-rail-who').textContent") == "peer-1"
    press(browser, "#v3-rail-list a[data-key='peer-2']")
    assert thread_has(browser, "hello from peer-2")
    assert wait_for(browser, "document.getElementById('v3-work') !== null", 15.0), browser.evaluate("document.getElementById('top-status').innerHTML")
    assert browser.evaluate("document.getElementById('v3-rail-who').textContent") == "peer-2"


# ── Advanced off ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_with_advanced_off_the_sidebar_is_there_with_no_sessions_rail_and_no_tab_stop_in_what_is_off(served, browser, monkeypatch, size):
    """The sidebar is always there (the screens, the search box, the lower part); Advanced off takes away only the sessions rail and the entries Advanced gates."""
    rail_at(browser, served, monkeypatch, size, on=False)
    assert browser.evaluate("(document.getElementById('sidebar'), " + SAVED + ")") is False
    docked = size == DESKTOP
    got = browser.evaluate("""({
      sidebar: getComputedStyle(document.getElementById('sidebar')).display, scrim: getComputedStyle(document.getElementById('scrim')).display,
      button: getComputedStyle(document.getElementById('v3-rail-open')).display, rows: document.querySelectorAll('#v3-rail *').length,
      railStops: [...document.querySelectorAll('#v3-rail a, #v3-rail button, #v3-rail input, #v3-rail [tabindex]')].filter(%s).length,
      sessionsNav: %s(document.getElementById('v3-nav-sessions')), pages: document.getElementById('v3-go-pages') !== null,
      stops: [...document.querySelectorAll('#sidebar a, #sidebar button, #sidebar input, #sidebar [tabindex]')].filter(%s).length,
      main: document.getElementById('main').getBoundingClientRect().left, overflow: document.documentElement.scrollWidth - innerWidth })""" % (SHOWN, SHOWN, SHOWN))
    assert got["rows"] == 0 and got["railStops"] == 0 and got["sessionsNav"] is False and got["pages"] is False and got["overflow"] == 0 and got["scrim"] == "none", got
    assert got["sidebar"] != "none", "the sidebar is not behind the Advanced switch"
    if docked:
        assert got["button"] == "none" and got["main"] == 260 and got["stops"] > 0, got   # docked: the page starts where the sidebar ends, its entries take a tab stop
    else:
        assert got["button"] != "none" and got["main"] == 0 and got["stops"] == 0, got   # a phone: the ☰ button is drawn, the shut drawer takes no tab stop


def test_the_switch_in_the_sidebar_brings_the_rail_and_takes_it_away_in_place_twice(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, on=False)
    assert browser.evaluate(f"{SHOWN}(document.getElementById('v3-advanced'))"), "the switch is in the docked sidebar's lower part"
    for _ in range(2):
        press(browser, "#v3-advanced")
        assert wait_for(browser, f"{SAVED} && {ROWS}.length === 10 && {SHOWN}(document.getElementById('v3-rail'))", 10.0), browser.evaluate(f"{SAVED}")
        press(browser, "#v3-advanced")
        assert wait_for(browser, f"!{SAVED} && {ROWS}.length === 0 && !{SHOWN}(document.getElementById('v3-rail')) && {SHOWN}(document.getElementById('sidebar'))", 10.0)
    assert browser.evaluate("location.pathname").endswith("/chat"), "no reload, no navigation"


# ── where it sits ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("scheme", SCHEMES)
def test_on_a_wide_window_the_rail_is_docked_240_to_300_px_and_the_thread_keeps_640(served, browser, monkeypatch, scheme):
    rail_at(browser, served, monkeypatch, DESKTOP, scheme)
    open_group(browser)
    m = browser.evaluate("""(() => { const b = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return { l: r.left, r: r.right, w: r.width, h: r.height, t: r.top, b: r.bottom }; };
      return { side: b('#sidebar'), pane: b('#chat-pane'), main: b('#main'), rows: %s.map((r) => r.getBoundingClientRect().height), group: b('#v3-rail-others'), tipBtn: b('#v3-rail-tip-btn'),
        overflow: document.documentElement.scrollWidth - innerWidth, fixed: getComputedStyle(document.getElementById('sidebar')).position, scroll: document.getElementById('v3-rail').scrollWidth - document.getElementById('v3-rail').clientWidth }; })()""" % ROWS)
    assert m["side"]["l"] == 0 and 240 <= m["side"]["w"] <= 300 and m["fixed"] == "static", m
    assert m["pane"]["w"] >= 640 and m["side"]["r"] <= m["main"]["l"] + 1 and m["overflow"] <= 0 and m["scroll"] <= 0, m
    assert all(h >= 44 for h in m["rows"]) and m["group"]["h"] >= 44 and m["tipBtn"]["h"] >= 44 and m["tipBtn"]["w"] >= 44, m
    assert not browser.evaluate(SHOWN + "(document.getElementById('v3-rail-open'))"), "a docked rail has no button to open"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_on_a_phone_the_rail_is_a_drawer_opened_from_the_bar_and_closed_by_a_row_the_scrim_and_back(served, browser, monkeypatch, scheme):
    rail_at(browser, served, monkeypatch, PHONE, scheme)
    shut = browser.evaluate(f"""({{ side: {SHOWN}(document.getElementById('sidebar')), button: document.getElementById('v3-rail-open').getBoundingClientRect().toJSON(),
      bar: document.getElementById('v3-bar').getBoundingClientRect().toJSON(), overflow: document.documentElement.scrollWidth - innerWidth,
      expanded: document.getElementById('v3-rail-open').getAttribute('aria-expanded'), inBar: document.getElementById('v3-bar').contains(document.getElementById('v3-rail-open')) }})""")
    assert not shut["side"] and shut["inBar"] and shut["expanded"] == "false" and shut["overflow"] <= 0, shut
    assert shut["button"]["width"] >= 32 and shut["button"]["height"] >= 32 and shut["button"]["left"] >= 0 and shut["button"]["bottom"] <= shut["bar"]["bottom"] + 1, shut
    path = browser.evaluate("location.pathname")
    open_drawer(browser)
    open_group(browser)
    m = browser.evaluate(f"""({{ side: document.getElementById('sidebar').getBoundingClientRect().toJSON(), scrim: {SHOWN}(document.getElementById('scrim')),
      rows: {ROWS}.map((r) => r.getBoundingClientRect().height), overflow: document.documentElement.scrollWidth - innerWidth,
      expanded: document.getElementById('v3-rail-open').getAttribute('aria-expanded') }})""")
    assert m["side"]["left"] == 0 and m["side"]["right"] <= 390 and m["scrim"] and m["expanded"] == "true" and m["overflow"] <= 0, m
    assert len(m["rows"]) == 10 and all(h >= 44 for h in m["rows"]), m
    press(browser, "#v3-rail-list a[data-key='peer-4']")        # a row: the drawer closes, the session opens
    assert wait_for(browser, "!document.body.classList.contains('side-open') && location.pathname.endsWith('/s/peer-4') && state.selected === 'peer-4'", 10.0)
    assert not browser.evaluate("(document.getAnimations().forEach((a) => a.finish()), " + SHOWN + "(document.getElementById('sidebar')))")
    open_drawer(browser)
    press(browser, "#scrim")                                       # the scrim
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    open_drawer(browser)
    here = browser.evaluate("location.pathname")
    browser.evaluate("history.back(); ''")                          # Back closes the drawer and stays on the page
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    assert browser.evaluate("location.pathname") == here and path != here
    assert browser.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


# ── the tooltip ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_the_tooltip_opens_on_a_press_and_not_on_a_hover_and_closes_on_a_second_press_outside_and_escape(served, browser, monkeypatch, size):
    rail_at(browser, served, monkeypatch, size)
    if size == PHONE:
        open_drawer(browser)
    box = f"{SHOWN}(document.getElementById('v3-rail-tip'))"
    browser.evaluate("for (const t of ['mouseover', 'mouseenter', 'pointerover', 'pointerenter', 'focus', 'focusin']) document.getElementById('v3-rail-tip-btn').dispatchEvent(new Event(t, { bubbles: true })); ''")
    assert browser.evaluate(box) is False, "a hover or a focus alone opens nothing"
    press(browser, "#v3-rail-tip-btn")
    assert wait_for(browser, box, 5.0)
    got = browser.evaluate("(() => { const r = document.getElementById('v3-rail-tip').getBoundingClientRect(); return { text: document.getElementById('v3-rail-tip').textContent, l: r.left, r: r.right, t: r.top, b: r.bottom, vw: innerWidth, vh: innerHeight, expanded: document.getElementById('v3-rail-tip-btn').getAttribute('aria-expanded') }; })()")
    assert got["text"] == EN["v3.rail.tip"] and got["l"] >= 0 and got["r"] <= got["vw"] and got["t"] >= 0 and got["b"] <= got["vh"] and got["expanded"] == "true", got
    assert EN["v3.rail.tip"] not in browser.evaluate("document.getElementById('v3-rail').textContent"), "no explanation is inline"
    press(browser, "#v3-rail-tip-btn")
    assert wait_for(browser, "!" + box, 5.0)
    press(browser, "#v3-rail-tip-btn")
    assert wait_for(browser, box, 5.0)
    press(browser, "#chat")                                         # outside
    assert wait_for(browser, "!" + box, 5.0)
    press(browser, "#v3-rail-tip-btn")
    assert wait_for(browser, box, 5.0)
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, "!" + box, 5.0)
    assert browser.evaluate(SHOWN + "(document.getElementById('v3-rail'))"), "Escape closes the box and only the box"


# ── words and colours ────────────────────────────────────────────────────────
def test_the_words_follow_the_language_in_place(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    before = browser.evaluate("[document.querySelector('.v3-rail-title').textContent, document.querySelector('.v3-rail-others-l').textContent, document.getElementById('v3-rail-tip-btn').getAttribute('aria-label')]")
    assert before == [EN["v3.rail.sessions"], EN["v3.rail.others"], EN["ui.explain"]]
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    assert wait_for(browser, f"document.querySelector('.v3-rail-others-l').textContent === {json.dumps(KO['v3.rail.others'])}", 5.0)
    after = browser.evaluate("[document.querySelector('.v3-rail-title').textContent, document.getElementById('v3-rail-tip-btn').getAttribute('aria-label')]")
    assert after == [KO["v3.rail.sessions"], KO["ui.explain"]]
    browser.evaluate("SalaI18n.setLang('en'); ''")


CONTRAST = """((pairs) => {
  const parse = (s) => { const m = /^rgba?\\(([\\d.]+),\\s*([\\d.]+),\\s*([\\d.]+)(?:,\\s*([\\d.]+))?\\)$/.exec(s) || /^color\\(srgb ([\\d.e-]+) ([\\d.e-]+) ([\\d.e-]+)(?: \\/ ([\\d.]+))?\\)$/.exec(s);
    if (!m) throw new Error('colour ' + s); const k = s.startsWith('color(') ? 1 : 1 / 255; return { c: [+m[1] * k, +m[2] * k, +m[3] * k], a: m[4] === undefined ? 1 : +m[4] }; };
  const lum = ({ c }) => c.map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)).reduce((s, x, i) => s + x * [0.2126, 0.7152, 0.0722][i], 0);
  return pairs.map(([fg, bg]) => { const f = parse(getComputedStyle(document.querySelector(fg)).color), b = parse(getComputedStyle(document.querySelector(bg)).backgroundColor);
    const [hi, lo] = [lum(f), lum(b)].sort((x, y) => y - x); return { fg, bg, ratio: (hi + 0.05) / (lo + 0.05), bgAlpha: b.a }; });
})"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_text_and_the_count_read_at_4_5_to_1_in_both_schemes_and_the_palettes_differ(served, browser, monkeypatch, size, scheme):
    rail_at(browser, served, monkeypatch, size, scheme, path="/v3/s/peer-1")
    if size == PHONE:
        open_drawer(browser)
    open_group(browser)
    press(browser, "#v3-rail-tip-btn")
    assert wait_for(browser, SHOWN + "(document.getElementById('v3-rail-tip'))", 5.0)
    pairs = [["#v3-rail .v3-rail-title", "#sidebar"], ["#v3-rail-list a:not([aria-current]) .v3-rail-name", "#sidebar"], ["#v3-rail-others .v3-rail-others-l", "#sidebar"],
             ["#v3-rail-others .v3-rail-n", "#sidebar"], ["#v3-rail > a .v3-rail-name", "#sidebar"], ["#v3-rail a[aria-current=page]", "#v3-rail a[aria-current=page]"],
             ["#v3-rail .v3-rail-count", "#v3-rail .v3-rail-count"], ["#v3-rail-tip", "#v3-rail-tip"], ["#v3-rail-who", "#v3-rail-who"], ["#v3-rail-tip-btn .v3-rail-q", "#sidebar"]]
    for r in browser.evaluate(f"{CONTRAST}({json.dumps(pairs)})"):
        assert r["bgAlpha"] == 1 and r["ratio"] >= 4.5, r
    palette = browser.evaluate("(() => { const s = getComputedStyle(document.documentElement); return ['--v3r-dot', '--v3r-count-bg', '--v3r-sel-bg', '--v3r-tip-bg'].map((k) => s.getPropertyValue(k).trim()); })()")
    assert all(palette), palette
    json_path = browser.evaluate("JSON.stringify(['--v3r-dot', '--v3r-count-bg', '--v3r-sel-bg', '--v3r-tip-bg'].map((k) => getComputedStyle(document.documentElement).getPropertyValue(k).trim()))")
    assert json.loads(json_path) == palette
    expect_dark = scheme == "dark"
    assert (palette[3] == "#f4f4f2") == expect_dark and (palette[0] == "#4cc38a") == expect_dark, (scheme, palette)


# ── the cost ─────────────────────────────────────────────────────────────────
FLEET60 = """(() => {
  const list = []; for (let i = 0; i < 60; i++) list.push({ pid: 1, sessionId: 's' + i, name: 'fleet-' + i, cwd: '/x', status: i %% 5 === 0 ? 'busy' : 'idle', tmux: 'x:@0.%%0', tmuxSession: 'fleet-' + i,
    paneId: '%%0', role: i %% 3 === 0 ? 'back' : 'front', ...(i %% 13 === 2 ? { surface: 'slack' } : {}), ...(i %% 10 === 4 ? { sleeping: 1700000000, pid: 0 } : {}), project: 'projects/demo' + (i %% 4), lane: 'subscription-1', unread_count: i %% 7 === 0 ? 2 : 0 });
  state.scopes = [{ key: 'example', title: 'example', groups: [{ key: 'projects/demo', title: 'demo', scope: 'example', sessions: list }] }];
  state.byName = new Map(list.map((s) => [s.name, s]));
  state.prefs.showAll = %s; state.prefs.v3Advanced = true; state.selected = 'fleet-3';   // fleet-3 is a background session: open, so the rail keeps it
  window.__asked = 0; const real = window.fetch.bind(window); window.fetch = (...a) => { window.__asked++; return real(...a); };
  const once = () => { const t0 = performance.now(); (%s)(); return performance.now() - t0; };
  once(); const times = []; for (let i = 0; i < 25; i++) times.push(once());
  times.sort((a, b) => a - b); return { median: times[12], asked: window.__asked, rows: document.querySelectorAll(%s).length, keys: [...document.querySelectorAll(%s)].map((r) => r.dataset.key || '') };
})()"""


def fleet_hidden(i: int, open_: str = "fleet-3") -> bool:
    """What the old list hides with its toggles at their defaults: a background session (every third), a Slack one, a sleeper; the open one stays."""
    return f"fleet-{i}" != open_ and (i % 3 == 0 or i % 13 == 2 or i % 10 == 4)


def test_the_rail_paints_sixty_sessions_without_the_hidden_ones_no_slower_than_the_old_sidebar_and_asks_for_nothing(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    new = browser.evaluate(FLEET60 % ("false", "() => SalaV3Rail.paint()", json.dumps("#v3-rail .v3-rail-row"), json.dumps("#v3-rail .v3-rail-row")))
    want = sorted(f"fleet-{i}" for i in range(60) if not fleet_hidden(i))
    assert "fleet-3" in want and "fleet-6" not in want and "fleet-4" not in want and "fleet-2" not in want
    assert sorted(new["keys"]) == want and new["asked"] == 0, (new["rows"], new["asked"], sorted(set(new["keys"]) ^ set(want)))
    rail_at(browser, served, monkeypatch, v3=False)
    old = browser.evaluate(FLEET60 % ("true", "renderSidebar", json.dumps("#session-list .sess"), json.dumps("#session-list .sess")))
    assert old["rows"] >= 50 and old["asked"] == 0, old
    print(f"rail paint of 60 sessions: median {new['median']:.2f} ms; the old sidebar's: {old['median']:.2f} ms")
    assert new["median"] <= old["median"] * 1.10 + 1.0, (new["median"], old["median"])


def rail_others(browser) -> list:
    return sorted(browser.evaluate("[...document.querySelectorAll('#v3-rail-list > a')].map((a) => a.dataset.key)"))


def test_a_background_a_slack_and_a_sleeping_session_are_not_in_the_rail_unless_open_and_show_all_does_not_change_it(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    hide = "state.byName.get('peer-6').role = 'back'; state.byName.get('peer-7').surface = 'slack'; state.byName.get('peer-9').sleeping = 1700000000;"
    gone = {"peer-6", "peer-7", "peer-9"}
    browser.evaluate(hide + " renderSidebar(); ''")
    assert rail_others(browser) == sorted(set(PEERS) - gone)
    assert browser.evaluate("document.querySelector('#v3-rail-others .v3-rail-n').textContent") == "6"
    browser.evaluate("savePrefs({ showAll: true, showSleeping: true }); renderSidebar(); ''")
    assert rail_others(browser) == sorted(set(PEERS) - gone), "Show all is not a rail control"
    for name in sorted(gone):                                       # each of them, open, is there (and marked)
        browser.evaluate(f"state.selected = {json.dumps(name)}; renderSidebar(); ''")
        assert rail_others(browser) == sorted(set(PEERS) - gone | {name}), name
        assert browser.evaluate("document.querySelector('#v3-rail a[aria-current=page]').dataset.key") == name
    browser.evaluate(f"state.selected = {json.dumps(NAME)}; renderSidebar(); ''")
    assert rail_others(browser) == sorted(set(PEERS) - gone)


def test_when_the_phone_drawer_closes_the_focus_goes_back_to_the_bars_button(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, PHONE)
    focus = "document.activeElement && document.activeElement.id"
    for how in ("escape", "scrim", "row", "back"):
        open_drawer(browser)
        if how == "escape":
            key(browser, "Escape", "Escape", 27)
        elif how == "scrim":
            press(browser, "#scrim")
        elif how == "row":
            press(browser, f"#v3-rail > a[data-key='{NAME}']")
        else:
            browser.evaluate("history.back(); ''")
        assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0), how
        assert wait_for(browser, f"{focus} === 'v3-rail-open'", 5.0), (how, browser.evaluate(focus))


def test_the_old_page_draws_its_own_list_and_has_no_rail(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, v3=False)
    got = browser.evaluate("""({ rail: document.getElementById('v3-rail'), open: document.getElementById('v3-rail-open'), attr: document.documentElement.hasAttribute('data-v3-advanced'),
      rows: document.querySelectorAll('#session-list .sess').length, groups: document.querySelectorAll('#session-list .group, #session-list .scope').length,
      views: ['side-new', 'side-ovw', 'side-unread'].map((i) => getComputedStyle(document.getElementById(i)).display !== 'none'), toggles: document.querySelectorAll('#sidebar .toggle').length })""")
    assert got["rail"] is None and got["open"] is None and got["attr"] is False and got["rows"] >= 9 and got["groups"] >= 1 and all(got["views"]) and got["toggles"] == 2, got
