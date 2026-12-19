"""The /v3 page's sidebar in a headless Chromium (skipped when none is installed; GitHub CI runs it). The model under node, the files and the sheet's scope
are test_v3_rail.py. All names are invented.

The world: the chat session (the front agent, shown as "Ada") and nine other sessions, three of them at work, in the real server's session list; the
list's answer for the front agent carries a count of 4 unread replies (a stand-in over api/sessions: the count is what unread.py would send). Each
check is held at 390 x 844 and 1280 x 800 where it has a width, in the light and the dark scheme:
  - the sidebar lists no session: the head, the Screens, the search box and the lower part, and no link to a session;
  - the search box is one field as wide as the Screens' entries, its magnifier where their icons are and its words where their words are, with at least
    12 px above and below (a short window too); its edge reads at 3:1 on the sidebar and on its own ground, its placeholder at 4.5:1; a keyboard in it
    draws a ring;
  - the front agent's count of unread replies is on the Chat entry (Advanced) while another view is open, and nowhere while the front agent is open,
    with Advanced off, or on the folded icon rail;
  - the Overview's Agents table is the way to another session, on a phone too; the bar and the line over its replies name it, and Chat brings the daily
    look back;
  - Advanced off: the sidebar is there (docked on a desktop, the drawer on a phone), and the switch in it brings what Advanced gates and takes it away
    again, in place, twice;
  - a wide window: the sidebar is docked, 240 to 300 px wide, and the thread keeps at least 640 px;
  - a phone: the sidebar is a drawer opened by a button in the bar row; it closes on an entry, Escape, the scrim and Back, and the focus goes back to
    the button.
Not held here: the installed app's drawer gesture."""

from __future__ import annotations

import json

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from test_i18n import EN, KO
from helpers_v3_bar_ui import SCHEMES, SIZES, key
from helpers_v3_menu_ui import ctrl_k
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import CONTRAST, SHOWN, UNREAD, open_account_pop, open_drawer, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)


SAVED = "document.documentElement.hasAttribute('data-v3-advanced')"
COUNT = "document.getElementById('v3-chat-unread')"


def thread_has(browser, text: str) -> bool:
    return wait_for(browser, f"document.getElementById('chat').textContent.includes({json.dumps(text)})", 20.0)


def go_to(browser, size, name: str) -> None:
    """A tap on Chat or Overview: the bar's tab on a phone (the drawer has no such row), the sidebar's entry on a desktop."""
    press(browser, f"#v3-tab-{name}" if size == PHONE else f"#v3-go-{name}")


def count(browser):
    """What the Chat entry's count shows: {text, label}, or None when none is drawn."""
    return browser.evaluate(f"(() => {{ const c = {COUNT}; return {SHOWN}(c) ? {{ text: c.textContent, label: c.getAttribute('aria-label') }} : null; }})()")


# ── no list ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_the_sidebar_lists_no_session(served, browser, monkeypatch, size):
    rail_at(browser, served, monkeypatch, size)
    if size == PHONE:
        open_drawer(browser)
    got = browser.evaluate(f"""({{
      blocks: [...document.getElementById('sidebar').children].filter({SHOWN}).map((e) => e.id || e.className.split(' ')[0]),
      entries: [...document.querySelectorAll('#v3-screens .v3-nav')].filter({SHOWN}).map((e) => e.id),
      sessionLinks: [...document.querySelectorAll('#sidebar a[href]')].filter({SHOWN}).filter((a) => /(^|\\/)s\\/[^/]+$/.test(a.getAttribute('href'))).length,
      old: document.querySelectorAll('#session-list *').length,
      text: document.getElementById('sidebar').innerText }})""")
    # the groups and the search box scroll as one block between the head and the foot; a phone's drawer has the On it row's nav (v3-waits) between the groups and the search box
    assert got["blocks"] == ["side-head", "v3-side-scroll", "v3-side-foot"], got
    inner = browser.evaluate(f"[...document.getElementById('v3-side-scroll').children].filter({SHOWN}).map((e) => e.id)")
    assert inner == ["v3-screens"] + (["v3-waits"] if size == PHONE else []) + ["v3-sec-search"], inner
    assert got["entries"] == ["v3-go-overview", "v3-go-chat", "v3-go-schedules", "v3-go-machines", "v3-go-usage"], got
    if size == PHONE:   # the bar keeps Chat and Overview too: the drawer holds the whole menu
        assert browser.evaluate(f"[...document.querySelectorAll('#v3-tabs .v3-tab')].filter({SHOWN}).map((e) => e.id)") == ["v3-tab-chat", "v3-tab-overview"], "the bar holds Chat and Overview"
    assert got["sessionLinks"] == 0 and got["old"] == 0 and "peer-" not in got["text"] and "Ada" not in got["text"], got


