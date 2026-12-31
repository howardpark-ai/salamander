"""SALA_VIEWS_MOVING (config.py views_moving): a view whose data this server does not hold shows one sentence
in place of it, asks for nothing again and offers no action; a usage or spend card shows the last saved figure with
its date. With no word set the page is as ever. Each view at a phone's width (in Korean) and a desktop's (in
English), in a headless Chromium
(skipped when none is installed; GitHub CI runs it). All names and figures are invented.

Nothing here runs a real sala or ssh, or asks anything of Anthropic or AWS."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from helpers_board_items_ui import wait_for
from helpers_serve import serve_app
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from sala_web import config as CF
from sala_web import credit as CR
from sala_web import jobs as JB
from sala_web import pagetitle as PT
from sala_web import schedules as SCH
from sala_web import spend as SPD
from sala_web.app import create_app
from sala_web.config import Settings
from test_jobs_board import FAKE, MINE, PEER, THEIRS
from test_machines_health_ui import write as write_health
from test_machines_ui import fleet

STATIC = Path(PT.__file__).parent / "static"
EN, KO = PT.words(STATIC, "en"), PT.words(STATIC, "ko")
READ_AT = int(datetime(2026, 1, 5, 3, 0, tzinfo=UTC).timestamp() * 1000)
SIZES = {"phone": (390, 844, "ko"), "desktop": (1280, 900, "en")}
SHOTS = os.environ.get("SALA_MOVING_SHOTS")


def put(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))


def figures(state: Path) -> dict:
    """The last figures a server would hold; {path: bytes} as written."""
    put(state / "quota-subscription-1.json", {"lane": "subscription-1", "fetchedAt": READ_AT, "limits": [
        {"label": "This week", "percent": 40, "severity": "normal", "resetsAt": "2026-01-07T05:00:00Z"}]})
    put(state / "api-spend.json", {"todayUsd": 1.5, "monthUsd": 20.25, "fetchedAt": READ_AT})
    put(state / "spend-aws.json", {"month": "2026-01", "since": "2025-12-31T15:00:00Z", "fetchedAt": READ_AT, "lanes": [
        {"lane": "bedrock", "configured": True, "monthUsd": 3.5, "calls": 1, "models": [], "unpriced": [],
         "unmatched": [], "sessions": []}]})
    then = READ_AT // 1000
    put(state / "lane-hours.json", {"v": 1})
    day = "2026-01-05"
    row = [0, day, "api", "claude-opus-4-1", "demo-project", "demo", "demo-folder", 12.5, 7, [100, 0, 0, 0, 200]]
    weeks = [{"id": i, "start": then - (i + 1) * 604800, "end": then - i * 604800, "startKst": "2025-12-29T12:00",
              "endKst": "2026-01-05T12:00", "days": [day], "current": i == 0, "total": 0 if i else 12.5,
              "billed": 0 if i else 12.5, "replies": 0 if i else 7} for i in range(3)]
    put(state / "usage-answer.json", {
        "tz": "Asia/Seoul", "tzLabel": "KST", "resetKnown": True, "generated": then,
        "fetchedAt": READ_AT, "anchor": None,
        "weeks": weeks, "lanes": [{"code": "api", "label": "metered", "billing": "api", "flat": False, "known": True,
                                   "quota": None}],
        "fields": ["day", "lane", "model", "project", "agent", "folder", "usd", "replies", "tokens"], "rows": [row],
        "sameHours": {"prevTotal": 0, "elapsedH": 1}, "unpriced": [], "replies": 7,
        "prices": {"asOf": day, "unit": "USD per million tokens", "models": {}}})
    put(state / "usage-replies.json", {"v": 1, "generated": then, "recs": [[READ_AT, 0, 12.5]],
                                       "keys": [[0, day, "api", "claude-opus-4-1", "demo-project", "demo",
                                                  "demo-folder"]]})
    names = ("quota-subscription-1.json", "api-spend.json", "spend-aws.json", "lane-hours.json", "usage-answer.json",
             "usage-replies.json")
    return {state / n: (state / n).read_bytes() for n in names}


@pytest.fixture(autouse=True)
def no_real_timers(monkeypatch):
    """This machine's timers are made up: the box's own are never read."""
    monkeypatch.setattr(SCH, "collect", lambda *a, **k: FAKE)


@pytest.fixture
def jobs_world(monkeypatch):
    """This machine's timers and another machine's list, made up."""
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    monkeypatch.setenv("SALA_JOBS_PEER", PEER)
    asked: list = []
    far = [{**THEIRS[0], "name": "far-only-job", "use": "", "use_ko": ""}]
    answer = json.dumps({"machine": PEER, "state": "ok", "jobs": far})
    monkeypatch.setattr(JB, "run_ssh", lambda argv, timeout: asked.append(argv) or (0, answer))
    return asked


@pytest.fixture
def brought(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_TZ", "Asia/Seoul")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    return figures(tmp_path / "state")


def watch(browser, served, size: str, words: tuple, path: str) -> None:
    width, height, lang = SIZES[size]
    served["settings"].moving = frozenset(words)
    state = served["settings"].state_dir
    prefs = json.loads((state / "prefs.json").read_text())
    put(state / "prefs.json", {**prefs, "lang": lang})
    browser.width, browser.height = width, height
    for domain in ("Runtime", "Network"):
        browser.send(domain + ".enable")
    browser.events.clear()
    browser.open(f"{served['url']}{path}")


def faults(browser, url: str) -> list:
    """Errors thrown or logged by the page, and its own requests that failed."""
    out = []
    for e in browser.events:
        m, p = e.get("method"), e.get("params", {})
        if m == "Runtime.exceptionThrown" or (m == "Runtime.consoleAPICalled" and p.get("type") == "error"):
            out.append(p)
        elif m == "Network.responseReceived":
            got = p["response"]
            if got["url"].startswith(url) and got["status"] >= 400:
                out.append(got["url"])
    return out


def asks(browser, part: str) -> int:
    sent = [e["params"]["request"]["url"] for e in browser.events if e.get("method") == "Network.requestWillBeSent"]
    return sum(part in u for u in sent)


def shown(selector: str) -> str:
    return f"[...document.querySelectorAll({json.dumps(selector)})].some((e) => e.getClientRects().length > 0)"


def text_of(selector: str) -> str:
    every = f"[...document.querySelectorAll({json.dumps(selector)})]"
    return every + ".filter((e) => e.getClientRects().length).map((e) => e.textContent).join('|')"


def day_of(browser, words: dict) -> str:
    """The day of READ_AT as the page's language writes it, asked of the browser."""
    locale = "ko-KR" if words is KO else "en-US"
    return browser.evaluate(f"new Intl.DateTimeFormat('{locale}', {{ month: 'short', day: 'numeric', "
                            f"timeZone: 'Asia/Seoul' }}).format(new Date({READ_AT}))")


