"""The Overview's Machines tab, server side (machines.py, GET /api/machines): the machine cards, read from the
files stackshot, the fleet and machine-follow write. Nothing here calls GitHub, ssh or a machine, and no test reads this box's real files:
a made-up fleet is written to a temporary folder (machines_world.py) and removed when the test ends.

What a wrong answer costs: a machine missing or in the wrong place (a new machine that needs a change to this app, a host drawn twice), a version
row that says "latest" when the machine is behind or shows the fleet's old reading over a live one, a failed update that never reaches the
page, a "follows" line that is guessed instead of read, a credential or file path in an answer, a footer date that is not the reading's own
time, or a missing file turning the tab into a 500 instead of a section that says "no reading yet".
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from machines_world import FOLLOWED_AT, TOML, list_file, machine_json, settings, update, world
from sala_web import machines as M
from sala_web.app import create_app
from sala_web.config import Settings


def collect(w, toml=None, **over) -> dict:
    return M.collect(settings(w, **over), toml=TOML if toml is None else toml, now=w.now)


def card(d: dict, name: str) -> dict:
    return next(c for c in d["machines"]["cards"] if c["name"] == name)


def rows(d: dict, name: str) -> list[tuple]:
    return [(r["package"], r["version"], r["state"], r["latest"]) for r in card(d, name)["rows"]]


# ── which machines, in which order ───────────────────────────────────────────
def test_the_machines_are_the_lists_in_its_order_with_no_machine_named_in_the_app():
    with world() as w:
        d = collect(w)
    assert [c["name"] for c in d["machines"]["cards"]] == ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host", "zeta-host"]
    assert [c["name"] for c in d["machines"]["cards"]].count("eps-host") == 1


def test_the_order_is_the_lists_not_the_publishers():
    with world() as w:
        d = collect(w, toml={"fleet": {"publisher_letter": "b"}})
    assert [c["name"] for c in d["machines"]["cards"]] == ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host", "zeta-host"]
    assert card(d, "beta-box")["follow"]["kind"] == "publisher"   # the publisher is the machine the others follow, whichever letter it has


def test_a_stale_ssh_hosts_key_in_the_settings_or_in_versions_json_is_ignored_and_the_list_alone_decides():
    with world() as w:
        before = collect(w)
        vf = w.state / "site" / "versions.json"
        v = json.loads(vf.read_text())
        v["ssh_hosts"] = [{"name": "eps-host", "reachable": True, "packages": {"claude code": "9.9.9"}},
                          {"name": "stale-host", "reachable": True, "packages": {"claude code": "1.0.0"}}]
        vf.write_text(json.dumps(v))
        d = collect(w, toml={"fleet": {"publisher_letter": "a"}, "machines_panel": {"ssh_hosts": ["stale-host", "solo-host", "eps-host"]}})
    assert [c["name"] for c in d["machines"]["cards"]] == [c["name"] for c in before["machines"]["cards"]]
    assert rows(d, "eps-host") == rows(before, "eps-host") == [("claude code", "2.1.1", "update", "2.1.5")]   # the fleet's row, not a host's 9.9.9


def test_a_fleet_state_name_beats_the_names_file_and_a_letter_with_no_name_is_not_a_card():
    with world() as w:
        (w.state / "clients" / "fleet" / "d" / "machine.json").write_text(json.dumps({"letter": "d", "fleet": "delta-renamed"}))
        (w.state / "clients" / "fleet" / "q").mkdir()
        (w.state / "clients" / "fleet" / "q" / "machine.json").write_text(json.dumps({"letter": "q"}))
        order = M.card_order(settings(w))
    assert [(e.name, e.letter) for e in order][:4] == [("alpha-box", "a"), ("beta-box", "b"), ("gamma-box", "c"), ("delta-renamed", "d")]
    assert "q" not in [e.letter for e in order]


def test_a_machine_the_list_names_with_no_letter_takes_the_letter_the_fleet_state_gives_it_and_keeps_its_puller_and_its_place():
    with world() as w:
        w.names.write_text(w.names.read_text().replace("delta-os\tdelta-box\td\n", "theta-os\tTheta-Box\t\ndelta-os\tdelta-box\td\n"))
        iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(w.now - 60))
        (w.state / "clients" / "fleet" / "t").mkdir()
        (w.state / "clients" / "fleet" / "t" / "machine.json").write_text(json.dumps(machine_json("t", "theta-box", checked=iso, updates=[update("claude code", False, "2026-11-04T03:00:00Z", "no space left", "2.1.0", "2.1.5")])))
        vf = w.state / "site" / "versions.json"
        v = json.loads(vf.read_text())
        v["packages"][0]["machines"]["t"], v["packages"][0]["machine_state"]["t"] = "2.1.0", "live"
        vf.write_text(json.dumps(v))
        order = M.card_order(settings(w))
        d = collect(w)
    names = [c["name"] for c in d["machines"]["cards"]]
    assert [(e.name, e.letter) for e in order][:5] == [("alpha-box", "a"), ("beta-box", "b"), ("gamma-box", "c"), ("theta-box", "t"), ("delta-box", "d")]
    assert names.count("theta-box") == 1 and names.index("theta-box") == 3     # one card, in the list's position
    assert online(d, "theta-box") is True                                      # its machine.json check-in, a minute old
    assert rows(d, "theta-box") == [("claude code", "2.1.0", "update", "2.1.5")]
    assert card(d, "theta-box")["alert"] is True and card(d, "theta-box")["alerts"]   # its failed update reaches the card


# ── the version rows and their merge ─────────────────────────────────────────
def test_the_fleet_rows_say_latest_update_or_offline_by_the_numbers_and_the_pullers_state():
    with world() as w:
        d = collect(w)
    assert rows(d, "alpha-box") == [("claude code", "2.1.5", "latest", "2.1.5"), ("gbrain", "0.5.0", "update", "0.6.0")]   # a package of the publisher alone shows there
    assert rows(d, "beta-box") == [("claude code", "2.1.2", "update", "2.1.5")]                                                # and not on another machine
    assert rows(d, "delta-box") == [("claude code", "2.1.5", "offline", "2.1.5")]                                               # its puller is not checking in
    assert rows(d, "gamma-box") == []


def test_a_machine_with_a_letter_shows_the_fleets_row_and_one_with_none_shows_no_row():
    with world() as w:
        d = collect(w)
    assert rows(d, "eps-host") == [("claude code", "2.1.1", "update", "2.1.5")]
    assert rows(d, "zeta-host") == []


def test_the_version_compare_is_numeric_and_an_unreadable_one_is_not_behind():
    assert M._behind("1.9.0", "1.10.0") is True and M._behind("1.10.0", "1.9.0") is False and M._behind("x", "1.0") is False and M._behind("1.0", "") is False



# ── the list's order, retired machines, online and versions (the list beside the puller) ──────────
def listed(name: str, now: float, age: float = 0.0, online=True, versions=None) -> dict:
    """One entry of the heartbeat's machines.json as the tab reads it: the name and the three readings."""
    return {"name": name, "online": online, "versions": {} if versions is None else versions, "checked": int(now - age)}


