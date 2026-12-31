"""The Agents page (/agents), the Machines page (/machines) and the Usage page (/usage), each a page of its own, in a
headless Chromium (skipped when none is installed; GitHub CI runs it).

What is held, at 1280 and 390 px: each page has its own title and its own menu row, marked as the current one, and no
tab bar; the Agents page has the table and, for an account with a Usage analysis, no lane cards; the Usage page has the
lane cards and the analysis, and is the phone's bottom tab. There is no Overview row or tab: /overview and #overview are
the Usage page's old addresses, and an old link to the list (#sessions, /list, /sessions) lands on the Agents page. An
account with no Usage analysis (not an admin) has no Usage row, /overview sends it to the Agents page, and it has
no lane
cards there (they are an admin's), with Advanced on and off. With Advanced off the owner has no Agents row and /agents
sends him to the Usage page.

What a wrong answer costs: a saved link opens another page, or an account loses a page it had or gains one it had
not. All names are invented."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_rail_ui import SHOWN
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
# fixtures: a server that asks a stand-in board who is an admin
from test_admin_rows_ui import ADMIN, MEMBER, ROWS, board, fronted, key, server, signed  # noqa: F401
from test_i18n import KO

SIZES = [pytest.param(DESKTOP, id="wide"), pytest.param(PHONE, id="phone")]
PANE = "document.getElementById('overview-pane')"
STATE = f"""(() => {{
  const shown = (i) => {{ const e = document.getElementById(i); return !!e && {SHOWN}(e); }};
  return {{ path: location.pathname.replace(/^\\/sessions/, ''),
    title: document.querySelector('#title .name').textContent,
    current: [...document.querySelectorAll('#v3-screens .v3-nav[aria-current="page"]')].map((a) => a.id),
    tabbar: !!document.querySelector('#overview-pane .ov-tab, #overview-pane .ov-bar'),
    cards: shown('quota'), table: shown('ov-agents'), machines: shown('ov-machines'), usage: shown('ov-usage'),
    wide: document.documentElement.scrollWidth <= innerWidth + 1 }};
}})()"""


def page_is(browser, **want) -> None:
    def got():
        s = browser.evaluate(STATE)
        return {k: s[k] for k in want}

    same = "Object.keys(w).every((k) => JSON.stringify(s[k]) === JSON.stringify(w[k]))"
    held = f"(() => {{ const s = {STATE}; const w = {json.dumps(want)}; return {same}; }})()"
    assert wait_for(browser, held, 20.0), got()


GONE_IDS = ("v3-go-overview", "v3-tab-overview", "term-go-overview")
GONE = " && ".join(f"!document.getElementById('{i}')" for i in GONE_IDS)


@pytest.mark.parametrize("size", SIZES)
def test_an_admin_has_three_pages_each_with_its_title_and_menu_row(signed, size):
    page = signed(ADMIN, size, path="/sessions/agents", ready=f"!!{PANE}")
    page_is(page, path="/agents", title="Agents", current=["v3-go-agents"], tabbar=False, cards=False, table=True,
            machines=False, usage=False, wide=True)
    page.evaluate("go('#machines'); ''")
    page_is(page, path="/machines", title="Machines", current=["v3-go-machines"], tabbar=False, cards=False,
            table=False, machines=True, usage=False, wide=True)
    page.evaluate("go('#usage'); ''")
    page_is(page, path="/usage", title="Usage", current=["v3-go-usage"], tabbar=False, cards=True, table=False,
            machines=False, usage=True, wide=True)
    assert page.evaluate(GONE)
    assert page.evaluate("document.querySelector('#v3-tab-usage').getAttribute('href').endsWith('usage')")
    if size == PHONE:
        assert page.evaluate("document.querySelector('#v3-tab-usage').getAttribute('aria-current')") == "page"


@pytest.mark.parametrize("path", ["/sessions/overview", "/sessions/usage#overview", "/sessions/agents#overview"])
def test_an_old_overview_address_lands_on_the_usage_page(signed, path):
    page = signed(ADMIN, path=path, ready=f"!!{PANE}")
    page_is(page, path="/usage", title="Usage", current=["v3-go-usage"], cards=True, usage=True)


@pytest.mark.parametrize("path", ["/sessions/agents#sessions", "/sessions/overview#sessions"])
def test_an_old_link_lands_on_the_agents_page(signed, path):
    page = signed(ADMIN, path=path, ready=f"!!{PANE}")
    page_is(page, path="/agents", title="Agents", table=True)


@pytest.mark.parametrize("advanced", [True, False], ids=["advanced", "daily"])
@pytest.mark.parametrize("size", SIZES)
def test_an_account_with_no_usage_analysis_goes_from_overview_to_agents_without_the_cards(signed, size, advanced):
    page = signed(MEMBER, size, path="/sessions/overview", advanced=advanced, ready=f"!!{PANE}")
    page_is(page, path="/agents", title="Agents", tabbar=False, cards=False, table=advanced, usage=False,
            machines=False, wide=True)
    rows = ROWS if size == DESKTOP else "[...document.querySelectorAll('#v3-screens .v3-nav')].map((a) => a.id)"
    assert page.evaluate(rows)[:2] == ["v3-go-agents", "v3-go-jobs"]
    assert page.evaluate(f"{GONE} && !document.getElementById('v3-go-usage')")
    assert page.evaluate("!!document.getElementById('v3-tab-agents') && !document.getElementById('v3-tab-usage')")


def test_with_advanced_off_the_owner_has_no_agents_row_and_the_address_sends_to_usage(signed):
    page = signed(ADMIN, path="/sessions/agents", advanced=False, ready=f"!!{PANE}")
    page_is(page, path="/usage", title="Usage", current=["v3-go-usage"], cards=True, table=False, usage=True)
    assert page.evaluate("document.getElementById('v3-go-agents') === null")


def test_the_korean_menu_and_title_say_agents(signed):
    page = signed(ADMIN, path="/sessions/agents", ready=f"!!{PANE}")
    page.evaluate("SalaI18n.setLang('ko'); ''")
    page_is(page, title=KO["ui.ov.agents"])
    assert page.evaluate("document.querySelector('#v3-go-agents .v3-lbl').textContent") == KO["ui.ov.agents"]
    assert page.evaluate("document.querySelector('#v3-go-usage .v3-lbl').textContent") == KO["v3.menu.usage"]