def shot(browser, name: str) -> None:
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        data = browser.send("Page.captureScreenshot", {"format": "png"})["data"]
        Path(SHOTS, name + ".png").write_bytes(base64.b64decode(data))


# word -> (address, where the sentence stands, what of the view must not be seen with it)
VIEWS = {
    "schedules": ("/jobs", "#jobs-pane .mv-schedules", ("#jb-reload", "#jb-sections", "#jb-views", "#jb-line")),
    "lanes": ("/#lane=subscription-1", "#ld .mv-lanes",
              ("#ld-record", "#ld-usage", "#ld-table", "#ld-line", "#ld-count")),
    "harness": ("/harness", "#harness-pane .mv-harness", ("#hx-chips", "#hx-rows", "#hx-empty", "#hx-line")),
    "quota": ("/#overview", "#q-cards .moving-note", ("#q-cards .q-card.q-pending", "#q-cards .q-row")),
    "usage": ("/#usage", "#ov-usage .mv-usage", ("#us-body", "#us-note", "#us-views", "#us-reload")),
    "spend": ("/#overview", "#q-cards .moving-note", ("#q-cards .c-card", "#q-cards .s-row")),
}
NORMAL = {"schedules": "#jb-reload", "lanes": "#ld-record", "harness": "#hx-chips",
          "quota": "#q-cards .q-card", "usage": "#us-views",
          "spend": "#q-cards .c-card"}


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("word", VIEWS)
def test_a_moving_view_shows_the_sentence_and_nothing_around_it(served, browser, word, size):
    path, place, gone = VIEWS[word]
    watch(browser, served, size, (word,), path)
    words = KO if SIZES[size][2] == "ko" else EN
    assert wait_for(browser, shown(place)), browser.evaluate("document.body.className")
    # a spend card speaks for its own lane (test_usage_limits_ui.py holds each to its line)
    said = ("ov.noReading", "ov.notMeasured") if word == "spend" else ("moving.note",)
    for key in said:
        assert words[key] in browser.evaluate(text_of(place))
    time.sleep(2.5)   # a follow-up ask would have gone by now
    assert [s for s in gone if browser.evaluate(shown(s))] == []
    assert faults(browser, served["url"]) == []
    assert max(asks(browser, "api/harness"), asks(browser, "api/jobs")) <= 1 and asks(browser, "api/lanes/") <= 2
    assert browser.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    shot(browser, f"{word}-{size}")


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("word", VIEWS)
def test_with_nothing_set_the_view_is_as_ever(served, browser, word, size):
    path, _, _ = VIEWS[word]
    watch(browser, served, size, (), path)
    normal = NORMAL[word]
    if word in ("quota", "spend") and size == "phone":   # the cards are folded into the strip
        assert wait_for(browser, shown("#q-strip"))
        browser.evaluate("document.getElementById('q-strip').click(); ''")
    assert wait_for(browser, shown(normal))
    assert browser.evaluate("!document.querySelector('.moving-note') && !window.SalaMoving")
    assert browser.evaluate("!document.documentElement.dataset.moving")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("word", ["quota", "spend"])
