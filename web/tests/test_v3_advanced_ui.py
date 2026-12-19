"""The /v3 page's advanced gate in a headless Chromium (the eleventh stage of the second page; test_v3_advanced.py holds what needs no browser).

What is held (390 x 844 and 1280 x 800 where a width matters, against the real server with api/chat answered by a stand-in; the fleet is the chat session and
nine others, as test_v3_rail_ui.py builds it):
  - Advanced off: the Chat / Terminal switch, the session's facts, the Shell button and its drawer, the Fleet tools group and the Pages row are not in the page
    (not found by a selector: absent is not hidden), and the Overview has no Agents, Schedules or Machines tab, no table and no schedules or machines panel; its tab
    bar holds the Usage analysis tab alone and the panel is drawn and opens first (390 and 1280 px), for the owner's account; for any other account the bar and the panel are absent too;
  - Advanced on: each of them is in the page, the Shell button inside the Fleet tools group, and the Overview has its four tabs and its table, opening on Agents;
  - a view only Advanced shows (Schedules, Machines, a lane's page) asked for with it off is replaced in place by the chat's or the Overview's address
    with no new history entry; with it on the fleet views open, the New session page and the side page among them (test_v3_new_session_list.py);
  - the menu's switch takes the pieces out and brings them back in place, with no reload, and the Shell button is the same node that went out; with a gated view
    open the switch off leaves it;
  - the fleet line on the Overview: one line over the table's place, "N sessions are waiting for you." or that none is, from the rows the Overview loaded; a
    language change words it again;
  - the Search page's request carries `scope=all` and the background agents' box on /v3, and neither at `/`;
  - `/` is the page it was: no gate, no fleet line, every piece in the page.
Not held here: the pieces' look in the menu (test_v3_menu_ui.py), the live fleet's pages over a real fleet. Names and texts are invented."""

from __future__ import annotations

import json

import pytest

from conftest import CHAT_READY, NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, api_chat
from helpers_v3_advanced_ui import overview_up
from helpers_v3_bar_ui import SIZES, open_at
from helpers_v3_menu_ui import open_menu
from helpers_v3_rail_ui import SESSIONS_STUB, add_peers, reap, save_advanced  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

PIECES = ["#menu-view .tabs", "#menu-session", "#v3-sec-fleet", "#v3-go-pages"]
FOUND = "(sels) => sels.filter((s) => document.querySelector(s))"

# api/overview with `window.__blocked` of its sessions needing input and no other (a stand-in over the answer the page reads)
OVERVIEW_STUB = """(() => {
  const real = window.fetch.bind(window);
  window.__blocked = %d;
  window.fetch = (u, o) => String(u) !== 'api/overview' ? real(u, o) : real(u, o).then((r) => r.json()).then((d) => {
    (d.sessions || []).forEach((s, i) => { s.status = i < window.__blocked ? 'needs input' : (s.status === 'needs input' ? 'idle' : s.status); });
    return new Response(JSON.stringify(d), { headers: { 'Content-Type': 'application/json' } });
  });
})()"""

SEARCH_STUB = """(() => {
  window.__searchCalls = [];
  const real = window.fetch.bind(window);
  window.fetch = (u, o) => { if (String(u).startsWith('api/search')) window.__searchCalls.push(String(u)); return real(u, o); };
})()"""


def found(browser, sels) -> list:
    return browser.evaluate(f"({FOUND})({json.dumps(sels)})")


def page_at(browser, served, monkeypatch, path, on, size=DESKTOP, ready=CHAT_READY, scripts=(), peers=True) -> None:
    """`path` in `size`, Advanced saved `on`, the chat session set and the fleet of nine peers beside it."""
    if peers:
        add_peers(served)
    save_advanced(served, on)
    open_at(browser, served, monkeypatch, path, size, "light", doc=api_chat(), scripts=[SESSIONS_STUB, *scripts], ready=ready)