def online(d: dict, name: str):
    return card(d, name)["online"]


def test_a_retired_machine_is_no_card_whatever_its_old_state_says_and_a_machine_known_by_name_alone_is_one():
    with world() as w:
        w.names.write_text(w.names.read_text() + "# g = ghost-box, retired (its letter stays reserved)\nold-os\told-box\th\tretired\n")
        list_file(w, "a", [listed("ghost-box", w.now, online=True)])
        for letter, name in (("g", "ghost-box"), ("h", "old-box-renamed")):   # a fleet state the retired machines left behind
            (w.state / "clients" / "fleet" / letter).mkdir()
            (w.state / "clients" / "fleet" / letter / "machine.json").write_text(json.dumps({"letter": letter, "fleet": name}))
        d = collect(w)
    assert [c["name"] for c in d["machines"]["cards"]] == ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host", "zeta-host"]


def test_a_live_row_outweighs_an_old_retired_comment_of_the_same_name():
    with world() as w:
        w.names.write_text(w.names.read_text() + "# g = beta-box, retired (set up again since)\n")
        d = collect(w)
    assert "beta-box" in [c["name"] for c in d["machines"]["cards"]]


def test_a_retired_letters_old_fleet_state_never_hides_a_live_machine_of_the_same_name():
    with world() as w:
        w.names.write_text(w.names.read_text() + "# g = ghost-box, retired (its letter stays reserved)\n")
        ssh = w.names.parent / "ssh" / "fleet.conf"   # spare-box is live and has no row in the names file
        ssh.parent.mkdir(parents=True, exist_ok=True)
        ssh.write_text((ssh.read_text() if ssh.exists() else "") + "\nHost spare-box\n")
        (w.state / "clients" / "fleet" / "g").mkdir()
        (w.state / "clients" / "fleet" / "g" / "machine.json").write_text(json.dumps({"letter": "g", "fleet": "spare-box"}))
        d = collect(w)
    names = [c["name"] for c in d["machines"]["cards"]]
    assert "spare-box" in names and "ghost-box" not in names


def test_the_puller_decides_online_when_it_and_the_list_disagree():
    with world() as w:
        list_file(w, "a", [listed("alpha-box", w.now, online=False), listed("delta-box", w.now, online=True), listed("beta-box", w.now, online=None)])
        d = collect(w)
    assert online(d, "alpha-box") is True      # machine_state says live; the list says offline
    assert online(d, "delta-box") is False     # machine_state says offline since 2h; the list says online
    assert rows(d, "delta-box") == [("claude code", "2.1.5", "offline", "2.1.5")]
    assert online(d, "beta-box") is True       # the list has no reading, the puller does


def test_the_list_answers_online_only_for_a_machine_with_no_puller_and_only_while_it_is_fresh():
    with world() as w:
        list_file(w, "a", [listed("gamma-box", w.now, age=899, online=True), listed("zeta-host", w.now, age=10, online=False)])
        fresh = collect(w)
        list_file(w, "a", [listed("gamma-box", w.now, age=901, online=True)])
        stale = collect(w)
        list_file(w, "a", [])
        none = collect(w)
    assert online(fresh, "gamma-box") is True and online(fresh, "zeta-host") is False   # neither has a puller reading in this world's machine_state
    assert online(stale, "gamma-box") is None          # a list older than 900 s is unknown, never online
    assert online(none, "gamma-box") is None           # no reading at all: unknown


def test_a_list_older_than_its_age_limit_gives_neither_online_nor_versions_and_the_newest_box_reading_wins():
    with world() as w:
        list_file(w, "a", [listed("gamma-box", w.now, age=2000, online=True, versions={"claude": "9.9.9"})])
        list_file(w, "b", [listed("gamma-box", w.now, age=30, online=False)])       # a newer reading of the same machine, with no versions
        d = collect(w)
    assert online(d, "gamma-box") is False and rows(d, "gamma-box") == []             # the old versions are not taken from the old reading
    with world() as w:
        list_file(w, "a", [listed("gamma-box", w.now, age=100, online=True, versions={"claude": "2.1.9"})])
        list_file(w, "b", [listed("gamma-box", w.now, age=30, online=False)])
        d = collect(w)
    assert online(d, "gamma-box") is False and rows(d, "gamma-box") == [("claude", "2.1.9", "unknown", "")]   # versions come from the newest entry that has any