# `brought` first: written before the app is made, whose caches read the files once
@pytest.mark.usefixtures("brought", "advanced")
def test_a_card_gives_the_last_figure_with_its_date_and_counts_nothing(
        brought, served, browser, monkeypatch, word, size):
    counted: list = []
    none = {"lanes": [], "month": "2026-01"}   # what a count of the view that is not moving gives here
    monkeypatch.setattr(CR, "compute", lambda *a, **k: counted.append("credit") or none)
    monkeypatch.setattr(SPD, "compute", lambda *a, **k: counted.append("spend") or none)
    watch(browser, served, size, (word,), "/#overview")
    words = KO if SIZES[size][2] == "ko" else EN
    assert wait_for(browser, shown("#q-cards .mv-asof")), browser.evaluate(text_of("#q-cards"))
    drawn = browser.evaluate(text_of("#q-cards"))
    for part in (("40",) if word == "quota" else ("$20.25", "$3.50")):
        assert part in drawn, drawn
    assert words["moving.again"] in drawn and words["moving.note"] not in drawn
    assert words["moving.asOf"].split("{when}")[0].strip() in drawn
    assert day_of(browser, words) in drawn, drawn
    assert faults(browser, served["url"]) == []
    if word == "spend":
        assert counted == []
    mine = ("quota",) if word == "quota" else ("api-", "spend-")
    assert all(p.read_bytes() == was for p, was in brought.items() if p.name.startswith(mine))
    shot(browser, f"{word}-figures-{size}")


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
def test_the_other_machines_jobs_give_way_to_the_sentence_and_this_machines_stay(jobs_world, served, browser, size):
    watch(browser, served, size, ("jobs",), "/jobs")
    words = KO if SIZES[size][2] == "ko" else EN
    own = f"document.querySelectorAll('#jb-sections [data-key^=\"{MINE}/\"]').length"
    assert wait_for(browser, own, 30), browser.evaluate(text_of("#jobs-pane"))
    page = browser.evaluate(text_of("#jobs-pane"))
    assert words["moving.note"] in page and "far-only-job" not in page and PEER not in page
    assert jobs_world == [] and faults(browser, served["url"]) == []
    shot(browser, f"jobs-{size}")
    browser.open(f"{served['url']}/jobs/far-only-job/on/{PEER}")
    assert wait_for(browser, f"({text_of('#jb-job .jb-empty')}) === {json.dumps(words['moving.note'])}", 30)


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
def test_with_nothing_set_both_machines_jobs_are_listed(jobs_world, served, browser, size):
    watch(browser, served, size, (), "/jobs")
    assert wait_for(browser, f"({text_of('#jb-sections')}).includes('far-only-job')", 30)
    assert browser.evaluate("!document.querySelector('.moving-note')")


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("words_set", [("graphs",), ()])
def test_the_day_graphs_give_way_to_the_sentence(served, browser, monkeypatch, words_set, size):
    with fleet(served, monkeypatch) as w:
        write_health(w)
        watch(browser, served, size, words_set, "/#machines")
        words = KO if SIZES[size][2] == "ko" else EN
        assert wait_for(browser, shown("#mc-grid .moving-note" if words_set else "#mc-grid svg.mc-graph"), 60)
        if words_set:
            assert browser.evaluate("document.querySelectorAll('#mc-grid svg.mc-graph, #mc-grid .mc-peak').length") == 0
            assert words["moving.note"] in browser.evaluate(text_of("#mc-grid .moving-note"))
            shot(browser, f"graphs-{size}")
        assert faults(browser, served["url"]) == []


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
def test_an_operation_log_link_opens_on_the_sentence(served, browser, size):
    watch(browser, served, size, ("oplog",), "/op/1795241896-3776744")
    words = KO if SIZES[size][2] == "ko" else EN
    assert wait_for(browser, f"document.body && document.body.textContent === {json.dumps(words['moving.note'])}")
    assert faults(browser, served["url"]) == []
    shot(browser, f"oplog-{size}")
    served["settings"].moving = frozenset()
    browser.open(f"{served['url']}/op/1795241896-3776744")
    assert wait_for(browser, "document.body && document.body.textContent === 'no such log'")


