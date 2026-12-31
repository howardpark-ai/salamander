"""A server that runs only this app (SALA_WEB_NO_LOCAL_SALA; config.py no_local_sala): no sala and no sessions
of its own. It reads the files brought to it (lane names, the lane table, the last usage and spend figures), shows each
figure with its date and never counts, asks for or writes it again, and says in one sentence what cannot be had. Unset,
everything is as before. All values are invented.

Nothing here runs a real sala, tmux or systemd or asks anything of Anthropic or AWS. All files are under tmp_path."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import pytest
from starlette.testclient import TestClient

from i18n_node import STATIC
from sala_web import credit as CR
from sala_web import pagetitle as PT
from sala_web import spend as SPD
from sala_web import usage as USG
from sala_web import usage_job as USJ
from sala_web.app import create_app
from sala_web.config import Settings
from helpers_board_items_ui import wait_for
from helpers_lane_dormant import open_overview
from helpers_serve import serve_app

EN, KO = PT.words(STATIC, "en"), PT.words(STATIC, "ko")
READ_AT = int(datetime(2026, 1, 5, 3, 0, tzinfo=UTC).timestamp() * 1000)   # the last good reading, long ago
OP = "1795241896-3776744"


def put(path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc))


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))   # this machine's API-credit record is never read
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    state, sala = tmp_path / "state", tmp_path / "sala"
    state.mkdir()
    sala.mkdir()
    asked: list[str] = []
    monkeypatch.setattr(CR, "compute", lambda *a, **k: asked.append("credit"))
    monkeypatch.setattr(SPD, "compute", lambda *a, **k: asked.append("spend"))
    monkeypatch.setattr(USG, "compute", lambda *a, **k: asked.append("usage"))

    def make(**kw):
        values = {"socket": tmp_path / "s.sock", "state_dir": state, "claude_dir": claude, "sala_state_dir": sala,
                  "tmux_socket_name": "salaweb-pytest-none", "roles_cmd": ["false"],
                  "sala_models": tmp_path / "none.tsv",
                  "admin_key": tmp_path / "no-key", "log_dir": tmp_path / "logs",
                  "harness_catalog": str(tmp_path / "catalog.json"), "no_local_sala": True}
        settings = Settings(**{**values, **kw})
        app = create_app(settings)
        app.state.quota.fetch = lambda token: asked.append("quota")
        return app, settings

    return {"make": make, "state": state, "sala": sala, "tmp": tmp_path, "asked": asked}


def brought(world) -> dict:
    """The figures brought from the machine that ran the sessions; {path: bytes} as written."""
    state = world["state"]
    put(state / "quota-subscription-1.json", {"lane": "subscription-1", "fetchedAt": READ_AT, "limits": [
        {"label": "This week", "percent": 40, "severity": "normal", "resetsAt": "2026-01-07T05:00:00Z"}]})
    put(state / "api-spend.json", {"todayUsd": 1.5, "monthUsd": 20.25, "consoleUrl": CR.CONSOLE_URL,
                                   "fetchedAt": READ_AT})
    session = {"sessionId": "s1", "name": "demo", "usd": 3.5, "calls": 1, "share": 1.0, "live": True}
    lanes = [{"lane": lane, "configured": True, "monthUsd": 3.5, "calls": 1, "models": [], "unpriced": [],
              "unmatched": [], "sessions": [session]} for lane in ("aws-platform", "bedrock")]
    put(state / "spend-aws.json", {"month": "2026-01", "since": "2025-12-31T15:00:00Z", "fetchedAt": READ_AT,
                                   "lanes": lanes})
    row = [0, "2026-01-05", "api", "m", "p", "a", "f", 1.0, 1, [0, 0, 0, 0, 0]]
    put(state / "usage-answer.json", {"weeks": [{"id": 0}], "rows": [row], "lanes": {}, "generated": READ_AT // 1000,
                                      "fetchedAt": READ_AT})
    return {p: p.read_bytes() for p in state.glob("*.json")}


def test_the_setting_is_off_unless_said(monkeypatch):
    monkeypatch.delenv("SALA_WEB_NO_LOCAL_SALA", raising=False)
    assert Settings().no_local_sala is False
    monkeypatch.setenv("SALA_WEB_NO_LOCAL_SALA", "on")
    assert Settings().no_local_sala is True


def test_lane_names_and_the_lane_drawer_come_from_the_brought_files(world):
    put(world["sala"] / "lane-names.json", {"lanes": [{"code": "subscription-1", "display": "Alpha", "aliases": []}]})
    put(world["sala"] / "lane-table.json", {"lanes": [{"id": "subscription-1", "plan": "max_20x", "status": "active",
                                                       "credential": "key file ~/demo/key-file"}]})
    put(world["sala"] / "lane-state.tsv", "subscription-1\tdormant\tset by hand\t2026-01-05T03:00:00Z\t\t\n")
    with TestClient(world["make"]()[0]) as c:
        assert c.get("/api/lane-names").json()["lanes"][0]["display"] == "Alpha"
        r = c.get("/api/lanes/subscription-1")
        d = r.json()
        assert d["record"]["plan"] == "max_20x" and d["record"]["credential"] == "key file" and "key-file" not in r.text
        assert d["state"]["state"] == "dormant" and d["error"] is None and "noTable" not in d
        assert c.get("/api/lanes/bedrock").status_code == 404


def test_the_lane_drawer_without_a_brought_table_says_so_and_is_no_error(world):
    with TestClient(world["make"]()[0]) as c:
        d = c.get("/api/lanes/subscription-1").json()
    assert d == {"lane": "subscription-1", "record": None, "state": {"state": "unknown"}, "error": None,
                 "noTable": True}


def test_the_harness_answer_says_no_sala_only_without_a_catalog_and_only_when_set(world):
    with TestClient(world["make"]()[0]) as c:
        assert c.get("/api/harness").json()["noSala"] is True
        put(world["tmp"] / "catalog.json", {"generated_at": "2026-01-05T12:00:00+09:00", "rows": []})
        d = c.get("/api/harness").json()
        assert d["ok"] is True and "noSala" not in d
    (world["tmp"] / "catalog.json").unlink()
    with TestClient(world["make"](no_local_sala=False)[0]) as c:
        assert "noSala" not in c.get("/api/harness").json()


def test_an_operation_log_link_says_why_in_the_pages_language_and_a_brought_log_is_served(world):
    with TestClient(world["make"]()[0]) as c:
        for path in (f"/op/{OP}", "/op"):
            r = c.get(path)
            assert r.status_code == 404 and r.text == EN["ui.op.noSala"]
            assert r.headers["cache-control"] == "private, no-store"
        put(world["state"] / "prefs.json", {"lang": "ko"})
        assert c.get(f"/op/{OP}").text == KO["ui.op.noSala"] != EN["ui.op.noSala"]
        put(world["tmp"] / "logs" / f"salamander-op-{OP}.log", "a line\n")
        assert c.get(f"/op/{OP}").text == "a line\n"
    with TestClient(world["make"](no_local_sala=False)[0]) as c:
        assert c.get("/op/1-1").text == "no such log"


def test_the_cards_give_the_last_figures_with_their_time_and_ask_and_write_nothing(world):
    before = brought(world)
    with TestClient(world["make"]()[0]) as c:
        lanes = {x["lane"]: x for x in c.get("/api/quota").json()["lanes"]}
        one = lanes["subscription-1"]
        assert one["limits"][0]["percent"] == 40 and one["fetchedAt"] == READ_AT and one["saved"] is True
        assert not {"stale", "never", "error", "refreshing"} & set(one)
        assert lanes["subscription-2"]["never"] is True and lanes["subscription-2"]["limits"] == []
        credit = c.get("/api/credit").json()
        figures = (credit["todayUsd"], credit["monthUsd"], credit["fetchedAt"], credit["saved"])
        assert figures == (1.5, 20.25, READ_AT, True)
        assert "error" not in credit
        spend = c.get("/api/spend").json()
        assert spend["fetchedAt"] == READ_AT and spend["saved"] is True and "refreshing" not in spend
        for x in spend["lanes"]:
            assert x["monthUsd"] == 3.5 and x["sessions"][0]["live"] is False and "aws" not in x
        for url in ("/api/usage", "/api/usage?fresh=1"):
            u = c.get(url).json()
            assert u["saved"] is True and u["generated"] == READ_AT // 1000
            assert len(u["rows"]) == 1 and "refreshing" not in u
        assert c.get("/api/usage/digest?fresh=1").json()["saved"] is True
    assert world["asked"] == []
    assert {p: p.read_bytes() for p in before} == before


def test_a_card_that_never_had_a_figure_says_never_and_counts_nothing(world, monkeypatch):
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "on")
    with TestClient(world["make"]()[0]) as c:
        assert all(x["never"] is True for x in c.get("/api/quota").json()["lanes"])
        assert c.get("/api/credit").json()["never"] is True
        spend = c.get("/api/spend").json()
        assert spend["never"] is True and spend["lanes"] == []
        u = c.get("/api/usage?fresh=1").json()
        assert u["noCount"] is True and u["saved"] is True
        assert c.get("/api/usage/replies").json()["saved"] is True
        assert c.get("/api/bedrock-key").json()["state"] == "never"
    assert world["asked"] == []


def test_the_scheduled_count_leaves_the_brought_figures_alone(world):
    before = brought(world)
    _, settings = world["make"]()
    assert asyncio.run(USJ.run(settings)) == 0
    assert world["asked"] == [] and not (world["state"] / "lane-hours.json").exists()
    assert {p: p.read_bytes() for p in before} == before


@pytest.fixture
def url(world):
    """The app of `world` served for a browser, with the brought figures."""
    brought(world)
    put(world["state"] / "prefs.json", {"v3Advanced": True})   # a lane's page is an address with Advanced on
    app, _ = world["make"]()
    server, thread, port = serve_app(app)
    yield f"http://127.0.0.1:{port}"
    app.state.shutting_down.set()
    server.should_exit = True
    thread.join(timeout=10)


def text_of(browser, selector: str) -> str:
    return f"(document.querySelector('{selector}') || {{}}).textContent || ''"


def test_the_page_shows_dated_figures_and_one_sentence_where_there_is_nothing(url, browser):
    open_overview(browser, url, 1280)
    cards = text_of(browser, "#q-cards")
    saved_words = EN["ov.foot.saved"].split("{when}")[0]
    assert wait_for(browser, f"({cards}).includes('40% used') && ({cards}).includes('$20.25')"), browser.evaluate(cards)
    drawn = browser.evaluate(cards)
    assert saved_words in drawn and "Jan 5" in drawn and EN["ov.saved.none"] in drawn and "stale" not in drawn
    browser.open(f"{url}/#lane=subscription-1")
    assert wait_for(browser, f"({text_of(browser, '#ld-record')}) === {json.dumps(EN['ov.lane.noSala'])}")
    assert browser.evaluate(text_of(browser, "#ld-line")) == ""
    browser.open(f"{url}/harness")
    assert wait_for(browser, f"({text_of(browser, '#hx-empty')}) === {json.dumps(EN['ui.hx.noSala'])}")


def test_the_usage_tab_with_no_saved_count_says_so_in_one_sentence(world, browser):
    app, _ = world["make"]()
    server, thread, port = serve_app(app)
    try:
        browser.open(f"http://127.0.0.1:{port}/#usage")
        assert wait_for(browser, f"({text_of(browser, '#us-note')}) === {json.dumps(EN['us.noSaved'])}")
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)