# ── the pieces ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_with_advanced_off_the_fleet_pieces_are_not_in_the_page(served, browser, monkeypatch, size):
    page_at(browser, served, monkeypatch, "/v3/chat", False, size)   # Advanced off: the session's name is no address, its page is the chat
    assert found(browser, PIECES) == [], "absent is not in the document"
    assert browser.evaluate("document.getElementById('v3-go-pages') === null")
    assert browser.evaluate("!!document.getElementById('shell-btn') && !!document.getElementById('shell-drawer')"), "the Shell button and its drawer are not gated"
    assert browser.evaluate("[...document.querySelectorAll('#v3-screens a')].map((a) => a.id)") == ["v3-go-chat", "v3-go-overview"], "Chat and Overview are the daily rows"
    assert browser.evaluate("[...document.querySelectorAll('#v3-side-foot h3.menu-head')].map((h) => h.id).includes('v3-h-fleet')") is False


@pytest.mark.parametrize("size", SIZES)
def test_with_advanced_on_each_of_them_is_in_the_page_and_the_shell_button_stays_on_the_bar(served, browser, monkeypatch, size):
    page_at(browser, served, monkeypatch, f"/v3/s/{NAME}", True, size)
    assert found(browser, PIECES) == PIECES
    assert browser.evaluate("document.getElementById('shell-btn').parentElement.id") == "v3-bar-end"
    got = browser.evaluate("""({ links: [...document.querySelectorAll('#v3-sec-fleet a.v3-link')].map((a) => a.id + ' ' + a.textContent.trim() + ' ' + new URL(a.href).pathname),
      head: document.getElementById('v3-h-fleet').textContent, foot: document.getElementById('v3-sec-fleet').parentElement.id, after: document.getElementById('v3-sec-fleet').nextElementSibling.id })""")
    assert got["head"] == "Fleet tools" and got["foot"] == "v3-side-foot" and got["after"] == "v3-acc-row", got   # the group is the foot's first section, over the account row
    assert [x.split(" ")[0] for x in got["links"]] == ["v3-go-schedules", "v3-go-machines", "v3-go-usage"], got
    assert all(x.endswith(p) for x, p in zip(got["links"], ("/schedules", "/machines", "/usage"))), got


OVERVIEW_OFF_ABSENT = ["#ov-tab-sessions", "#ov-tab-schedules", "#ov-tab-machines", "#sc-reload", "#mc-reload", "#ov-agents", "#sp-table", "#ov-schedules", "#ov-machines"]
USAGE_PIECES = ["#overview-pane .ov-bar", "#ov-tab-usage", "#us-reload", "#ov-usage"]
# the Usage analysis panel is drawn: its tab selected, the pane on that tab, the panel in view and inside the page's width
USAGE_UP = """(() => {
  const p = document.getElementById('ov-usage'), t = document.getElementById('ov-tab-usage'), b = p && p.getBoundingClientRect();
  return !!p && !!t && document.getElementById('overview-pane').dataset.tab === 'usage' && t.getAttribute('aria-selected') === 'true' && p.getClientRects().length > 0
    && b.width > 0 && b.left >= 0 && b.right <= innerWidth + 1;
})()"""


@pytest.mark.parametrize("size", SIZES)
def test_the_overview_has_only_the_usage_analysis_with_advanced_off_and_all_four_tabs_with_it_on(served, browser, monkeypatch, size):
    page_at(browser, served, monkeypatch, "/v3/overview", False, size, ready="", scripts=[OVERVIEW_STUB % 0])
    overview_up(browser)
    assert wait_for(browser, USAGE_UP, 20.0), browser.evaluate("[location.href, document.getElementById('overview-pane').dataset.tab]")
    assert found(browser, OVERVIEW_OFF_ABSENT) == [], "Agents, Schedules and Machines are not in the page"
    assert found(browser, USAGE_PIECES) == USAGE_PIECES
    assert browser.evaluate("[...document.querySelectorAll('#overview-pane .ov-tab')].map((a) => a.id)") == ["ov-tab-usage"]
    assert browser.evaluate("document.getElementById('ov-n-agents') === null")
    assert browser.evaluate("document.querySelectorAll('#overview-pane .sp-head').length") > 0, "the Overview's cards and head stay"
    assert browser.evaluate("[...document.querySelectorAll('#v3-screens a')].map((a) => a.id)") == ["v3-go-chat", "v3-go-overview"], "no sidebar entry is added"
    assert browser.evaluate("document.getElementById('v3-sec-fleet') === null"), "the Fleet tools group stays Advanced's"
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "no sideways scroll"
    page_at(browser, served, monkeypatch, "/v3/overview", True, size, ready="", scripts=[OVERVIEW_STUB % 0], peers=False)
    overview_up(browser)
    assert wait_for(browser, "document.querySelectorAll('#sp-table tbody tr').length >= 1", 20.0)
    all_four = [*OVERVIEW_OFF_ABSENT, *USAGE_PIECES]
    assert found(browser, all_four) == all_four
    assert browser.evaluate("[...document.querySelectorAll('#overview-pane .ov-tab')].map((a) => a.id)") == ["ov-tab-sessions", "ov-tab-schedules", "ov-tab-machines", "ov-tab-usage"]
    assert browser.evaluate("document.getElementById('overview-pane').dataset.tab") == "sessions", "with Advanced on the Overview opens on Agents as before"