@pytest.fixture
def client(tmp_path, monkeypatch, jobs_world):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    (tmp_path / "claude" / "sessions").mkdir(parents=True, exist_ok=True)
    done: list = []
    monkeypatch.setattr(JB, "switch", lambda cmd, name, action, who: done.append((name, action)) or (0, "done"))
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=tmp_path / "claude",
                        sala_state_dir=tmp_path / "sala", tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"],
                        sala_models=tmp_path / "none.tsv", admin_key=tmp_path / "no-key", log_dir=tmp_path / "logs",
                        moving=frozenset())
    app = create_app(settings)
    app.state.schedules._collector = lambda: FAKE
    with TestClient(app) as c:
        yield c, settings, done


@pytest.mark.parametrize("word,machine", [("schedules", MINE), ("schedules", PEER), ("jobs", PEER)])
def test_the_switch_and_run_now_of_data_that_is_not_here_are_refused(client, word, machine):
    c, settings, done = client
    settings.moving = frozenset({word})
    for verb, body in (("switch", {"state": "on"}), ("run", {})):
        r = c.post(f"/api/jobs/nightly-backup/{verb}", json={**body, "machine": machine})
        assert r.status_code == 409 and r.json()["error"] == EN["moving.note"], r.text
    assert done == []


def test_this_machines_own_switch_stays_while_only_the_others_are_moving(client):
    c, settings, done = client
    settings.moving = frozenset({"jobs"})
    assert c.post("/api/jobs/nightly-backup/switch", json={"state": "on"}).status_code == 200
    assert done == [("nightly-backup", "on")]


def test_the_served_page_says_nothing_of_it_unless_a_view_is_moving(client):
    c, settings, _ = client
    plain = c.get("/").text
    assert not any(mark in plain for mark in ("data-moving", "views-moving", "<!--moving", "<!--/moving"))
    settings.moving = frozenset({"harness", "jobs"})
    told = c.get("/").text
    assert 'data-moving="harness jobs"' in told and "static/views-moving.js?v=" in told


def test_the_words_are_exactly_these_and_both_languages_have_them():
    assert (EN["moving.note"], EN["moving.again"]) == (
        "This view will be back soon. Until then, please ask in a chat.", "It will be updated again soon.")
    assert KO["moving.note"] != EN["moving.note"] and KO["moving.again"] != EN["moving.again"]


