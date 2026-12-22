"""The Agents list in a browser: the Surface column, the "Group by" buttons, the heading rows that fold, and the choice that is saved.

The page runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else the tests are skipped; CI runs them. The page's own
fetch of api/overview is replaced before it loads (as test_table_width.py does) by fixed rows, and api/prefs is a stand-in that keeps what the page
PUTs (window.__puts) and answers the saved choice a test gives it, so nothing is written and a test never sees another's choice.

Held here: no Project column and the project as the name's tooltip ("unregistered" for a row with no project); Surface is "sala" or "slack" for a front
agent and a dash for a back agent and a row with no role, slack in the accent colour; the plain list is the default; each button groups in its order with
the rows' counts, a lit button clicked again is the plain list; a heading is a button that says aria-expanded and folds its rows, the fold is saved; the
header's sort works inside each group; a saved grouping and its folds are drawn on load; the lane groups follow the lane cards' order; on a phone the
rows are cards, the headings are full-width and at least 40px high, and so are the group buttons; at every width each part of a row is a link to its
session, so a middle-click away from the name opens it in a new tab. All names are invented.
"""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_search_ui import page_targets
from helpers_agents_groups_ui import open_agents, puts, row, ROWS  # noqa: F401 (row used only as fixtures)


# what the table shows now: for each tbody a heading (its words, its aria-expanded) and the names of the rows under it
SHOWN = """[...document.querySelectorAll('#sp-table tbody')].map((tb) => {
  const g = tb.querySelector('.ag-gh');
  return { head: g ? g.querySelector('.ag-gname').textContent : null, n: g ? g.querySelector('.ag-gn').textContent : null, open: g ? g.getAttribute('aria-expanded') : null,
           names: [...tb.querySelectorAll('tr:not(.ag-g) td:first-child a')].map((a) => a.textContent) };
})"""
PRESSED = "[...document.querySelectorAll('#ag-bar [data-by]')].map((b) => b.dataset.by + ':' + b.getAttribute('aria-pressed'))"


def click(browser, sel: str) -> None:
    assert browser.evaluate(f"(() => {{ const n = document.querySelector({json.dumps(sel)}); if (!n) return false; n.click(); return true; }})()"), sel


def test_the_list_is_plain_by_default_with_a_surface_column_and_the_project_in_the_names_tooltip(served, advanced, browser):
    open_agents(browser, served)
    assert browser.evaluate("[...document.querySelectorAll('#sp-table th')].map((th) => th.dataset.key)") == ["name", "role", "surface", "status", "model", "effort", "lane", "board"]
    assert browser.evaluate("document.querySelectorAll('#sp-table .ag-g').length") == 0 and len(browser.evaluate(SHOWN)) == 1
    assert browser.evaluate(PRESSED) == ["status:false", "lane:false", "role:false", "project:false"]
    cells = browser.evaluate("""Object.fromEntries([...document.querySelectorAll('#sp-table tbody tr')].map((tr) => { const c = tr.children;
      return [c[0].textContent, { role: c[1].textContent, surface: c[2].textContent, cls: c[2].firstElementChild.className, color: getComputedStyle(c[2].firstElementChild).color,
                                  dash: c[2].classList.contains('ag-dash'), tip: c[0].querySelector('a').title }]; }))""")
    assert [cells[n]["role"] for n in ("example-alpha-main", "example-alpha-engineer")] == ["front", "back"]
    assert cells["example-alpha-main"]["surface"] == "sala" and cells["example-alpha-slack"]["surface"] == "slack"   # an absent surface is sala
    assert cells["example-alpha-engineer"]["surface"] == "–" and cells["example-alpha-engineer"]["dash"]       # a back agent: a dash
    assert cells["scratch-20261125-amber"]["surface"] == "–" and cells["scratch-20261125-amber"]["role"] == "none"   # no role: a dash
    accent = browser.evaluate("(() => { const s = document.createElement('span'); s.style.color = getComputedStyle(document.documentElement).getPropertyValue('--accent'); document.body.append(s); const c = getComputedStyle(s).color; s.remove(); return c; })()")
    assert cells["example-alpha-slack"]["color"] == accent != cells["example-alpha-main"]["color"], (cells["example-alpha-slack"], accent)
    # an icon before the word, 16px by 16, once it has loaded: sala's own (a 192px file shown small) and the Slack logo; a dash row has none
    assert wait_for(browser, "[...document.querySelectorAll('#sp-table td:nth-child(3) img')].every((i) => i.complete)")
    icons = browser.evaluate("[...document.querySelectorAll('#sp-table td:nth-child(3) img')].map((i) => [i.alt, i.clientWidth, i.clientHeight, new URL(i.src).pathname.split('/').pop(), i.naturalWidth])")
    assert sorted(i[3] for i in icons) == ["icon-192.png"] * 3 + ["slack-logo.svg"] and all(i[:3] == ["", 16, 16] for i in icons), icons   # the three sala rows, the one slack row
    assert all(i[4] == 192 for i in icons if i[3] == "icon-192.png"), icons
    # the name's tooltip: the whole name, then the project on a second line (scope/project; no project: the word unregistered)
    assert cells["example-alpha-main"]["tip"] == "example-alpha-main\nexample/alpha" and cells["example-beta-main"]["tip"] == "example-beta-main\nexample/beta"
    assert cells["scratch-20261125-amber"]["tip"] == "scratch-20261125-amber\nunregistered"