def test_the_lists_versions_fill_only_a_machine_with_none_from_a_puller_and_an_empty_list_blanks_nothing():
    with world() as w:
        before = collect(w)
        list_file(w, "a", [listed("alpha-box", w.now, versions={}), listed("beta-box", w.now, versions={"claude": "0.0.1"}), listed("eps-host", w.now, versions={"x": "1"}),
                           listed("gamma-box", w.now, versions={"claude": "2.1.9", "sala": "abc1234"})])
        d = collect(w)
    for n in ("alpha-box", "beta-box", "delta-box", "eps-host"):
        assert rows(d, n) == rows(before, n) and rows(d, n)              # the puller's rows, as before, none replaced or blanked
    assert rows(d, "gamma-box") == [("claude", "2.1.9", "unknown", ""), ("sala", "abc1234", "unknown", "")]
    assert rows(before, "gamma-box") == []


def test_the_lists_reading_is_online_at_exactly_900_s_and_unknown_at_901_s():
    with world(now=float(int(time.time()))) as w:   # a whole-second clock: `checked` is written in whole seconds
        list_file(w, "a", [listed("gamma-box", w.now, age=900, online=True)])
        edge = collect(w)
        list_file(w, "a", [listed("gamma-box", w.now, age=901, online=True)])
        past = collect(w)
    assert online(edge, "gamma-box") is True and online(past, "gamma-box") is None
    assert M.resolve_online(M.Signals(None, M.ListReading(True, {}, 900.0))) is True and M.resolve_online(M.Signals(None, M.ListReading(True, {}, 901.0))) is None


def test_resolve_online_is_the_one_rule_for_the_three_readings():
    fresh, stale = M.ListReading(True, {}, 5.0), M.ListReading(True, {}, 901.0)
    assert M.resolve_online(M.Signals(False, fresh, True)) is False and M.resolve_online(M.Signals(None, None, True)) is True and M.resolve_online(M.Signals(True, M.ListReading(False, {}, 5.0))) is True
    assert M.resolve_online(M.Signals(None, fresh)) is True and M.resolve_online(M.Signals(None, M.ListReading(None, {}, 5.0))) is None
    assert M.resolve_online(M.Signals(None, stale)) is None and M.resolve_online(M.Signals(None, M.ListReading(True, {}, None))) is None
    assert M.resolve_online(M.Signals(None, None)) is None and M.resolve_online(M.Signals(None)) is None


def test_the_pullers_check_in_is_machine_state_else_a_fresh_machine_json_within_online_minutes():
    now = 1_800_000_000.0
    pk = [{"name": "p", "machine_state": {"a": "live", "b": "offline since 2h"}}, {"name": "q", "machine_state": {"b": "offline since 1h", "c": "offline since 3h"}}]
    assert M.puller_online("a", pk, None, now, 10) is True and M.puller_online("b", pk, None, now, 10) is False and M.puller_online("c", pk, None, now, 10) is False
    iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - s))
    mj = lambda s, on=True: {"checked": iso(s), "online": {"ok": on}}
    assert M.puller_online("z", pk, mj(60), now, 10) is True          # no machine_state for z: its machine.json, checked a minute ago
    assert M.puller_online("z", pk, mj(60, False), now, 10) is False  # it says it is not online
    assert M.puller_online("z", pk, mj(660), now, 10) is False and M.puller_online("z", pk, mj(660), now, 15) is True   # 11 minutes old: past 10, within 15
    assert M.puller_online("z", pk, {"fleet": "x"}, now, 10) is None and M.puller_online("z", pk, None, now, 10) is None and M.puller_online("", pk, mj(1), now, 10) is None
    assert M.online_minutes({}) == 10 and M.online_minutes({"client": {"online_minutes": 3}}) == 3 and M.online_minutes({"client": {"online_minutes": "x"}}) == 10


def test_the_tab_reads_online_minutes_from_the_settings_and_a_missing_live_store_is_no_reading():
    with world() as w:
        (w.state / "clients" / "fleet" / "d" / "machine.json").write_text(json.dumps({"letter": "d", "fleet": "delta-box"}))
        d = collect(w, heartbeat_state_dir=None)
        assert online(d, "gamma-box") is None
        assert M.list_readings(settings(w, heartbeat_state_dir=w.live / "nowhere"), w.now) == {}
        (w.live / "a").mkdir()
        (w.live / "a" / "machines.json").write_text("not json")
        assert M.list_readings(settings(w), w.now) == {}

# ── a puller that stopped, beside sala's own newer reading ──────────
NOW = 1_800_000_000   # whole seconds, so a record and a reading can be of one instant


def puller_record(w, letter: str, fleet: str, age: float | None, ok: bool = True) -> None:
    """The machine.json of `letter`, its `checked` `age` seconds before now; no `checked` at all for None."""
    doc = machine_json(letter, fleet, online={"ok": ok})
    del doc["checked"]
    if age is not None:
        doc["checked"] = datetime.fromtimestamp(w.now - age, UTC).isoformat()
    folder = w.state / "clients" / "fleet" / letter
    folder.mkdir(exist_ok=True)
    (folder / "machine.json").write_text(json.dumps(doc))


def delta(record_age: float | None, reading_age: float = 30, reading: bool | None = True) -> dict:
    """The answer for a world where versions.json says delta-box is offline, with its record and sala's reading so old."""
    with world(now=NOW) as w:
        puller_record(w, "d", "delta-box", record_age)
        list_file(w, "a", [listed("delta-box", w.now, age=reading_age, online=reading)])
        return collect(w)