@pytest.mark.parametrize("size", SIZES)
def test_the_usage_address_opens_the_usage_analysis_with_advanced_off(served, browser, monkeypatch, size):
    page_at(browser, served, monkeypatch, "/v3/usage", False, size, ready="")
    assert wait_for(browser, f"location.pathname.endsWith('/usage') && document.body.classList.contains('overview-open') && {USAGE_UP}", 20.0), browser.evaluate("location.href")
    assert found(browser, OVERVIEW_OFF_ABSENT) == []
    assert browser.evaluate("history.length") <= 2, "the address was not rewritten"


def test_switching_advanced_off_on_the_agents_tab_lands_on_the_usage_analysis(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, "/v3/overview", True, ready="", scripts=[OVERVIEW_STUB % 0])
    overview_up(browser)
    assert wait_for(browser, "document.getElementById('overview-pane').dataset.tab === 'sessions' && !!document.getElementById('ov-agents')", 20.0)
    flip(browser)
    assert wait_for(browser, USAGE_UP, 20.0), browser.evaluate("document.getElementById('overview-pane').dataset.tab")
    assert found(browser, OVERVIEW_OFF_ABSENT) == []
    flip(browser)
    assert wait_for(browser, "!!document.getElementById('ov-tab-sessions') && !!document.getElementById('ov-agents')", 20.0)


def test_for_an_account_that_is_not_the_owner_the_overview_has_no_usage_analysis_and_its_address_closes(served, browser, monkeypatch):
    add_peers(served)
    save_advanced(served, False)   # saved as the owner, before the list is set: the prefs api answers 403 to any other account
    monkeypatch.setenv("SALA_OWNER_EMAILS", "owner@example.test")   # a list is set and this visit carries no identity on it: the usage api answers 403 for it
    open_at(browser, served, monkeypatch, "/v3/usage", DESKTOP, "light", doc=api_chat(), scripts=[SESSIONS_STUB], ready="")
    assert wait_for(browser, f"{LEFT} && document.documentElement.dataset.ui === 'v3'", 20.0), browser.evaluate("location.href")
    assert browser.evaluate("document.documentElement.dataset.owner") == "0"
    assert found(browser, [*OVERVIEW_OFF_ABSENT, *USAGE_PIECES]) == []


# ── the views ────────────────────────────────────────────────────────────────
GATED = ["/v3/schedules", "/v3/machines", "/v3/lane/api", "/v3/new", "/v3/side", "/v3/list"]
LEFT = "!/^\\/(schedules|machines|usage|lane|new|side|list)(\\/|$)/.test(location.pathname)"


@pytest.mark.parametrize("path", GATED)
def test_a_gated_view_asked_for_with_advanced_off_is_replaced_in_place_by_the_chat_or_the_overview(served, browser, monkeypatch, path):
    page_at(browser, served, monkeypatch, path, False, ready="")
    assert wait_for(browser, f"{LEFT} && document.documentElement.dataset.ui === 'v3'", 20.0), browser.evaluate("location.href")
    assert wait_for(browser, "document.body.classList.contains('overview-open') || document.getElementById('chat-pane').getClientRects().length > 0", 20.0)
    assert browser.evaluate("history.length") <= 2, "the address was rewritten in place: Back does not return to the closed view"
    # /list is redirected by the server, and the chat pane is in the markup before the page's scripts take the panels out, so the wait is for them to be gone
    assert wait_for(browser, "!document.querySelector('#ov-schedules, #ov-machines')", 20.0)