# ── the search box ───────────────────────────────────────────────────────────
FIELD = r"""(() => {
  const q = (s) => document.querySelector(s), box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, h: r.height }; };
  const shown = (e) => e.getClientRects().length > 0;
  const rgb = (s) => { const m = /^rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)$/.exec(s); if (!m || (m[4] !== undefined && +m[4] !== 1)) throw new Error('colour ' + s); return [1, 2, 3].map((i) => m[i] / 255); };
  const lum = (s) => rgb(s).map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)).reduce((t, x, i) => t + x * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
  const field = q('#v3-sec-search .v3-search'), input = q('#side-q'), style = getComputedStyle(field), ground = style.backgroundColor, side = getComputedStyle(q('#sidebar')).backgroundColor;
  // on a phone Chat and Overview are the tab bar's: the drawer's entries are Pages (Advanced) or none; with none the field is measured against the entries' column (8 px in from the sidebar's left, 9 from its right, as Pages is) and the head
  const entries = [...document.querySelectorAll('#v3-screens .v3-nav')].filter(shown), word = document.createRange(), lead = entries[0], lead_ic = lead && lead.querySelector('.v3-ic'), lead_lbl = lead && lead.querySelector('.v3-lbl'), sb = box(q('#sidebar'));
  if (lead_lbl) word.selectNodeContents(lead_lbl);
  const prev = entries.length ? box(entries[entries.length - 1]).b : box(q('#sidebar .side-head')).b;
  return {
    field: box(field), first: lead ? box(lead) : { l: sb.l + 8, r: sb.r - 9 }, above: box(field).t - prev, below: box(q('#v3-side-foot')).t - box(field).b,
    icon: box(q('#side-search svg')), entryIcon: lead_ic ? box(lead_ic) : null, textLeft: box(input).l, wordLeft: lead_lbl ? word.getBoundingClientRect().left : null,
    tip: box(q('#v3-sec-search .v3-tip-btn')), borderWidth: parseFloat(style.borderTopWidth),
    edgeOnSidebar: ratio(style.borderTopColor, side), edgeOnGround: ratio(style.borderTopColor, ground),
    placeholder: ratio(getComputedStyle(input, '::placeholder').color, ground), words: input.getAttribute('placeholder'),
    overflow: document.documentElement.scrollWidth - innerWidth,
  };
})()"""