def test_a_puller_that_stopped_does_not_call_a_machine_offline_that_sala_reads_online():
    d = delta(86400)
    assert online(d, "delta-box") is True
    assert rows(d, "delta-box") == [("claude code", "2.1.5", "latest", "2.1.5")]


def test_the_same_holds_for_a_machine_whose_only_puller_reading_is_its_machine_json():
    with world(now=NOW) as w:
        puller_record(w, "c", "gamma-box", 86400, ok=False)
        silent = collect(w)
        list_file(w, "a", [listed("gamma-box", w.now, online=True)])
        read = collect(w)
    assert online(silent, "gamma-box") is False and online(read, "gamma-box") is True


def test_a_machine_that_sala_reads_offline_stays_offline():
    assert online(delta(86400, reading=False), "delta-box") is False


def test_a_running_puller_is_left_as_it_is_though_salas_reading_is_newer():
    d = delta(300)
    assert online(d, "delta-box") is False and rows(d, "delta-box")[0][2] == "offline"


def test_a_running_puller_whose_unchanged_record_keeps_an_old_time_is_not_replaced():
    with world(now=NOW) as w:   # stackshot does not rewrite machine.json for a check-in that changes only the time
        puller_record(w, "a", "alpha-box", 86400)
        list_file(w, "a", [listed("alpha-box", w.now, online=False)])
        d = collect(w)
    assert online(d, "alpha-box") is True and rows(d, "alpha-box")[0][2] == "latest"


def test_a_record_newer_than_salas_reading_or_of_the_same_instant_is_not_replaced():
    assert online(delta(700, reading_age=800), "delta-box") is False
    assert online(delta(800, reading_age=800), "delta-box") is False
    assert online(delta(801, reading_age=800), "delta-box") is True


def test_without_a_time_a_record_or_a_current_reading_the_puller_stands():
    assert online(delta(None), "delta-box") is False
    assert online(delta(86400, reading_age=901), "delta-box") is False
    assert online(delta(86400, reading=None), "delta-box") is False
    with world(now=NOW) as w:
        (w.state / "clients" / "fleet" / "d" / "machine.json").write_text("{not json")
        list_file(w, "a", [listed("delta-box", w.now)])
        unreadable = collect(w)
    assert online(unreadable, "delta-box") is False


# ── a failed update or setup ─────────────────────────────────────────────────
def test_a_failed_setup_and_a_failed_update_are_lines_in_the_card_and_mark_it_and_only_the_latest_attempt_of_a_package_counts():
    with world(now=1793775000.0) as w:     # Wed Nov 4th 2026, 10:50 +04
        d = collect(w)
    b = card(d, "beta-box")
    assert b["alert"] is True
    assert [(a["kind"], a.get("step") or a.get("what")) for a in b["alerts"]] == [("setup", "4"), ("update", "claude code")]   # gbrain failed once, then succeeded: not listed
    setup, upd = b["alerts"]
    assert setup["at"] and "TOKEN=***" in setup["reason"] and "abc123secret" not in setup["reason"]
    assert (upd["from"], upd["to"], upd["reason"]) == ("2.1.1", "2.1.2", "network down")   # the later attempt's reason
    assert all(not card(d, n)["alert"] and card(d, n)["alerts"] == [] for n in ("alpha-box", "gamma-box", "delta-box", "eps-host"))


def test_a_malformed_machine_view_has_no_alerts_and_does_not_stop_the_card():
    assert M.machine_alerts({"setup": "text", "updates": "text"}) == (None, [])
    assert M.machine_alerts({"setup": {"ok": True}, "updates": [1, {"what": ""}, {"what": "x", "ok": False}]}) == (None, [{"what": "x", "ok": False}])
    got = M.card_alerts({"updates": [{"what": "x", "ok": False, "at": "not a time"}]})[0]
    assert got["at"] is None and got["reason"] == ""


# ── a box's stackshot checkout is judged by where the box is ─────────────────
SC_OLD, SC_NEW = "c" * 40, "d" * 40
CK_FAILED = {"what": "stackshot checkout", "ok": False, "at": "2026-11-06T00:00:00Z", "reason": "the server's commit is not on origin",
             "from": SC_OLD[:12], "to": SC_NEW[:12]}


def test_a_failed_checkout_attempt_is_red_only_while_the_box_is_elsewhere_and_clears_when_its_commit_matches_the_servers():
    elsewhere = {"updates": [CK_FAILED], "stackshot": SC_OLD}
    assert M.machine_alerts(elsewhere, SC_NEW)[1] == [CK_FAILED]                              # the box is elsewhere: red
    at_server = {**elsewhere, "stackshot": SC_NEW}
    assert M.machine_alerts(at_server, SC_NEW) == (None, [])                                  # the box got to the server's commit another way: clear, nothing re-run
    assert M.machine_alerts({**elsewhere, "stackshot": SC_NEW.upper()}, SC_NEW)[1] == []      # case does not matter
    assert M.machine_alerts(at_server, SC_OLD)[1] == [CK_FAILED]                              # the server moved on: red again until the box catches up
    assert M.machine_alerts(elsewhere, "")[1] == [CK_FAILED]                                  # the server's commit unknown: the last attempt decides
    assert M.machine_alerts(elsewhere)[1] == [CK_FAILED]                                      # the server argument is optional
    assert M.machine_alerts({"updates": [CK_FAILED]}, SC_NEW)[1] == [CK_FAILED]              # the box reports no commit: the last attempt decides
    assert M.machine_alerts({"updates": [CK_FAILED], "stackshot": ["x"]}, SC_NEW)[1] == [CK_FAILED]   # a malformed commit is no commit
    assert M.machine_alerts({"stackshot": SC_NEW, "updates": [dict(CK_FAILED, ok=True)]}, SC_NEW)[1] == []
    assert M.machine_alerts({"stackshot": SC_NEW, "updates": []}, SC_NEW) == (None, [])      # no attempt, nothing to drop