@pytest.mark.parametrize("path, pane", [("/v3/schedules", "#ov-schedules"), ("/v3/machines", "#ov-machines"), ("/v3/usage", "#ov-usage")])
def test_with_advanced_on_the_fleet_views_open(served, browser, monkeypatch, path, pane):
    page_at(browser, served, monkeypatch, path, True, ready="")
    assert wait_for(browser, f"location.pathname.endsWith({json.dumps(path.removeprefix(chr(47) + "v3"))}) && document.body.classList.contains('overview-open') && !!document.querySelector({json.dumps(pane)})", 20.0), browser.evaluate("location.href")
    assert browser.evaluate(f"document.querySelector({json.dumps(pane)}).isConnected")


# ── the switch ───────────────────────────────────────────────────────────────
def flip(browser) -> None:
    """The reader's press on the switch: the sidebar's lower part is reached first (the drawer opened on a phone; the switch shows the saved value), then it is pressed."""
    open_menu(browser)
    assert wait_for(browser, "document.getElementById('v3-advanced').checked === (state.prefs.v3Advanced === true)", 10.0)
    browser.evaluate("document.getElementById('v3-advanced').click(); ''")


def test_the_switch_takes_the_pieces_out_and_brings_the_same_nodes_back_with_no_reload(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, f"/v3/s/{NAME}", True)
    browser.evaluate("window.__same = true; window.__shell = document.getElementById('shell-btn'); window.__tabs = document.querySelector('#menu-view .tabs'); ''")
    flip(browser)
    assert wait_for(browser, f"({FOUND})({json.dumps(PIECES)}).length === 0", 10.0), found(browser, PIECES)
    flip(browser)
    assert wait_for(browser, f"({FOUND})({json.dumps(PIECES)}).length === {len(PIECES)}", 10.0), found(browser, PIECES)
    got = browser.evaluate("({ same: window.__same === true, shell: document.getElementById('shell-btn') === window.__shell, tabs: document.querySelector('#menu-view .tabs') === window.__tabs, row: document.getElementById('shell-btn').parentElement.id })")
    assert got == {"same": True, "shell": True, "tabs": True, "row": "v3-bar-end"}, got


def test_the_switch_off_with_a_fleet_view_open_leaves_it_in_place(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, "/v3/schedules", True, ready="")
    assert wait_for(browser, "location.pathname.endsWith('/schedules') && !!document.getElementById('ov-schedules')", 20.0)
    browser.evaluate("window.__same = true; ''")
    flip(browser)
    assert wait_for(browser, f"{LEFT}", 10.0), browser.evaluate("location.href")
    assert browser.evaluate("window.__same === true && document.getElementById('ov-schedules') === null && history.length <= 2")


def test_a_language_change_while_a_piece_is_out_words_it_when_it_comes_back(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, f"/v3/s/{NAME}", True)
    flip(browser)
    assert wait_for(browser, "document.getElementById('v3-sec-fleet') === null", 10.0)
    browser.evaluate("document.querySelector(\".side-lang [data-lang='ko']\").click(); ''")
    assert wait_for(browser, "document.documentElement.lang === 'ko'", 10.0)
    flip(browser)
    assert wait_for(browser, "!!document.getElementById('v3-h-fleet')", 10.0)
    assert browser.evaluate("document.getElementById('v3-h-fleet').textContent === SalaI18n.t('v3.adv.fleetTools') && SalaI18n.t('v3.adv.fleetTools') !== 'Fleet tools'")


def test_the_switch_off_with_the_terminal_tab_shown_returns_to_the_chat(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, f"/v3/s/{NAME}", True)
    browser.evaluate("document.querySelector('#menu-view .tab[data-tab=terminal]').click(); ''")
    assert wait_for(browser, "document.getElementById('terminal-pane').classList.contains('active')", 10.0)
    flip(browser)
    assert wait_for(browser, "document.querySelector('#menu-view .tabs') === null", 10.0)
    assert wait_for(browser, "document.getElementById('chat-pane').classList.contains('active') && !document.getElementById('terminal-pane').classList.contains('active')", 10.0), browser.evaluate(
        "[document.getElementById('chat-pane').className, document.getElementById('terminal-pane').className]")
    assert browser.evaluate("state.tab") == "chat"


