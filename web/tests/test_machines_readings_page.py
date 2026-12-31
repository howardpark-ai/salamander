"""The Machines tab and the collector's readings file (SALA_WEB_MACHINE_READINGS): what
/api/machines makes of it, and the tab's line about it. The fleet is machines_world.py's made-up one.

What a wrong answer costs: an hour-old file drawn as online or offline now, a machine that answers kept offline
because its puller stopped, a broken file turning the tab into a 500, or a box with no setting showing anything new.
"""

from __future__ import annotations

import json
import os

import pytest

from machines_world import TOML, settings, world
from sala_web import machines as M
from sala_web.config import Settings
from test_machines_ui import DESKTOP, PHONE, fleet, open_tab, screenshot, wait

# v3 draws the Machines view only with Advanced on
pytestmark = pytest.mark.usefixtures("advanced")


def entry(
    now: float,
    age: float = 30,
    online: bool | None = True,
    claude: str = "",
    sala: str = "",
    points=None,
    last_seen=None,
) -> dict:
    return {
        "read_at": int(now - age),
        "last_seen": last_seen if last_seen is not None else (int(now - age) if online else None),
        "online": online,
        "versions": {"claude": claude, "sala": sala} if claude or sala else None,
        "cpu": None,
        "mem": None,
        "points": points or [],
        "why": {},
    }


def put(w, machines: dict, age: float = 30, **over):
    """The readings file in this world: the settings that read it."""
    f = w.root / "machine-readings.json"
    f.write_text(json.dumps({"schema": 1, "written": int(w.now - age), "machines": machines, **over}))
    return settings(w, machine_readings_file=f)


def collect(s, w) -> dict:
    return M.collect(s, toml=TOML, now=w.now)


def card(d: dict, name: str) -> dict:
    return next(c for c in d["machines"]["cards"] if c["name"] == name)


def rows(d: dict, name: str) -> list[tuple]:
    return [(r["package"], r["version"], r["state"], r["latest"]) for r in card(d, name)["rows"]]


def test_with_no_setting_the_answer_is_as_before():
    with world() as w:
        d = collect(settings(w), w)
    assert (
        "readings" not in d["machines"]
        and card(d, "delta-box")["online"] is False
        and card(d, "gamma-box")["online"] is None
    )


def test_a_fresh_entry_beats_the_puller_and_brings_its_versions():
    with world() as w:
        d = collect(
            put(
                w,
                {
                    "Delta-Box": entry(w.now, claude="2.1.3", sala="abc1234"),
                    "GAMMA-BOX": entry(w.now, claude="2.1.5"),
                    "eps-host": entry(w.now, online=False),
                },
            ),
            w,
        )
    assert d["machines"]["readings"]["state"] == "ok"
    assert card(d, "delta-box")["online"] is True
    assert rows(d, "delta-box") == [("claude code", "2.1.3", "update", "2.1.5"), ("sala", "abc1234", "unknown", "")]
    assert card(d, "gamma-box")["online"] is True and rows(d, "gamma-box") == [
        ("claude code", "2.1.5", "latest", "2.1.5")
    ]
    assert card(d, "eps-host")["online"] is False and rows(d, "eps-host") == [
        ("claude code", "2.1.1", "update", "2.1.5")
    ]


def test_no_row_says_offline_for_a_machine_the_file_says_is_online():
    with world() as w:
        d = collect(put(w, {"delta-box": entry(w.now)}), w)
    assert rows(d, "delta-box") == [("claude code", "2.1.5", "latest", "2.1.5")]


def test_online_null_leaves_todays_answer():
    with world() as w:
        before = collect(settings(w), w)
        d = collect(put(w, {"delta-box": entry(w.now, online=None), "alpha-box": entry(w.now, online=None)}), w)
    assert d["machines"]["cards"] == before["machines"]["cards"]