def test_each_button_groups_in_its_order_with_counts_and_a_lit_one_clicked_again_is_the_plain_list(served, advanced, browser):
    open_agents(browser, served)
    click(browser, "#ag-bar [data-by=status]")
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 5")
    assert browser.evaluate(PRESSED) == ["status:true", "lane:false", "role:false", "project:false"]
    shown = browser.evaluate(SHOWN)
    assert [(g["head"], g["n"]) for g in shown] == [("needs input", "1"), ("working", "1"), ("shell", "1"), ("idle", "3"), ("sleeping", "1")]   # empty groups are left out
    assert shown[3]["names"] == ["example-alpha-main", "example-alpha-engineer", "scratch-20261125-amber"] and all(g["open"] == "true" for g in shown)
    assert wait_for(browser, "window.__puts.length && window.__puts[window.__puts.length - 1].agentsGroup === 'status'"), puts(browser)
    click(browser, "#ag-bar [data-by=role]")
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 3")
    assert [(g["head"], g["n"]) for g in browser.evaluate(SHOWN)] == [("front agent", "4"), ("background agent", "2"), ("no role", "1")]
    assert browser.evaluate(PRESSED) == ["status:false", "lane:false", "role:true", "project:false"]
    click(browser, "#ag-bar [data-by=lane]")
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 3")
    lanes = browser.evaluate(SHOWN)
    assert len(lanes) == 3 and sum(int(g["n"]) for g in lanes) == len(ROWS), lanes
    # a lit button again: the plain list
    click(browser, "#ag-bar [data-by=lane]")
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 0")
    assert browser.evaluate(PRESSED) == ["status:false", "lane:false", "role:false", "project:false"]
    assert wait_for(browser, "window.__puts[window.__puts.length - 1].agentsGroup === ''"), puts(browser)
    assert len(browser.evaluate(SHOWN)) == 1 and len(browser.evaluate(SHOWN)[0]["names"]) == len(ROWS)


def test_the_lane_groups_follow_the_lane_cards_order_and_use_the_lane_columns_names(served, advanced, browser):
    open_agents(browser, served, held={"agentsGroup": "lane"})
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 3")
    # the groups follow the cards as they stand, and the cards may still be redrawn by an answer that lands late: wait for the two to agree
    same = """(() => {
      const cards = [...document.querySelectorAll('#q-cards > .q-card')].map((c) => (/\\blane-([\\w-]+)/.exec(c.className) || [])[1]);
      const rank = (c) => (cards.includes(c) ? cards.indexOf(c) : cards.length);   // a lane with no card goes after the cards, in name order
      const order = ['subscription-1', 'bedrock', 'api'].sort((a, b) => rank(a) - rank(b) || (a < b ? -1 : 1)).map((code) => laneLabel(code));
      const heads = [...document.querySelectorAll('#sp-table .ag-gname')].map((n) => n.textContent);
      window.__lanes = { heads, order, cards };
      return heads.length === 3 && heads.join('|') === order.join('|');
    })()"""
    ok = wait_for(browser, same, 20.0)
    got = browser.evaluate("window.__lanes")
    assert ok, got
    assert got["heads"] == got["order"], got