@pytest.mark.parametrize("on", [True, False], ids=["advanced", "everyday"])
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_search_box_is_as_wide_as_the_entries_reads_in_both_schemes_and_has_room_above_and_below(served, browser, monkeypatch, size, scheme, on):
    rail_at(browser, served, monkeypatch, size, scheme, on=on)
    if size == PHONE:
        open_drawer(browser)
    m = browser.evaluate(FIELD)
    assert m["field"]["l"] == pytest.approx(m["first"]["l"], abs=0.6) and m["field"]["r"] == pytest.approx(m["first"]["r"], abs=0.6), m
    assert m["field"]["h"] == pytest.approx(44, abs=0.6), m
    if m["entryIcon"]:   # a phone with Advanced off has no entry in the drawer above the box to line up with
        assert m["icon"]["l"] == pytest.approx(m["entryIcon"]["l"], abs=0.6) and m["icon"]["r"] == pytest.approx(m["entryIcon"]["r"], abs=0.6), m
        assert m["textLeft"] == pytest.approx(m["wordLeft"], abs=1.0), m
    assert m["field"]["l"] < m["tip"]["l"] and m["tip"]["r"] <= m["field"]["r"] + 0.5, ("the (?) is inside the field", m)
    assert m["above"] >= 11.5 and m["below"] >= 11.5, m
    assert m["borderWidth"] >= 1 and m["edgeOnSidebar"] >= 3 and m["edgeOnGround"] >= 3, m
    assert m["words"] == EN["common.search"] and m["placeholder"] >= 4.5, m
    assert m["overflow"] <= 0, m


def test_in_a_short_window_the_search_box_keeps_its_room_and_the_lower_part_scrolls(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 400, "deviceScaleFactor": 1, "mobile": False})
    assert wait_for(browser, "innerHeight === 400 && document.getElementById('sidebar').getBoundingClientRect().height <= 400.5", 10.0), browser.evaluate("[innerHeight, document.getElementById('sidebar').getBoundingClientRect().height]")
    # the groups and the search box scroll as one block above the foot: at the end of that scroll the box has its 12 px above the foot (and 12 under the last entry, wherever it is scrolled)
    browser.evaluate("document.getElementById('v3-side-scroll').scrollTop = document.getElementById('v3-side-scroll').scrollHeight")
    m = browser.evaluate(FIELD)
    assert m["below"] == pytest.approx(12, abs=0.6) and m["above"] == pytest.approx(12, abs=0.6) and m["field"]["h"] == pytest.approx(44, abs=0.6), m
    assert browser.evaluate("(() => { const m = document.getElementById('v3-side-scroll'), f = document.getElementById('v3-side-foot'); return m.scrollHeight > m.clientHeight && f.getBoundingClientRect().bottom <= innerHeight + 0.5 && f.scrollHeight <= f.clientHeight + 1; })()"), 'the groups scroll, the foot keeps its room'


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_keyboard_in_the_search_box_draws_a_ring_around_the_whole_field(served, browser, monkeypatch, scheme):
    rail_at(browser, served, monkeypatch, DESKTOP, scheme)
    ring = "(() => { const s = getComputedStyle(document.querySelector('#v3-sec-search .v3-search')); return [s.outlineStyle, parseFloat(s.outlineWidth)]; })()"
    assert browser.evaluate(ring)[0] == "none"
    ctrl_k(browser)
    assert wait_for(browser, "document.activeElement && document.activeElement.id === 'side-q'", 5.0)
    got = browser.evaluate(ring)
    assert got[0] == "solid" and got[1] >= 2, got