def test_the_switch_off_with_the_shell_drawer_open_leaves_the_drawer_open(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, f"/v3/s/{NAME}", True)
    browser.evaluate("setShell(true, false); ''")
    assert wait_for(browser, "document.body.classList.contains('shell-open') && shell.open === true", 10.0)
    flip(browser)
    assert wait_for(browser, "document.getElementById('v3-sec-fleet') === null", 10.0)
    assert browser.evaluate("!!document.getElementById('shell-drawer') && document.body.classList.contains('shell-open') && shell.open === true"), browser.evaluate("[document.body.className, shell.open]")


# ── the fleet line ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("n, text", [(0, "No session is waiting for you."), (1, "1 session is waiting for you."), (3, "3 sessions are waiting for you.")])
def test_the_fleet_line_says_how_many_sessions_wait_from_the_rows_the_overview_loaded_and_follows_the_language(served, browser, monkeypatch, n, text):
    page_at(browser, served, monkeypatch, "/v3/overview", False, ready="", scripts=[OVERVIEW_STUB % n])
    overview_up(browser)
    assert wait_for(browser, f"document.getElementById('v3-fleet').textContent === {json.dumps(text)}", 10.0), browser.evaluate("document.getElementById('v3-fleet').textContent")
    assert browser.evaluate("document.getElementById('v3-fleet').getAttribute('role')") == "status"
    browser.evaluate("document.querySelector(\".side-lang [data-lang='ko']\").click(); ''")
    key = "v3.fleet.blocked" if n else "v3.fleet.normal"
    assert wait_for(browser, f"document.documentElement.lang === 'ko' && document.getElementById('v3-fleet').textContent === SalaI18n.t({json.dumps(key)}, {{ n: {n} }})", 10.0)
    assert browser.evaluate("document.getElementById('v3-fleet').textContent") != text


def test_the_daily_overview_draws_the_fleet_line_and_the_count_with_the_agents_panel_out_of_the_page(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, "/v3/overview", False, ready="", scripts=[OVERVIEW_STUB % 2])
    overview_up(browser)
    assert browser.evaluate("document.getElementById('ov-agents') === null && document.getElementById('sp-note') === null")
    assert wait_for(browser, "document.getElementById('sp-count').textContent.trim() !== '' && document.getElementById('v3-fleet').textContent === '2 sessions are waiting for you.'", 15.0), browser.evaluate(
        "[document.getElementById('sp-count').textContent, document.getElementById('v3-fleet').textContent]")


# ── the Search page ──────────────────────────────────────────────────────────
def test_the_search_request_from_v3_carries_the_scope_and_the_background_box(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, "/v3/search?q=needle", False, ready="", scripts=[SEARCH_STUB])
    assert wait_for(browser, "window.__searchCalls.length >= 1", 20.0)
    url = browser.evaluate("window.__searchCalls[0]")
    assert "scope=all" in url and "back=1" in url and "front=1" in url and "sub=0" in url, url
    assert browser.evaluate("document.getElementById('se-back').checked") is True


# -- the owner's accounts only (owner.py) ---------------------------------------------------
def test_for_an_account_that_is_not_the_owner_the_switch_and_the_fleet_tools_are_not_in_the_page(served, browser, monkeypatch):
    save_advanced(served, True)   # the saved setting is on (the owner's own, saved before the list is set): the page must still not show it
    monkeypatch.setenv("SALA_OWNER_EMAILS", "owner@example.test")   # a list is set and this visit carries no identity on it
    open_at(browser, served, monkeypatch, "/v3/chat", DESKTOP, "light", doc=api_chat(), scripts=[SESSIONS_STUB], ready=CHAT_READY)
    assert browser.evaluate("document.documentElement.dataset.owner") == "0"
    assert browser.evaluate("[document.getElementById('v3-advanced'), document.getElementById('v3-sec-advanced'), document.getElementById('v3-sec-fleet')].every((n) => n === null)")
    assert found(browser, PIECES) == []
    assert browser.evaluate("document.documentElement.hasAttribute('data-v3-advanced')") is False


def test_for_the_owner_the_switch_and_the_fleet_tools_are_in_the_page(served, browser, monkeypatch):
    page_at(browser, served, monkeypatch, f"/v3/s/{NAME}", True)   # no list set: a single-user install, every request is the owner's
    assert browser.evaluate("document.documentElement.dataset.owner === undefined")
    assert browser.evaluate("!!document.getElementById('v3-advanced') && !!document.getElementById('v3-sec-fleet')")