def test_a_heading_folds_its_rows_is_saved_and_keeps_the_sort_inside_each_group(served, advanced, browser):
    open_agents(browser, served, held={"agentsGroup": "role"})
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 3")
    head = browser.evaluate("(() => { const b = document.querySelector('#sp-table .ag-gh'); return { tag: b.tagName, type: b.type, expanded: b.getAttribute('aria-expanded') }; })()")
    assert head == {"tag": "BUTTON", "type": "button", "expanded": "true"}
    # sort by effort: inside front and inside back, never across them
    browser.evaluate("document.querySelector('#sp-table th[data-key=\"effort\"] button').click()")
    shown = browser.evaluate(SHOWN)
    assert shown[0]["names"] == ["example-alpha-slack", "example-alpha-main", "example-beta-main", "example-gamma-nap"], shown[0]   # low, high, high, high (server order breaks the tie)
    assert shown[1]["names"] == ["example-alpha-engineer", "example-beta-engineer"], shown[1]                                         # medium, max
    # fold back: its rows go, the heading stays and says so, the choice is saved
    click(browser, "#sp-table .ag-gh[data-gkey='role:back']")
    assert wait_for(browser, "document.querySelector(\"#sp-table .ag-gh[data-gkey='role:back']\").getAttribute('aria-expanded') === 'false'")
    shown = browser.evaluate(SHOWN)
    assert shown[1]["names"] == [] and shown[1]["head"] == "background agent" and shown[1]["n"] == "2" and shown[0]["open"] == "true"
    # the save reads the server's list first and sends after: wait for the PUT
    assert wait_for(browser, "window.__puts.some((p) => Array.isArray(p.agentsFolded) && p.agentsFolded.join() === 'role:back')"), puts(browser)
    assert browser.evaluate("document.activeElement.dataset.gkey") == "role:back"   # the redraw keeps the focus on the heading
    click(browser, "#sp-table .ag-gh[data-gkey='role:back']")
    assert wait_for(browser, "document.querySelector(\"#sp-table .ag-gh[data-gkey='role:back']\").getAttribute('aria-expanded') === 'true'")
    assert len(browser.evaluate(SHOWN)[1]["names"]) == 2
    assert wait_for(browser, "window.__puts.filter((p) => Array.isArray(p.agentsFolded)).pop().agentsFolded.length === 0"), puts(browser)


def test_a_saved_grouping_and_its_folds_are_drawn_on_load(served, advanced, browser):
    open_agents(browser, served, held={"agentsGroup": "status", "agentsFolded": ["status:idle", "role:front"]}, links=len(ROWS) - 3)   # the three idle rows are folded away
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 5")
    shown = browser.evaluate(SHOWN)
    assert [(g["head"], g["open"]) for g in shown] == [("needs input", "true"), ("working", "true"), ("shell", "true"), ("idle", "false"), ("sleeping", "true")]
    assert shown[3]["names"] == [] and shown[3]["n"] == "3"   # a fold belongs to the way of grouping it was made in: role:front does nothing here
    assert browser.evaluate(PRESSED) == ["status:true", "lane:false", "role:false", "project:false"]


def test_a_saved_value_the_page_does_not_know_is_the_plain_list(served, advanced, browser):
    open_agents(browser, served, held={"agentsGroup": "folder"})
    assert browser.evaluate("document.querySelectorAll('#sp-table .ag-g').length") == 0 and browser.evaluate(PRESSED) == ["status:false", "lane:false", "role:false", "project:false"]