def test_the_setting_is_a_list_of_words_and_an_unknown_one_is_logged_once(monkeypatch, caplog):
    monkeypatch.delenv("SALA_VIEWS_MOVING", raising=False)
    assert Settings().moving == frozenset()
    monkeypatch.setenv("SALA_VIEWS_MOVING", "harness, Usage nonsense-word")
    with caplog.at_level(logging.WARNING, "sala_web.config"):
        assert Settings().moving == Settings().moving == {"harness", "usage"}
    assert sum("nonsense-word" in r.getMessage() for r in caplog.records) == 1
    assert CF.views_moving("") == frozenset()


@pytest.mark.parametrize("words_set,done", [
    ((), ["limits", "usage", "lanes"]), (("usage",), ["limits", "lanes"]), (("quota",), ["usage", "lanes"]),
    (("quota", "usage"), ["lanes"]), (("quota", "usage", "spend"), [])])
def test_the_scheduled_job_leaves_the_moving_figures_alone(tmp_path, monkeypatch, words_set, done):
    from sala_web import lanedays as LD
    from sala_web import quota as Q
    from sala_web import usage as USG
    ran: list = []

    async def limits(self, dormant=None):
        ran.append("limits")

    async def count(self):
        await self.quota()   # a real count reads the limits first
        ran.append("usage")

    monkeypatch.setattr(Q.QuotaCache, "refresh_due", limits)
    monkeypatch.setattr(USG.UsageCache, "count", count)
    monkeypatch.setattr(LD, "job", lambda settings: ran.append("lanes"))
    settings = Settings(state_dir=tmp_path / "state", claude_dir=tmp_path / "claude", moving=frozenset(words_set))
    assert asyncio.run(_count(settings)) == 0 and ran == done