def test_only_the_checkout_is_judged_by_commit_other_packages_and_the_setup_run_keep_their_last_attempt():
    other = {"what": "stackshot puller", "ok": False, "at": "2026-11-06T00:00:00Z", "reason": "x", "from": "5", "to": "6"}
    m = {"stackshot": SC_NEW, "updates": [CK_FAILED, other], "setup": {"ok": False, "step": 2, "at": "2026-11-06T00:00:00Z", "reason": "r"}}
    setup, ups = M.machine_alerts(m, SC_NEW)
    assert setup is not None and ups == [other]


def test_a_reload_failure_of_the_commit_the_box_runs_now_stays_red_and_an_older_one_clears_with_the_match():
    reload_here = dict(CK_FAILED, reason="reload failed: the new code did not start")       # `to` is the commit the box is at now
    assert M.machine_alerts({"stackshot": SC_NEW, "updates": [reload_here]}, SC_NEW)[1] == [reload_here]   # at the server's commit but not running it: red
    older = dict(reload_here, to=SC_OLD[:12])
    assert M.machine_alerts({"stackshot": SC_NEW, "updates": [older]}, SC_NEW)[1] == []     # the failed reload was of an older commit: clear
    assert M.machine_alerts({"stackshot": SC_OLD, "updates": [older]}, SC_NEW)[1] == [older]   # not at the server's commit: red either way


def test_the_servers_commit_is_read_from_the_advertised_commit_file_and_anything_else_is_unknown(tmp_path):
    f = tmp_path / "clients" / "advertised-commit"
    assert M.server_commit(tmp_path) == "" and M.server_commit(None) == ""                   # no file
    f.parent.mkdir()
    f.write_text(SC_NEW + "\n")
    assert M.server_commit(tmp_path) == SC_NEW
    f.write_text(SC_NEW.upper() + "\n")
    assert M.server_commit(tmp_path) == SC_NEW
    for bad in ("", "not a commit\n", SC_NEW[:12] + "\n", SC_NEW + "\n" + SC_NEW + "\n", SC_NEW + "x\n", "z" * 40 + "\n"):
        f.write_text(bad)
        assert M.server_commit(tmp_path) == "", bad
    f.write_bytes(b"\xff\xfe\x00")
    assert M.server_commit(tmp_path) == ""                                                    # not text
    f.write_text("a" * 5000)
    assert M.server_commit(tmp_path) == ""                                                    # oversized


def test_the_card_goes_red_and_clears_by_itself_as_the_boxes_commit_and_the_servers_meet_and_the_tab_only_reads():
    with world(now=1793775000.0) as w:
        mj = w.state / "clients" / "fleet" / "c" / "machine.json"
        adv = w.state / "clients" / "advertised-commit"
        mj.parent.mkdir(parents=True, exist_ok=True)

        def write(box_commit, server, updates=(CK_FAILED,)):
            mj.write_text(json.dumps({"letter": "c", "fleet": "gamma-box", "stackshot": box_commit, "updates": list(updates)}))
            if server is None:
                adv.unlink(missing_ok=True)
            else:
                adv.write_text(server + "\n")
            return card(collect(w), "gamma-box")

        red = write(SC_OLD, SC_NEW)
        assert red["alert"] is True and [(a["kind"], a["what"], a["to"]) for a in red["alerts"]] == [("update", "stackshot checkout", SC_NEW[:12])]
        assert "is not on origin" in red["alerts"][0]["reason"]
        green = write(SC_NEW, SC_NEW)
        assert green["alert"] is False and green["alerts"] == []                               # the failed attempt is still on record; the card no longer shows it
        assert write(SC_NEW, SC_OLD)["alert"] is True                                           # the server moved on
        assert write(SC_NEW, None)["alert"] is True                                             # no advertised-commit file: the last attempt decides
        assert write(SC_NEW, SC_NEW, [dict(CK_FAILED, reason="reload failed: boom")])["alert"] is True
        before = sorted(str(p.relative_to(w.root)) + str(p.stat().st_mtime_ns) for p in w.root.rglob("*") if p.is_file())
        collect(w)
        after = sorted(str(p.relative_to(w.root)) + str(p.stat().st_mtime_ns) for p in w.root.rglob("*") if p.is_file())
        assert before == after                                                                  # read-only, as the rest of the tab


# ── how a machine stays current ──────────────────────────────────────────────
def test_the_last_line_is_read_from_the_follow_list_and_its_records_never_written_into_the_app():
    with world() as w:
        d = collect(w)
    f = {c["name"]: c["follow"] for c in d["machines"]["cards"]}
    assert f["alpha-box"]["kind"] == "publisher"
    for n in ("beta-box", "delta-box"):
        assert f[n] == {"kind": "self", "source": "", "at": None}
    assert f["gamma-box"] == {"kind": "unreported", "source": "", "at": None}   # nothing has reported on it
    assert f["eps-host"] == {"kind": "follows", "source": "alpha-box", "at": FOLLOWED_AT}
    assert f["zeta-host"] == {"kind": "follows", "source": "alpha-box", "at": None}   # listed, never followed


def test_a_machine_only_the_names_list_holds_is_a_card_that_claims_nothing_it_was_not_told():
    with world() as w:
        w.names.write_text(w.names.read_text() + "theta-os\ttheta-box\t-\n")
        bare = collect(w)
        list_file(w, "a", [{"name": "theta-box", "online": True, "versions": {}, "checked": int(w.now)}])
        seen = collect(w)
    assert [c["name"] for c in bare["machines"]["cards"]].count("theta-box") == 1
    assert card(bare, "theta-box") == {"name": "theta-box", "online": None, "alert": False, "rows": [], "alerts": [],
                                       "follow": {"kind": "unreported", "source": "", "at": None}, "health": None,
                                       "why": dict.fromkeys(("claude", "sala", "figures"), "no_reading"),
                                       "unseen": None}
    got = card(seen, "theta-box")   # the list's reading says the machine is reachable and nothing more
    assert (got["online"], got["rows"], got["follow"]["kind"]) == (True, [], "unreported")