# ── the unread count ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_the_chat_entry_counts_the_front_agents_unread_replies_while_another_view_is_open(served, browser, monkeypatch, size):
    rail_at(browser, served, monkeypatch, size, path="/v3/s/peer-1")
    if size == PHONE:   # the count is on the bar's Chat tab (the drawer has no Chat row); its name carries the count, the chip is aria-hidden
        got = browser.evaluate(f"(() => {{ const c = document.getElementById('v3-tab-unread'), t = document.getElementById('v3-tab-chat'); return {{ shown: {SHOWN}(c), text: c.textContent, hidden: c.getAttribute('aria-hidden'), label: t.getAttribute('aria-label'), in: c.closest('a') === t }}; }})()")
        assert got == {"shown": True, "text": str(UNREAD), "hidden": "true", "label": f"Chat, {UNREAD} unread replies", "in": True}, got
        inside = browser.evaluate("(() => { const c = document.getElementById('v3-tab-unread').getBoundingClientRect(), a = document.getElementById('v3-tab-chat').getBoundingClientRect(); return c.right <= a.right && c.left > a.left + a.width / 2 - 1; })()")
        assert inside, "over the icon's upper right, inside the tab"
        press(browser, "#v3-tab-chat")
        assert wait_for(browser, f"state.selected === {json.dumps(NAME)} && !{SHOWN}(document.getElementById('v3-tab-unread'))", 10.0), "the front agent is open: read, no count"
        assert browser.evaluate("document.getElementById('v3-tab-chat').hasAttribute('aria-label')") is False
        return
    assert count(browser) == {"text": str(UNREAD), "label": f"{UNREAD} unread replies"}
    assert browser.evaluate(f"{COUNT}.closest('a').id") == "v3-go-chat"
    assert browser.evaluate("document.getElementById('v3-go-chat').getAttribute('aria-describedby')") == "v3-chat-unread"
    inside = browser.evaluate(f"(() => {{ const c = {COUNT}.getBoundingClientRect(), a = document.getElementById('v3-go-chat').getBoundingClientRect(); return c.right <= a.right && c.left > a.left + a.width / 2; }})()")
    assert inside, "at the entry's right end"
    press(browser, "#v3-go-chat")
    assert wait_for(browser, f"state.selected === {json.dumps(NAME)} && !{SHOWN}({COUNT})", 10.0), "the front agent is open: read, no count"
    assert browser.evaluate("document.getElementById('v3-go-chat').hasAttribute('aria-describedby')") is False


def set_unread(browser, n: int):
    """The front agent's unread count set in the page's own list and the sidebar painted again; what the Chat entry's count shows."""
    browser.evaluate("(() => { const s = state.byName.get(%s); s.unread_count = %d; s.unread = %s; renderSidebar(); })(); ''" % (json.dumps(NAME), n, "true" if n else "false"))
    return count(browser)


def test_the_count_reads_9_plus_above_nine_and_the_number_at_nine_or_fewer_and_the_label_says_the_real_number(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, path="/v3/s/peer-1")
    for n, text in [(1, "1"), (9, "9"), (10, "9+"), (12, "9+")]:
        assert set_unread(browser, n) == {"text": text, "label": f"{n} unread repl" + ("y" if n == 1 else "ies")}, n
    assert set_unread(browser, 0) is None, "no unread, no count"


def test_the_folded_icon_rail_draws_no_count_and_its_icons_stay_in_place(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, path="/v3/s/peer-1")
    assert count(browser)
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "document.documentElement.getAttribute('data-v3-side') === 'folded'", 5.0)
    assert count(browser) is None
    assert browser.evaluate("document.querySelector('#v3-go-chat .v3-ic').getBoundingClientRect().left") == pytest.approx(20, abs=0.6)


# ── another session ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_the_overview_is_the_way_to_another_session_and_chat_brings_the_daily_look_back(served, browser, monkeypatch, size):
    rail_at(browser, served, monkeypatch, size)
    go_to(browser, size, "overview")
    link = "document.querySelector('#overview-pane #sp-table a[href$=\"s/peer-1\"]')"
    assert wait_for(browser, f"!!{link}", 20.0), browser.evaluate("[location.href, document.body.className]")
    assert browser.evaluate(f"!!document.querySelector('#overview-pane #sp-table a[href$=\"s/{NAME}\"]')"), "the front agent's session is listed too"
    browser.evaluate(f"{link}.click(); ''")
    assert wait_for(browser, "location.pathname.endsWith('/s/peer-1') && state.selected === 'peer-1'", 10.0), browser.evaluate("location.pathname")
    assert thread_has(browser, "I am peer-1")
    assert wait_for(browser, "[...document.querySelectorAll('#chat .v3-who .v3-name')].map((n) => n.textContent).join() === 'peer-1'", 10.0), browser.evaluate("document.getElementById('chat').innerHTML")
    assert browser.evaluate("document.getElementById('v3-bar').contains(document.getElementById('v3-rail-who')) && document.getElementById('v3-rail-who').textContent") == "peer-1"
    assert browser.evaluate("document.documentElement.hasAttribute('data-advanced')")
    go_to(browser, size, "chat")
    assert wait_for(browser, f"location.pathname.endsWith('/chat') && state.selected === {json.dumps(NAME)}", 10.0)
    assert wait_for(browser, "!document.documentElement.hasAttribute('data-advanced') && document.getElementById('v3-rail-who').hidden", 5.0)