def answer_of(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


def files(state: Path) -> dict:
    return {p.name: p.read_bytes() for p in state.iterdir()
            if p.name.startswith(("quota-", "api-spend", "spend-aws", "lane-hours", "usage-answer", "usage-replies"))}


@pytest.mark.usefixtures("brought", "advanced")
@pytest.mark.parametrize("size", SIZES)
def test_the_usage_tab_shows_the_saved_count_as_of_its_own_time_and_counts_nothing(served, browser, size):
    state = served["settings"].state_dir
    before = files(state)
    watch(browser, served, size, ("quota", "usage", "spend"), "/#usage")
    words = KO if SIZES[size][2] == "ko" else EN
    assert wait_for(browser, shown("#us-body")) and wait_for(browser, shown("#ov-usage .mv-asof"))
    assert words["moving.again"] == browser.evaluate(text_of("#ov-usage .mv-usage"))
    assert words["moving.asOf"].split("{when}")[0].strip() in browser.evaluate(text_of("#ov-usage .mv-asof"))
    drawn = browser.evaluate(text_of("#ov-usage"))
    assert "$12.50" in drawn and words["moving.note"] not in drawn, drawn
    # the period, the "as of" and the date line are the saved count's time, and nothing speaks of now
    for place in ("#us-range", "#us-asof-t", "#ov-usage .mv-asof"):
        said = browser.evaluate(text_of(place))
        assert "12:00" in said and day_of(browser, words) in said, (place, said)
    assert [s for s in ("#us-reload", "#us-upd", "#us-asof .exp-help") if browser.evaluate(shown(s))] == []
    resets = words["us.resetsIn"].replace("{when}", "").strip()
    assert resets not in browser.evaluate(text_of("#us-range")), resets
    for url in ("/api/usage?fresh=1", "/api/usage/digest?fresh=1", "/api/usage/replies", "/api/quota", "/api/credit",
                "/api/spend"):
        assert not answer_of(served["url"] + url).get("refreshing"), url
    assert asyncio.run(_count(served["settings"])) == 0
    assert files(state) == before and faults(browser, served["url"]) == []
    shot(browser, f"usage-tab-{size}")


async def _count(settings) -> int:
    from sala_web import usage_job as USJ
    return await USJ.run(settings)


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
def test_the_usage_tab_with_no_saved_count_is_the_sentence_alone(served, browser, size):
    watch(browser, served, size, ("usage",), "/#usage")
    assert wait_for(browser, shown("#ov-usage .mv-usage"))
    time.sleep(1.5)
    assert [s for s in ("#us-note", "#us-body", "#us-views", "#ov-usage .mv-asof") if browser.evaluate(shown(s))] == []
    assert faults(browser, served["url"]) == []
    assert "usage-answer.json" not in files(served["settings"].state_dir)


@pytest.mark.usefixtures("brought", "advanced")
@pytest.mark.parametrize("words_set", [("quota",), ("usage",), ("quota", "usage")], ids="+".join)
def test_quota_and_usage_each_move_their_own_place(served, browser, words_set):
    watch(browser, served, "desktop", words_set, "/#overview")
    assert wait_for(browser, shown("#q-cards .q-card"))
    assert wait_for(browser, shown("#ov-usage .mv-usage" if "usage" in words_set else "#us-views"))
    # the limit card's saved figure; other lanes' cards can be drawn before the answer that brings it
    assert ("quota" not in words_set) or wait_for(browser, shown("#q-cards .mv-asof"))
    assert browser.evaluate(shown("#q-cards .mv-asof")) == ("quota" in words_set)
    assert browser.evaluate(shown("#q-cards .q-row")) == ("quota" not in words_set)
    assert browser.evaluate(shown("#ov-usage .mv-usage")) == ("usage" in words_set)
    assert browser.evaluate(shown("#us-reload")) == ("usage" not in words_set)
    assert faults(browser, served["url"]) == []


@pytest.fixture
def old_readings(tmp_path, monkeypatch):
    """Saved figures whose last check was refused, with a session that was running when they were counted."""
    monkeypatch.setenv("SALA_TZ", "Asia/Seoul")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    state = tmp_path / "state"
    figures(state)
    again = {"errorKind": "rate_limited", "nextTry": READ_AT + 60_000}
    for name in ("quota-subscription-1.json", "api-spend.json"):
        put(state / name, {**json.loads((state / name).read_text()), **again})
    spend = json.loads((state / "spend-aws.json").read_text())
    spend["lanes"][0]["sessions"] = [{"sessionId": "s1", "name": "demo-gone", "usd": 3.5, "calls": 1, "share": 1.0,
                                      "live": True}]
    put(state / "spend-aws.json", spend)


@pytest.mark.usefixtures("brought", "advanced")
@pytest.mark.parametrize("path, place", [("/#overview", "#q-cards"), ("/#usage", "#ov-usage"),
                                         ("/#lane=subscription-1", "#ld")])
def test_no_sentence_says_there_is_no_figure_before_the_answer_is_in(served, browser, path, place):
    """The answers are held back: nothing is said about a figure; let go, the saved one shows with its own sentence."""
    said = f"[...document.querySelectorAll('{place} .moving-note')].filter((e) => e.getClientRects().length)"
    held = [{"urlPattern": f"*/api/{name}*"} for name in ("stream", "quota", "credit", "spend", "usage?")]
    browser.send("Fetch.enable", {"patterns": held})
    try:
        words = ("quota", "spend", "usage")
        watch(browser, served, "desktop", words, path)
        assert wait_for(browser, "document.readyState === 'complete' && !!window.SalaMoving", 60)
        time.sleep(1)
        assert browser.evaluate(f"{said}.length") == 0
    finally:
        browser.send("Fetch.disable")   # the held requests go on
    assert wait_for(browser, f"{said}.length > 0", 30)
    assert EN["moving.again"] in browser.evaluate(text_of(f"{place} .moving-note"))


@pytest.mark.usefixtures("old_readings", "advanced")
def test_an_old_figure_never_reads_as_current_or_being_retried(served, browser):
    watch(browser, served, "desktop", ("quota", "spend"), "/#overview")
    assert wait_for(browser, shown("#q-cards .mv-asof"))
    cards = browser.evaluate(text_of("#q-cards"))
    assert not any(w in cards.lower() for w in ("retry", "trying", "just now", " ago", "stale", "demo-gone")), cards
    assert not browser.evaluate(shown("#q-cards .s-row, #q-cards .q-bar, #q-cards a, #q-cards button:not(.q-grip)"))


SERVER = ("lanes", "harness", "oplog", "usage", "spend", "graphs", "quota")   # the jobs come from elsewhere


@pytest.mark.parametrize("setting", ["every-word", "server"])
@pytest.mark.parametrize("saved", ["six-files", "no-file"])
@pytest.mark.parametrize("size", SIZES)
def test_every_view_moving_on_a_machine_with_no_sala_no_tmux_and_no_session(
        browser, tmp_path, monkeypatch, size, saved, setting):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    (tmp_path / "bin").mkdir()
    (tmp_path / "claude").mkdir()
    words_set = CF.MOVING_WORDS if setting == "every-word" else SERVER
    from sala_web import sessions as S   # no login of this box is read
    monkeypatch.setattr(S, "LANE_DIRS", {"subscription-2": tmp_path / "no-2", "subscription-3": tmp_path / "no-3"})
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))   # the browser is already up: the app finds no command at all
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=tmp_path / "claude",
                        sala_state_dir=tmp_path / "sala", tmux_socket_name="salaweb-pytest-none",
                        sala_cmd=[str(tmp_path / "bin" / "sala")],
                        roles_cmd=["false"], sala_models=tmp_path / "none.tsv",
                        admin_key=tmp_path / "no-key", log_dir=tmp_path / "logs", moving=frozenset(words_set))
    width, height, lang = SIZES[size]
    put(settings.state_dir / "prefs.json", {"v3Advanced": True, "lang": lang})
    before = figures(settings.state_dir) if saved == "six-files" else {}
    words = KO if lang == "ko" else EN
    app = create_app(settings)
    server, thread, port = serve_app(app)
    try:
        url = f"http://127.0.0.1:{port}"
        browser.width, browser.height = width, height
        for domain in ("Runtime", "Network"):
            browser.send(domain + ".enable")
        browser.events.clear()
        pages = {"/#overview": "#q-cards .moving-note", "/#usage": "#ov-usage .mv-usage",
                 "/#machines": "#ov-machines .mv-graphs",
                 "/jobs": "#jobs-pane .mv-schedules" if "schedules" in words_set else None,
                 "/harness": "#harness-pane .mv-harness", "/#lane=subscription-1": "#ld .mv-lanes",
                 "/#sessions": None, "/": None}
        for path, place in pages.items():
            browser.open(url + path)
            assert wait_for(browser, "document.readyState === 'complete'", 60), path
            if place:
                assert wait_for(browser, shown(place), 30), path
                figure = before and path in ("/#overview", "/#usage")   # a card or tab with a saved figure
                key = "moving.again" if figure else "moving.note"
                if figure and path == "/#usage":
                    assert wait_for(browser, shown("#ov-usage .mv-asof"), 30)
                assert words[key] in browser.evaluate(text_of(place)), path
            time.sleep(1)
            if path == "/#overview":
                if saved == "no-file":
                    # the limits' one sentence, then one card each for the API key and the two AWS lanes
                    assert browser.evaluate("document.querySelectorAll('#q-cards .moving-note').length") == 4
            unread = words["mc.listUnread"] if path == "/#machines" else ""   # this machine names no list file
            assert browser.evaluate(text_of(".error")).strip("| ") in ("", unread), path
            if size == "phone" and setting == "server" and path in ("/#overview", "/#usage", "/jobs"):
                browser.send("Emulation.setDeviceMetricsOverride",
                             {"width": width, "height": 1900, "deviceScaleFactor": 1, "mobile": True})
                time.sleep(0.5)
                shot(browser, f"server-{saved}-{path.strip('/#')}")
            if saved == "six-files" and path == "/#overview":   # every card with a figure carries its date
                assert browser.evaluate("[...document.querySelectorAll('#q-cards > *')].every((c) => "
                                        "c.querySelector('.mv-asof') || !c.querySelector('.mv-fig'))")
        assert faults(browser, url) == []
        browser.open(url + "/op/1-1")
        assert wait_for(browser, f"document.body && document.body.textContent === {json.dumps(words['moving.note'])}")
        if before:
            assert files(settings.state_dir) == {p.name: was for p, was in before.items()}
        else:
            assert files(settings.state_dir) == {}
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)