def test_a_follow_list_that_cannot_be_read_says_so_rather_than_guessing_and_the_publisher_still_reads_as_one():
    with world() as w:
        w.follow.write_text("this is [not toml")
        d = collect(w)
    f = {c["name"]: c["follow"] for c in d["machines"]["cards"]}
    assert f["alpha-box"]["kind"] == "publisher"
    assert f["eps-host"]["kind"] == f["beta-box"]["kind"] == "unknown"


def test_the_source_is_the_lists_run_on_and_a_machines_own_run_on_makes_it_the_one_the_others_follow(tmp_path):
    f = M.follow_line("m1", "pub", {"run_on": "src", "machines": {"m1": {}}}, tmp_path)
    assert f["source"] == "src" and f["kind"] == "follows"
    assert M.follow_line("src", "pub", {"run_on": "src", "machines": {}}, tmp_path)["kind"] == "publisher"
    assert M.follow_line("m2", "pub", {"machines": {"m2": {"run_on": "m2"}}}, tmp_path)["kind"] == "publisher"
    assert M.follow_line("m3", "pub", {"machines": {"m3": {}}}, tmp_path)["source"] == "pub"   # no run_on in the list: the publisher it is
    (tmp_path / "m4.json").write_text(json.dumps({"at_epoch": FOLLOWED_AT}))
    assert M.follow_line("m4", "pub", {"run_on": "src", "machines": {"m4": {}}}, tmp_path)["at"] == FOLLOWED_AT
    (tmp_path / "m5.json").write_text("{not json")
    assert M.follow_line("m5", "pub", {"run_on": "src", "machines": {"m5": {}}}, tmp_path)["at"] is None
    assert M.follow_line("../x", "pub", {"run_on": "src", "machines": {"../x": {}}}, tmp_path)["at"] is None   # a name is never a path


# ── no reading yet ───────────────────────────────────────────────────────────
def test_a_missing_versions_file_makes_the_machines_section_say_no_reading_and_the_footer_has_no_time():
    with world() as w:
        (w.state / "site" / "versions.json").unlink()
        d = collect(w)
    assert d["machines"]["ok"] is False and d["machines"]["cards"] == [] and d["updated"] is None


def test_nothing_named_anywhere_is_no_machines_and_no_path_set_is_no_reading_not_an_error():
    with world() as w:
        d = collect(w, toml={}, fleet_names_file=None, follow_machines_file=None, stackshot_state=w.state / "nowhere")
    assert d["machines"]["ok"] is False and d["updated"] is None
    with world() as w:
        (w.state / "clients" / "fleet" / "a" / "machine.json").write_text("{broken")
        d = collect(w)
    assert d["machines"]["ok"] is True and card(d, "alpha-box")["alerts"] == [] and card(d, "alpha-box")["name"] == "alpha-box"   # a broken machine.json is skipped, never raised


def test_a_state_file_over_the_size_cap_is_not_read(tmp_path):
    big = tmp_path / "big.json"
    big.write_text(json.dumps({"x": "y" * (M.MAX_BYTES + 10)}))
    assert M._json(big) is None and M._json(None) is None and M._json(tmp_path / "missing.json") is None


@pytest.mark.parametrize("how", ["not named", "missing", "unreadable", "no rows"])
def test_a_names_file_that_gives_no_rows_is_said_and_the_cards_of_the_fleet_state_stay(how):
    with world() as w:
        over = {}
        if how == "not named":
            over["fleet_names_file"] = None
        elif how == "missing":
            w.names.unlink()
        elif how == "unreadable":
            w.names.write_bytes(b"\xff\xfe not text\n")
        else:
            w.names.write_text("# os hostname, fleet name, board letter\n")
        d = collect(w, **over)
        (w.state / "site" / "versions.json").unlink()
        unwritten = collect(w, **over)
    assert d["machines"]["listUnread"] is True and unwritten["machines"]["listUnread"] is True
    assert {"alpha-box", "beta-box", "delta-box"} <= {c["name"] for c in d["machines"]["cards"]}
    assert str(w.root) not in json.dumps(d)


def test_a_names_file_with_rows_is_not_said_to_be_unread():
    with world() as w:
        d = collect(w)
    assert d["machines"]["listUnread"] is False


# ── what the answer carries ──────────────────────────────────────────────────
def test_the_answer_carries_no_token_no_session_id_and_no_path_and_no_runner_section():
    with world() as w:
        d = collect(w)
        text = json.dumps(d)
        for secret in ("11111111-2222-4333-8444-555555555555", "secret-session-name", "abc123secret", str(w.root), "machine.json"):
            assert secret not in text, secret
        assert set(d) == {"generated", "tzLabel", "updated", "machines"}        # sala reads no runner file: the answer has no "runners" key
        assert "runners" not in d and "runner" not in text.lower()


def test_the_age_is_the_versions_files_own_time_and_a_time_label_is_the_zone_not_a_literal():
    with world(now=1793775000.0) as w:
        d = collect(w)
    assert d["generated"] == 1793775000.0 and d["updated"] == 1793775000.0 - 240 and d["tzLabel"] == "+04"


