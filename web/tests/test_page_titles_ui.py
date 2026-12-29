"""The tab's title of every page, in a headless Chromium: what the server sent stays on the tab while the page loads, and a move inside the page, Back and
Forward say the same words (app.js setTitle, pagetitle.py). The front of test_chat_at_root_ui.py with the board's pages of test_board_address_ui.py. The
served HTML alone: test_page_titles.py. All values are invented."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import pytest

from conftest import NAME, SID, advanced_on, register_session
from helpers_board_items_ui import wait_for
from test_board_address_ui import CANVAS, CLOSED, ITEM, PROJECT, boarded, page, press  # noqa: F401 (fixtures)
from test_chat_at_root_ui import AT, fronted  # noqa: F401 (a fixture)
from test_page_titles import PAGES, table

GONE, NOBODY = str(uuid.uuid4()), str(uuid.uuid4())
# every title the tab has had since the document began
RECORD = """(() => { const all = window.__titles = [];
  new MutationObserver(() => { const t = document.title; if (t && all[all.length - 1] !== t) all.push(t); })
    .observe(document, { subtree: true, childList: true, characterData: true }); })()"""


def t(name: str, board: str = "") -> str:
    """The front serves the app under stackshot's prefix, so the titles are stackshot's."""
    return " - ".join(p for p in (name, board) if p) + " - stackshot"


@pytest.fixture(autouse=True)
def named(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_NAME", "Zed")
    monkeypatch.setenv("SALA_WEB_HOME_BOARD", "quay")


def registry(served) -> str:
    """The registry: the live fake session, one not running and one retired. Returns the live one's id."""
    live = register_session(served, NAME, SID)
    other = register_session(served, "demo-other", str(uuid.uuid4()))
    path = served["settings"].sala_state_dir / "sessions.json"
    doc = json.loads(path.read_text())
    doc["sessions"][GONE] = {**doc["sessions"][other], "id": GONE, "name": "demo-gone", "state": "retired", "retired_at": "2026-01-04T00:00:00Z", "transcripts": []}
    path.write_text(json.dumps(doc))
    return live


def settle(page, want: str, context) -> None:
    assert wait_for(page, f"document.title === {json.dumps(want)}"), (context, want, page.evaluate("document.title"), page.evaluate(AT))


def arrived(page, path: str) -> None:
    """The document asked for is in (the terminal's page has no app.js, so wait_ready does not fit)."""
    end = time.time() + 30
    while time.time() < end:
        try:
            if page.evaluate("!window.__stale && location.protocol === 'http:' && document.readyState === 'complete'"):
                return
        except RuntimeError:   # the navigation replaced the context under the call
            pass
        time.sleep(0.1)
    raise AssertionError(f"{path} did not load")


def load(page, served, path: str, *titles: str) -> None:
    """The address opened as a tab of its own: the tab has these titles in this order and no other, from the first."""
    page.evaluate("window.__stale = true; ''")   # so that what is waited for is the new document
    page.send("Page.navigate", {"url": served["url"] + path})
    arrived(page, path)
    settle(page, titles[-1], path)
    time.sleep(1.0)   # the reads a page makes after its first draw have answered: none of them renames the tab
    assert page.evaluate("window.__titles") == list(titles), path


def moves(page, view: str, want: str, home: str) -> None:
    """A move inside the page to `view`, then Back and Forward."""
    page.evaluate(f"go({json.dumps(view)}); ''")
    settle(page, want, view)
    time.sleep(0.3)
    assert page.evaluate("document.title") == want, view
    page.evaluate("history.back(); ''")
    settle(page, home, (view, "back"))
    page.evaluate("history.forward(); ''")
    settle(page, want, (view, "forward"))
    page.evaluate("history.back(); ''")
    settle(page, home, (view, "back again"))


def views(live: str) -> list[tuple[str, str, str]]:
    """(view form, address, the page's name)."""
    return [("#sessions", "/agents", "Agents"), ("#overview", "/overview", "Overview"), ("#machines", "/machines", "Machines"), ("#usage", "/usage", "Usage"),
            ("#lane=api", "/lane/api", "Lane metered"), ("#jobs", "/jobs", "Scheduled jobs"), ("#job=nightly-sync", "/jobs/nightly-sync", "nightly-sync"),
            ("#new", "/new", "New session"), ("#side=", "/side", "Quick session"), ("#search", "/find", "Search"), ("#harness", "/harness", "Harness"),
            (f"#s={NAME}", f"/s/{live}", NAME), ("#s=demo-other", "/s/demo-other", "demo-other"), (f"#s={GONE}", f"/s/{GONE}", "demo-gone"),
            (f"#s={NOBODY}", f"/s/{NOBODY}", "Session"), ("#board=", "/board", "Board")]