def test_a_busy_session_shows_the_spinner(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch)
    browser.evaluate("go('#s=peer-2'); ''")
    assert thread_has(browser, "hello from peer-2")
    assert wait_for(browser, "document.getElementById('v3-work') !== null", 15.0), browser.evaluate("document.getElementById('top-status').innerHTML")


# ── Advanced off ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_with_advanced_off_the_sidebar_is_there_with_no_count_and_no_schedules(served, browser, monkeypatch, size):
    rail_at(browser, served, monkeypatch, size, on=False)
    assert browser.evaluate(SAVED) is False
    got = browser.evaluate("""({
      sidebar: getComputedStyle(document.getElementById('sidebar')).display, scrim: getComputedStyle(document.getElementById('scrim')).display,
      button: getComputedStyle(document.getElementById('v3-rail-open')).display, pages: document.getElementById('v3-go-schedules') !== null,
      stops: [...document.querySelectorAll('#sidebar a, #sidebar button, #sidebar input, #sidebar [tabindex]')].filter(%s).length,
      main: document.getElementById('main').getBoundingClientRect().left, overflow: document.documentElement.scrollWidth - innerWidth })""" % SHOWN)
    assert got["pages"] is False and got["overflow"] == 0 and got["scrim"] == "none" and got["sidebar"] != "none", got
    if size == DESKTOP:
        assert got["button"] == "none" and got["main"] == 260 and got["stops"] > 0, got   # docked: the page starts where the sidebar ends, its entries take a tab stop
    else:
        assert got["button"] != "none" and got["main"] == 0 and got["stops"] == 0, got   # a phone: the drawer's button is drawn, the shut drawer takes no tab stop
        open_drawer(browser)
        assert not browser.evaluate(f"{SHOWN}(document.getElementById('v3-tab-unread'))"), "no count on the bar's Chat tab either"
    assert count(browser) is None


PEER_1_ID = "6d1f3b0a-4c2e-4a8d-9e57-0b3c5a7d9e11"


def register_peer_1(served) -> None:
    """The registry's row for peer-1: outside Advanced a session's page is its id (a name is a redirect), and with another session than the front agent open the
    Chat entry has the count."""
    path = served["settings"].sala_state_dir / "sessions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = json.loads(path.read_text()) if path.exists() else {"schema": 1, "sessions": {}}
    doc["sessions"][PEER_1_ID] = {"id": PEER_1_ID, "name": "peer-1", "aliases": [], "project": "projects/demo", "role": "back", "state": "live",
                                  "created": "2026-01-03T00:00:00Z", "retired_at": None, "transcripts": [{"id": "bbbbbbbb-0000-4000-8000-000000000001", "why": "add"}]}
    path.write_text(json.dumps(doc))


def test_the_switch_in_the_sidebar_brings_the_count_and_takes_it_away_in_place_twice(served, browser, monkeypatch):
    register_peer_1(served)
    rail_at(browser, served, monkeypatch, path=f"/v3/s/{PEER_1_ID}", on=False)
    open_account_pop(browser)
    assert browser.evaluate(f"{SHOWN}(document.getElementById('v3-advanced'))"), "the switch is in the account popup the docked sidebar's foot opens"
    for _ in range(2):
        press(browser, "#v3-advanced")
        assert wait_for(browser, f"{SAVED} && {SHOWN}({COUNT}) && {SHOWN}(document.getElementById('v3-go-schedules'))", 10.0), browser.evaluate(SAVED)
        press(browser, "#v3-advanced")
        assert wait_for(browser, f"!{SAVED} && !{SHOWN}({COUNT}) && !{SHOWN}(document.getElementById('v3-go-schedules'))", 10.0)
    assert browser.evaluate("location.pathname").endswith(f"/s/{PEER_1_ID}"), "no reload, no navigation"