@pytest.mark.parametrize("written, read", [(700, 700), (30, 700), (700, 30)])
def test_an_old_reading_claims_neither_online_nor_offline_but_keeps_versions_and_graph(written, read):
    with world() as w:
        t = int(w.now - 900)
        d = collect(
            put(
                w,
                {
                    "delta-box": entry(w.now, age=read, claude="2.1.3"),
                    "gamma-box": entry(w.now, age=read, claude="2.1.3", points=[[t, 40, None, 50, None, 300]]),
                    "alpha-box": entry(w.now, age=read, online=False),
                },
                age=written,
            ),
            w,
        )
    assert card(d, "delta-box")["online"] is False and card(d, "gamma-box")["online"] is None  # today's answers
    assert card(d, "alpha-box")["online"] is True
    assert rows(d, "gamma-box") == [("claude code", "2.1.3", "update", "2.1.5")]
    assert card(d, "gamma-box")["health"]["points"] == [[t, 40, None, 50, None, 300]]
    assert d["machines"]["readings"] == {"state": "stale" if written > 600 else "ok", "at": int(w.now - written)}


def test_an_old_reading_does_not_replace_what_a_live_puller_says():
    with world() as w:
        d = collect(put(w, {"alpha-box": entry(w.now, age=900, claude="1.0.0", sala="abc1234")}, age=900), w)
    assert rows(d, "alpha-box")[0] == ("claude code", "2.1.5", "latest", "2.1.5")
    assert ("sala", "abc1234", "unknown", "") in rows(d, "alpha-box")


def test_a_stale_reading_replaces_no_row_that_has_a_version():
    with world() as w:
        before = collect(settings(w), w)
        old = entry(w.now, age=7 * 86400, claude="1.0.0")
        d = collect(put(w, {"delta-box": old, "eps-host": old}, age=7 * 86400), w)
    for name in ("delta-box", "eps-host"):
        assert card(d, name)["rows"] == card(before, name)["rows"]


def test_a_version_that_cannot_be_encoded_is_left_out():
    with world() as w:
        d = collect(put(w, {"gamma-box": entry(w.now, claude="2.1.\ud800", sala="abc1234")}), w)
    json.dumps(d, ensure_ascii=False).encode("utf-8")  # as the route sends it
    assert rows(d, "gamma-box") == [("sala", "abc1234", "unknown", "")]


def test_a_machine_offline_for_long_shows_when_it_was_last_seen():
    with world() as w:
        seen = int(w.now - 40 * 86400)
        d = collect(
            put(
                w,
                {
                    "gamma-box": entry(w.now, online=False, last_seen=seen),
                    "eps-host": entry(w.now, online=False, last_seen=int(w.now - 3600)),
                },
            ),
            w,
        )
    assert card(d, "gamma-box")["unseen"] == seen and card(d, "eps-host")["unseen"] is None


def test_the_points_feed_the_graph_beside_this_boxs_own_and_merge_no_cards():
    with world() as w:
        t = int(w.now)
        (w.root / "health").mkdir()
        (w.root / "health" / "gamma-box.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "side": "linux",
                    "points": [[t - 3000, 1, None, 2, None, 300], [t - 600, 9, None, 9, None, 300]],
                }
            )
        )
        points = [[t - 300, 5, 1.0, 6, 0.0, 300], [t - 600, 3, None, 4, None, 300]]
        s = put(w, {"gamma-box": entry(w.now, points=points)})
        d = collect(s, w)
        assert M.last_reading(s, ["gamma-box"]) is None
    assert [p[1] for p in card(d, "gamma-box")["health"]["points"]] == [1, 3, 5]


def test_a_missing_versions_file_does_not_hide_what_the_readings_fill():
    with world() as w:
        (w.state / "site" / "versions.json").unlink()
        d = collect(put(w, {"gamma-box": entry(w.now, claude="2.1.3")}), w)
    assert d["machines"]["ok"] is True and card(d, "gamma-box")["online"] is True
    assert rows(d, "gamma-box") == [("claude", "2.1.3", "unknown", "")]


BAD = ["missing", "not json", "schema", "a folder", "a pipe", "too big", "no machines", "deep"]