def test_project_groups_carry_the_scope_and_the_project_and_fold(served, advanced, browser):
    open_agents(browser, served)
    click(browser, "#ag-bar [data-by=project]")
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length >= 2")
    assert browser.evaluate(PRESSED) == ["status:false", "lane:false", "role:false", "project:true"]
    shown = {g["head"]: g["names"] for g in browser.evaluate(SHOWN)}
    # the stand-in rows are not in the served app's sessions list, so each project is named from its rows
    assert shown["example / alpha"] == ["example-alpha-main", "example-alpha-slack", "example-alpha-engineer"], shown
    assert shown["Sessions with no project"] == ["scratch-20261125-amber"], shown
    assert wait_for(browser, "window.__puts.length && window.__puts[window.__puts.length - 1].agentsGroup === 'project'"), puts(browser)
    click(browser, "#sp-table .ag-gh[data-gkey='project:projects/alpha']")
    assert wait_for(browser, "window.__puts.some((p) => Array.isArray(p.agentsFolded) && p.agentsFolded.join() === 'project:projects/alpha')"), puts(browser)
    assert {g["head"]: g["names"] for g in browser.evaluate(SHOWN)}["example / alpha"] == []


# a name with no hyphen cannot wrap, so at 900 px the columns do not fit and the rows are cards on a screen that is no phone's
LONG = row("example" + "x" * 70, "back")


@pytest.mark.parametrize("width, rows, folded", [pytest.param(1280, ROWS, False, id="table"), pytest.param(900, [LONG, *ROWS], True, id="cards")])
def test_a_click_anywhere_on_a_row_opens_its_session_and_a_heading_or_a_column_does_not(served, advanced, browser, width, rows, folded):
    open_agents(browser, served, rows=rows, held={"agentsGroup": "role"}, width=width)
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 3")
    assert browser.evaluate("document.querySelector('#sp-table').parentElement.classList.contains('fold')") is folded
    before = browser.evaluate("SalaAddress.here()")
    click(browser, "#sp-table .ag-gh[data-gkey='role:back']")
    click(browser, "#sp-table .ag-gh[data-gkey='role:back']")
    if not folded:   # cards have no column headings
        click(browser, "#sp-table th[data-key=status] button")
    assert browser.evaluate("SalaAddress.here()") == before
    # a press on the row's status, which is not its name
    got = browser.evaluate("""(() => { const tr = [...document.querySelectorAll('#sp-table tbody tr')].find((x) => x.textContent.includes('example-beta-main'));
      tr.scrollIntoView({ block: 'center' });
      const r = tr.querySelector('.sp-stext').getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      const name = hit === tr.querySelector('td:first-child a'), cursor = getComputedStyle(hit).cursor; hit.click(); return { name, cursor }; })()""")
    assert got == {"name": False, "cursor": "pointer"}, got
    assert wait_for(browser, "SalaAddress.here() === '#s=example-beta-main'", 10.0), browser.evaluate("[location.href, document.body.className]")


# the row of example-beta-main, and under each of its cells (middle and two corners) and the row's own four corners: where the link there leads (null: no
# link), which is what a middle-click and the browser's "open in new tab" act on
ROW = "[...document.querySelectorAll('#sp-table tbody tr')].find((x) => x.textContent.includes('example-beta-main'))"
UNDER = """(() => { const tr = %s; tr.scrollIntoView({ block: 'center' });
  const t = tr.getBoundingClientRect();
  const points = [...tr.children].map((c) => c.getBoundingClientRect()).filter((r) => r.width)
    .flatMap((r) => [[r.left + r.width / 2, r.top + r.height / 2], [r.left + 2, r.top + 2], [r.right - 3, r.bottom - 3]]);
  points.push([t.left + 2, t.top + 2], [t.right - 3, t.top + 2], [t.left + 2, t.bottom - 3], [t.right - 3, t.bottom - 3]);
  return points.map(([x, y]) => { const a = document.elementFromPoint(x, y).closest('a[href]'); return a ? a.getAttribute('href') : null; }); })()""" % ROW