# ── where it sits ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("scheme", SCHEMES)
def test_on_a_wide_window_the_sidebar_is_docked_240_to_300_px_and_the_thread_keeps_640(served, browser, monkeypatch, scheme):
    rail_at(browser, served, monkeypatch, DESKTOP, scheme)
    m = browser.evaluate("""(() => { const b = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return { l: r.left, r: r.right, w: r.width }; };
      return { side: b('#sidebar'), pane: b('#chat-pane'), main: b('#main'), overflow: document.documentElement.scrollWidth - innerWidth,
        fixed: getComputedStyle(document.getElementById('sidebar')).position }; })()""")
    assert m["side"]["l"] == 0 and 240 <= m["side"]["w"] <= 300 and m["fixed"] == "static", m
    assert m["pane"]["w"] >= 640 and m["side"]["r"] <= m["main"]["l"] + 1 and m["overflow"] <= 0, m
    assert not browser.evaluate(SHOWN + "(document.getElementById('v3-rail-open'))"), "a docked sidebar has no button to open"


def test_when_the_phone_drawer_closes_the_focus_goes_back_to_the_bars_button(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, PHONE)
    focus = "document.activeElement && document.activeElement.id"
    for how in ("escape", "scrim", "entry", "back"):
        open_drawer(browser)
        if how == "escape":
            key(browser, "Escape", "Escape", 27)
        elif how == "scrim":
            press(browser, "#scrim")
        elif how == "entry":
            press(browser, "#v3-wordmark")   # the sidebar's wordmark goes to the chat and closes the drawer (Chat itself is the bar's tab)
        else:
            browser.evaluate("history.back(); ''")
        assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0), how
        assert wait_for(browser, f"{focus} === 'v3-rail-open'", 5.0), (how, browser.evaluate(focus))
    assert browser.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


# ── words and colours ────────────────────────────────────────────────────────
def test_the_words_follow_the_language_in_place(served, browser, monkeypatch):
    rail_at(browser, served, monkeypatch, path="/v3/s/peer-1")
    words = "[document.getElementById('v3-rail-open').getAttribute('aria-label'), document.getElementById('side-q').getAttribute('placeholder')]"
    assert browser.evaluate(words) == [EN["v3.rail.open"], EN["common.search"]]
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    assert wait_for(browser, f"document.getElementById('side-q').getAttribute('placeholder') === {json.dumps(KO['common.search'])}", 5.0)
    assert browser.evaluate(words) == [KO["v3.rail.open"], KO["common.search"]]
    assert count(browser)["label"] != f"{UNREAD} unread replies"
    browser.evaluate("SalaI18n.setLang('en'); ''")


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_count_and_the_bars_label_read_at_4_5_to_1_in_both_schemes(served, browser, monkeypatch, size, scheme):
    rail_at(browser, served, monkeypatch, size, scheme, path="/v3/s/peer-1")
    if size == PHONE:   # the count is the bar's Chat tab's
        pairs = [["#v3-tab-unread", "#v3-tab-unread"], ["#v3-rail-who", "#v3-rail-who"]]
    else:
        pairs = [["#v3-chat-unread", "#v3-chat-unread"], ["#v3-rail-who", "#v3-rail-who"]]
    for r in browser.evaluate(f"{CONTRAST}({json.dumps(pairs)})"):
        assert r["bgAlpha"] == 1 and r["ratio"] >= 4.5, r