# ── the route and the settings ───────────────────────────────────────────────
def test_the_route_answers_json_with_no_store_and_never_a_500_when_nothing_exists(tmp_path):
    s = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "st")     # the autouse fixture points every path at a place that does not exist
    r = TestClient(create_app(s)).get("/api/machines")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["machines"]["ok"] is False and "runners" not in d and d["updated"] is None


def test_the_route_serves_the_worlds_answer_and_only_reads(tmp_path):
    with world() as w:
        before = sorted(str(p.relative_to(w.root)) + str(p.stat().st_mtime_ns) for p in w.root.rglob("*") if p.is_file())
        s = settings(w, socket=tmp_path / "s.sock", state_dir=tmp_path / "st")
        client = TestClient(create_app(s))
        d = client.get("/api/machines").json()
        assert [c["name"] for c in d["machines"]["cards"]][:2] == ["alpha-box", "beta-box"] and "runners" not in d
        assert client.post("/api/machines").status_code in (404, 405)
        after = sorted(str(p.relative_to(w.root)) + str(p.stat().st_mtime_ns) for p in w.root.rglob("*") if p.is_file())
    assert before == after                                                   # nothing written, nothing touched


def test_the_settings_find_the_files_from_stackshots_own_settings_file_and_the_environment(tmp_path, monkeypatch):
    for v in ("SALA_WEB_STACKSHOT_STATE", "SALA_WEB_FLEET_NAMES", "SALA_WEB_MACHINE_FOLLOW_MACHINES", "SALA_WEB_MACHINE_FOLLOW_STATE"):
        monkeypatch.delenv(v)
    cfg, home = tmp_path / "config", tmp_path / "state-home"
    (cfg / "stackshot").mkdir(parents=True)
    (cfg / "stackshot" / "stackshot.toml").write_text(f'[paths]\nstate = "{tmp_path}/ss-state"\nfleet_names = "{tmp_path}/hub/ops/fleet-names.tsv"\n')
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setenv("XDG_STATE_HOME", str(home))
    s = Settings()
    assert s.stackshot_state == tmp_path / "ss-state" and s.fleet_names_file == tmp_path / "hub" / "ops" / "fleet-names.tsv"
    assert s.follow_machines_file == tmp_path / "hub" / "ops" / "claude" / "machine-follow" / "machines.toml"   # beside the names file's folder
    assert s.follow_state_dir == home / "machine-follow"
    monkeypatch.setenv("SALA_WEB_STACKSHOT_STATE", str(tmp_path / "other"))
    monkeypatch.setenv("SALA_WEB_MACHINE_FOLLOW_MACHINES", str(tmp_path / "m.toml"))
    s = Settings()
    assert s.stackshot_state == tmp_path / "other" and s.follow_machines_file == tmp_path / "m.toml"
    (cfg / "stackshot" / "stackshot.toml").unlink()
    monkeypatch.delenv("SALA_WEB_STACKSHOT_STATE")
    monkeypatch.delenv("SALA_WEB_MACHINE_FOLLOW_MACHINES")
    s = Settings()
    assert s.stackshot_state == home / "stackshot" and s.fleet_names_file is None and s.follow_machines_file is None   # no settings file: the XDG default, no names


# ── the page ─────────────────────────────────────────────────────────────────
STATIC = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static"


def test_the_page_has_the_machines_panel_its_files_and_the_hash_registered_in_app_js():
    import re
    html = (STATIC / "index.html").read_text()
    assert 'id="ov-machines"' in html and 'id="mc-reload"' in html and 'href="static/machines.css?v={{sv}}"' in html and 'src="static/machines.js?v={{v}}"' in html
    js = (STATIC / "app.js").read_text()
    assert "machinesHash" in js and "machines.start()" in js and "machines.stop()" in js
    assert 'const view = SalaAddress.read(a) ||' in js and 'go(view)' in js                                   # a click on the menu's link is sala's own (go)
    fixture_names = "alpha-box|beta-box|example-org"   # the fixture machines and organization of this suite: the page's own files carry no machine or organization name
    assert not re.search(fixture_names, (STATIC / "machines.js").read_text() + (STATIC / "machines.css").read_text()), "no machine or owner is named in the page"


def test_every_machines_css_rule_is_scoped_to_its_panel_and_the_page_never_names_a_machine():
    import re
    css = (STATIC / "machines.css").read_text()
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    def top_level_commas(text: str) -> list[str]:   # a selector list split at its own commas, not the ones inside :is(…)
        out, depth, cur = [], 0, ""
        for ch in text:
            depth += (ch == "(") - (ch == ")")
            if ch == "," and depth == 0:
                out.append(cur.strip())
                cur = ""
            else:
                cur += ch
        return out + [cur.strip()]
    selectors = [s for chunk in re.findall(r"(?:^|[{}])\s*([^{}@][^{}]*)\{", body) for s in top_level_commas(chunk)]
    assert len(selectors) > 20 and all(s.startswith("#ov-machines") for s in selectors), [s for s in selectors if not s.startswith("#ov-machines")]
    assert "grid-template-columns: minmax(0, 1fr)" in css   # one card to a row at every width
    assert "overflow-x" not in css and "min-width: 0" in css


# ── one card per OS install, and the owner's order ──────────

def sampled(w, name: str, mid: str, ago: float = 60, boot: str = "boot-1", points: list | None = None) -> None:
    """The machine's health file under `name`, as lib/machinehealth.py writes it, last read `ago` seconds before the world's now."""
    folder = w.root / "health"
    folder.mkdir(exist_ok=True)
    last = {"t": int(w.now - ago), "boot": boot, "mid": mid, "total": 1, "busy": 1, "mem": 1.0}
    (folder / f"{name}.json").write_text(json.dumps({"schema": 1, "side": "linux", "last": last, "points": points or []}))