def test_every_view_keeps_its_served_title_and_a_move_back_and_forward_say_the_same(page, served):
    live = registry(served)
    advanced_on(served)
    page.send("Page.addScriptToEvaluateOnNewDocument", {"source": RECORD})
    load(page, served, "/chat", t("Zed"))
    for view, path, name in views(live):
        load(page, served, path, t(name, "quay" if path == "/board" else ""))
    page.evaluate("localStorage.clear(); ''")   # a phone's launch at the bare root reopens the view it was last on, which no server knows
    load(page, served, "/", t("Zed"))
    load(page, served, "/sessions/terminal?arg=shell-demo", t("shell-demo"))
    load(page, served, "/chat", t("Zed"))
    for view, path, name in views(live):
        moves(page, view, t(name, "quay" if view == "#board=" else ""), t("Zed"))


# (address, the name the address alone gives, the name once the board page's own title is in: its own " \u00b7 quay" is
# not said twice)
BOARD = [(ITEM, "quay#5", "quay#5 \u00b7 Ship the ferry"), (CANVAS, "Canvas 3", "Harbor plan"), (CLOSED, "Closed",
    "Closed"),
         (PROJECT, "harbor", "harbor"), ("/quay/", "Board", "Board")]


def test_a_board_page_is_named_by_its_address_first_and_then_by_its_own_title_also_after_back(page, served):
    page.send("Page.addScriptToEvaluateOnNewDocument", {"source": RECORD})
    for path, first, whole in BOARD:
        load(page, served, path, *dict.fromkeys((t(first, "quay"), t(whole, "quay"))))
    load(page, served, "/chat", t("Zed"))
    for path, _, whole in BOARD:
        press(page, path)
        settle(page, t(whole, "quay"), path)
    for _, _, whole in reversed(BOARD[:-1]):
        page.evaluate("history.back(); ''")
        settle(page, t(whole, "quay"), "back")
    page.evaluate("history.back(); ''")
    settle(page, t("Zed"), "back to the chat")


def test_the_page_names_a_board_address_as_the_server_does(page):
    from sala_web import pagetitle as PT   # in here, so the other tests still run on a tree without it

    for address, name in PAGES.items():
        if address.startswith("/board?") and address != "/board?board=x":
            view = "#board=" + address.partition("?")[2]
            # on stackshot's address an id with no board takes the home board's name, and a board's home is the menu's
            # word, its name being in the ending
            name = {"/board?/items/5": "quay#5", "/board?/quay/": "Board",
                "/board?/quay/index.html": "Board"}.get(address, name)
            assert page.evaluate(f"boardPageName({json.dumps(view)})") == name, address
    temporary = "/quay/items/board-tmp-box-3"   # a temporary id: both rewrite its last dash, so neither shows the address's own form
    name = PT.page("/board", temporary, owner=True, advanced=True, registry=Path("/nonexistent"), lanes=[])
    assert name.startswith("board-tmp-box") and name != "board-tmp-box-3"
    assert page.evaluate(f"boardPageName({json.dumps('#board=' + temporary)})") == name


def test_a_view_advanced_keeps_back_has_the_chat_s_title_from_the_first(page, served):
    registry(served)
    page.send("Page.addScriptToEvaluateOnNewDocument", {"source": RECORD})
    for path in ("/machines", "/lane/api", "/new", "/side"):
        load(page, served, path, t("Zed"))


def test_an_account_that_is_not_the_owner_s_is_never_shown_a_job_s_name_in_the_title(page, served, monkeypatch):
    registry(served)
    advanced_on(served)
    monkeypatch.setenv("SALA_OWNER_EMAILS", "owner@example.test")
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Test-Identity")
    for path in ("/jobs/nightly-sync", "/jobs/nightly-sync/on/box-b", "/machines", "/usage", "/lane/api"):
        page.evaluate("window.__stale = true; ''")
        page.send("Page.navigate", {"url": served["url"] + path})
        arrived(page, path)
        assert page.evaluate("document.body.textContent") == "owner only", path   # no page at all, so no title of the app's
        assert "nightly" not in page.evaluate("document.title"), path


def test_a_move_inside_the_page_titles_it_in_the_saved_language(page, served):
    ko = table("ko")
    words = lambda key: t(ko[key])
    (served["settings"].state_dir).mkdir(parents=True, exist_ok=True)
    (served["settings"].state_dir / "prefs.json").write_text(json.dumps({"lang": "ko"}))
    page.send("Page.addScriptToEvaluateOnNewDocument", {"source": RECORD})
    load(page, served, "/overview", words("common.overview"))
    moves(page, "#jobs", words("jobs.title"), words("common.overview"))


def test_on_sala_s_own_address_the_titles_and_icon_stay_sala_s_also_after_a_move(served, browser, monkeypatch):
    from test_chat_at_root_ui import CHAT_VIEW

    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    browser.send("Page.enable")
    browser.open(f"{served['url']}/chat")
    browser.wait_ready(CHAT_VIEW)
    settle(browser, "Zed \u00b7 sala", "/chat")
    for view, want in (("#jobs", "Scheduled jobs \u00b7 sala"), ("#harness", "Harness \u00b7 sala"), ("#sessions",
        "Overview \u00b7 sala")):
        browser.evaluate(f"go({json.dumps(view)}); ''")
        settle(browser, want, view)
    assert not browser.evaluate(
        "document.documentElement.dataset.titleEnd || document.querySelector('link[rel=icon]').href.includes('0%200%2064')")