@pytest.mark.parametrize("how", BAD)
def test_a_file_that_is_not_the_readings_is_said_and_changes_no_card(how):
    with world() as w:
        before = collect(settings(w), w)
        f = w.root / "machine-readings.json"
        if how == "a folder":
            f.mkdir()
        elif how == "a pipe":
            os.mkfifo(f)
        elif how != "missing":
            f.write_text(
                {
                    "not json": "{",
                    "schema": '{"schema": 2, "written": 1, "machines": {}}',
                    "too big": '{"schema": 1, "written": 1, "machines": {}}' + " " * M.MAX_BYTES,
                    "no machines": '{"schema": 1, "written": 1}',
                    "deep": "[" * 100000,
                }[how]
            )
        d = collect(settings(w, machine_readings_file=f), w)
    assert d["machines"]["readings"] == {"state": "broken", "at": None}
    assert d["machines"]["cards"] == before["machines"]["cards"]


def test_every_value_is_checked_and_nothing_raises():
    huge = 10**400
    with world() as w:
        t = int(w.now)
        bad = {
            "read_at": t,
            "last_seen": "x",
            "online": "yes",
            "versions": {"claude": ["1"], "sala": "<b>\n" * 100, "other": "1"},
            "points": [
                [t - 300, huge, None, 1, None, 300],
                [t - 300, 1, "x", 1, None, 300],
                [t - 300, float("nan"), None, 1, None, 300],
                [t - 300, 1, None, 2],
                "x",
                [t - 300, 7, None, 8, None, 300],
            ],
            "why": 5,
        }
        d = collect(
            put(w, {"gamma-box": bad, "alpha-box": [1], "eps-host": {}, "beta-box": {**bad, "read_at": huge}}), w
        )
    g = card(d, "gamma-box")
    assert g["online"] is None and g["health"]["points"] == [[t - 300, 7, None, 8, None, 300]]
    assert all(len(r["version"]) <= M.NAME_MAX for r in g["rows"])
    json.dumps(d, allow_nan=False)


def test_the_setting_names_the_file(monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_WEB_MACHINE_READINGS", str(tmp_path / "r.json"))
    assert Settings().machine_readings_file == tmp_path / "r.json"
    monkeypatch.delenv("SALA_WEB_MACHINE_READINGS")
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    assert Settings().machine_readings_file is None


LINE = """(() => { const n = document.querySelector("#mc-read"), c = document.querySelector("#mc-grid .mc-card");
  const r = n.getBoundingClientRect();
  return { text: n.textContent, shown: n.getClientRects().length > 0, above: r.bottom <= c.getBoundingClientRect().top,
           vw: document.documentElement.clientWidth, doc: document.documentElement.scrollWidth }; })()"""


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_an_old_or_unread_readings_file_is_one_line_above_the_cards(served, browser, monkeypatch, size):
    with fleet(served, monkeypatch) as w:
        monkeypatch.setattr(served["settings"], "machine_readings_file", None)
        open_tab(served, browser, size)
        m = browser.evaluate(LINE)
        assert m["text"] == "" and not m["shown"], m
        monkeypatch.setattr(served["settings"], "machine_readings_file", put(w, {}, age=7200).machine_readings_file)
        browser.evaluate("document.querySelector('#mc-reload').click(); ''")
        wait(browser, 'document.querySelector("#mc-read").textContent', "the line about old readings")
        m = browser.evaluate(LINE)
        screenshot(browser, f"machines-readings-stale-{size['width']}.png")
        assert m["text"].startswith("Machine readings are old. Last reading: 2 h"), m
        assert m["shown"] and m["above"] and m["doc"] <= m["vw"], m
        monkeypatch.setattr(served["settings"], "machine_readings_file", w.root / "none.json")
        browser.evaluate("document.querySelector('#mc-reload').click(); ''")
        wait(
            browser,
            'document.querySelector("#mc-read").textContent.startsWith("Could not")',
            "the line about unread readings",
        )
        assert browser.evaluate(LINE)["text"] == "Could not read the machine readings."