def names(d: dict) -> list[str]:
    return [c["name"] for c in d["machines"]["cards"]]


def point(at: float, cpu: float) -> list:
    return [int(at), cpu, 0.0, 1.0, 0.0, 300]


def test_two_names_with_one_install_id_are_one_card_under_the_present_name_with_both_histories():
    with world() as w:
        old, new = point(w.now - 7200, 5.0), point(w.now - 300, 9.0)
        sampled(w, "zeta-host", "one", ago=7000, points=[old])   # an old name the follow list still holds
        sampled(w, "eps-host", "one", points=[new])
        d = collect(w)
        kept = (w.root / "health" / "zeta-host.json").is_file()
    assert names(d) == ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host"]
    assert card(d, "eps-host")["health"]["points"] == [old, new] and card(d, "eps-host")["online"] is True
    assert kept                                                  # its recorded data stays in the file


def test_a_card_named_by_the_name_with_the_older_file_still_draws_the_newer_files_points():
    with world() as w:
        old, new = point(w.now - 7200, 5.0), point(w.now - 300, 9.0)
        sampled(w, "eps-host", "one", ago=7000, points=[old])   # the card's name, not read since the rename
        sampled(w, "zeta-host", "one", points=[new])
        d = collect(w)
    assert card(d, "eps-host")["health"]["points"] == [old, new]


def test_two_installs_stay_two_cards_and_so_does_a_copied_install_answering_from_two_boots():
    with world() as w:
        sampled(w, "eps-host", "one")
        sampled(w, "zeta-host", "two")
        different = collect(w)
        sampled(w, "zeta-host", "one", boot="boot-2")
        copied = collect(w)
    assert "zeta-host" in names(different) and "zeta-host" in names(copied)


def test_a_reused_letter_leaves_the_old_name_off_the_page():
    with world() as w:
        folder = w.state / "clients" / "fleet" / "c"
        folder.mkdir()
        (folder / "machine.json").write_text(json.dumps(machine_json("c", "former-box")))
        sampled(w, "gamma-box", "new-install")
        sampled(w, "former-box", "old-install", ago=90000)
        d = collect(w)
    assert "former-box" not in names(d) and "gamma-box" in names(d) and len(names(d)) == 6


def test_a_health_reading_just_taken_replaces_a_stopped_pullers_record_and_not_a_running_pullers():
    with world(now=NOW) as w:
        sampled(w, "delta-box", "d", ago=60)
        running = collect(w)
        puller_record(w, "d", "delta-box", 86400)
        stopped = collect(w)
        sampled(w, "delta-box", "d", ago=3600)
        earlier = collect(w)
    assert online(running, "delta-box") is False and rows(running, "delta-box")[0][2] == "offline"
    assert online(stopped, "delta-box") is True and rows(stopped, "delta-box")[0][2] == "latest"
    assert online(earlier, "delta-box") is False


def test_the_saved_order_rules_a_rename_keeps_its_place_and_a_new_machine_goes_to_the_bottom():
    with world() as w:
        sampled(w, "zeta-host", "one", ago=7000)
        sampled(w, "eps-host", "one")
        saved = ["zeta-host", "delta-box", "alpha-box"]        # saved while the fifth machine went by its old name
        d = M.collect(settings(w), toml=TOML, now=w.now, saved_order=saved)
    assert names(d) == ["eps-host", "delta-box", "alpha-box", "beta-box", "gamma-box"]


def test_a_saved_order_from_the_release_before_is_kept_and_new_machines_and_devices_go_to_the_end(monkeypatch):
    """The prefs file as the earlier page wrote it (card names; one machine under its OS hostname, which the list calls
    differently), then a machine added in the middle of the names file and a device no file names: the saved cards stay
    as they are, the new machine comes after them, and reading writes nothing."""
    saved = ["zeta-host", "eps-os", "beta-box", "alpha-box", "delta-box", "gamma-box"]
    held = ["zeta-host", "eps-host", "beta-box", "alpha-box", "delta-box", "gamma-box"]
    nodes: dict = {}
    monkeypatch.setattr(M._machines_lib(), "tailnet_status", lambda *a, **k: {"Peer": dict(nodes)})
    with world() as w:
        s = settings(w, state_dir=w.root / "app", claude_dir=w.root / "claude")
        s.state_dir.mkdir(exist_ok=True)
        prefs = s.state_dir / "prefs.json"
        prefs.write_text(json.dumps({"machineOrder": saved}))
        with TestClient(create_app(s), base_url="http://localhost") as c:
            def read() -> dict:
                return c.get("/api/machines").json()["machines"]

            before = [x["name"] for x in read()["cards"]]
            w.names.write_text(w.names.read_text().replace("beta-os\t", "new-os\taaa-box\tf\nbeta-os\t"))
            nodes["1"] = {"HostName": "aaa-device", "DNSName": "aaa-device.example.invalid.", "OS": "linux",
                          "Online": True}
            after = read()
        assert json.loads(prefs.read_text())["machineOrder"] == saved
    assert before == held
    assert [x["name"] for x in after["cards"]] == [*held, "aaa-box"]
    assert [x["name"] for x in after["new"]] == ["aaa-device"]   # the page draws these under the cards


def test_api_machines_answers_in_the_order_saved_with_put_api_prefs():
    with world() as w:
        s = settings(w, state_dir=w.root / "app", claude_dir=w.root / "claude")
        with TestClient(create_app(s), base_url="http://localhost") as c:
            assert c.put("/api/prefs", json={"machineOrder": ["delta-box", "alpha-box"]}).status_code == 200
            got = [x["name"] for x in c.get("/api/machines").json()["machines"]["cards"]]
    assert got[:3] == ["delta-box", "alpha-box", "beta-box"]