@pytest.mark.parametrize("width, rows, folded", [pytest.param(1280, ROWS, False, id="table"), pytest.param(900, [LONG, *ROWS], True, id="cards"), pytest.param(390, ROWS, True, id="phone")])
def test_every_part_of_a_row_links_to_its_session_and_a_middle_click_away_from_the_name_opens_a_new_tab(served, advanced, browser, width, rows, folded):
    open_agents(browser, served, rows=rows, width=width)
    assert browser.evaluate("document.querySelector('#sp-table').parentElement.classList.contains('fold')") is folded
    under = browser.evaluate(UNDER)
    assert set(under) == {"s/example-beta-main"}, under
    x, y = browser.evaluate("(() => { const r = %s.querySelector('.sp-stext').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()" % ROW)
    before, here = set(page_targets(browser)), browser.evaluate("location.href")
    new = []
    try:
        for kind in ("mousePressed", "mouseReleased"):
            browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "middle", "clickCount": 1})
        end = time.time() + 10
        while time.time() < end and not new:
            new = [i for i in page_targets(browser) if i not in before]
            time.sleep(0.1)
        assert new, "a middle-click on the status opened no new tab"
        assert browser.evaluate("location.href") == here
    finally:
        for tid in new:
            browser.call("Target.closeTarget", {"targetId": tid})


def test_a_cells_link_carries_the_cells_tooltip_and_is_not_a_keyboard_stop(served, advanced, browser):
    open_agents(browser, served)
    got = browser.evaluate("""[...%s.children].slice(1).map((c) => { const a = c.querySelector('a.ag-hit'), said = c.querySelector('[title]:not(a)');
      return { tip: said ? said.title : '', link: a.title, tab: a.tabIndex, hidden: a.getAttribute('aria-hidden') }; })""" % ROW)
    assert len(got) == 7 and any(c["tip"] for c in got), got
    assert all(c["link"] == c["tip"] and c["tab"] == -1 and c["hidden"] == "true" for c in got), got


def test_on_a_phone_a_tap_anywhere_on_a_card_lands_on_its_sessions_link(served, advanced, browser):
    open_agents(browser, served, width=390)
    got = browser.evaluate("""[...document.querySelectorAll('#sp-table tbody tr')].slice(0, 3).map((tr) => { tr.scrollIntoView({ block: 'center' });
      const r = tr.getBoundingClientRect(), hit = document.elementFromPoint(r.right - 16, r.bottom - 8);
      return [Math.round(r.height) >= 48, hit === tr.querySelector('td:first-child a')]; })""")
    assert got == [[True, True]] * 3, got


def test_on_a_phone_the_rows_are_cards_and_the_buttons_and_headings_are_touch_sized(served, advanced, browser):
    open_agents(browser, served, held={"agentsGroup": "role"}, width=390)
    assert wait_for(browser, "document.querySelectorAll('#sp-table .ag-g').length === 3")
    m = browser.evaluate("""(() => {
      const box = (n) => { const r = n.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; };
      const wrap = document.querySelector('#sp-table').parentElement, w = wrap.getBoundingClientRect().width;
      return { fold: wrap.classList.contains('fold'), header: getComputedStyle(document.querySelector('#sp-table thead')).display, wrap: w,
               chips: [...document.querySelectorAll('#ag-bar [data-by]')].map((b) => box(b).h), heads: [...document.querySelectorAll('#sp-table .ag-gh')].map(box),
               dash: [...document.querySelectorAll('#sp-table td.ag-dash')].map((c) => getComputedStyle(c).display) };
    })()""")
    assert m["fold"] and m["header"] == "none", m
    assert min(m["chips"]) >= 40 and all(h["h"] >= 40 for h in m["heads"]), m
    assert all(h["w"] >= m["wrap"] - 2 for h in m["heads"]), m   # a heading is the card's full width
    assert set(m["dash"]) == {"none"}, m                         # a card leaves the dash out

