"""The "Waiting for an answer" panel as a view of the open promise records (promiserows.py, promisewatch.py, chatpage.panel).

Held here: the panel lists records only (a prompt alone is no row); a record closes only when the chat drew a store line that carries `kept:<its id>`, once; a reply
stored and not drawn closes nothing; a later request and several partial replies leave the earlier promise open; a marked answer the page never reported drawn closes the
record from the store after the fallback time; a record with no answer stays open however old and its lead is told exactly once, a restart included. All names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatpage as CP
from sala_web import chatrendered as RN
from sala_web import chatstore as CS
from sala_web import promiserows
from sala_web import promises as PM
from sala_web import promisewatch as PWA

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
import promise_lead  # noqa: E402

NAME = "demo-chat"
MIN = 60_000
T = 1_800_000_000_000
HOUR = 60 * MIN


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def root(tmp_path):
    d = tmp_path / "state"
    d.mkdir()
    return d


def ask(root, text, at):
    return CS.append(root, NAME, frm="user", to=NAME, body=text, ts_ms=at)


def promise(root, at, text="[pre-answer] Looking. Back soon."):
    return CS.write_reply(root, NAME, text, ts_ms=at)


def result(root, at, *records):
    marker = "" if not records else " <!-- kept:" + ",".join("q:" + r for r in records) + " -->"
    return CS.write_reply(root, NAME, "[answer] Here it is." + marker, ts_ms=at)


def draw(root, *ids):
    RN.record(root, NAME, [{"id": i, "kind": "assistant", "text": "shown"} for i in ids])


def panel(root, tmp_path, now=T + MIN):
    return CP.panel(root, NAME, None, tmp_path / "projects", "Rowan", now, {})


def reconcile(root, tmp_path, now=T + MIN):
    return PWA.reconcile(root, NAME, None, tmp_path / "projects", "Rowan", {}, now)


def by_id(root):
    return {r["id"]: r for r in PM.all_records(root)}


def test_a_prompt_with_no_promise_is_no_row(root, tmp_path):
    ask(root, "please check the demo build", T)
    CS.write_reply(root, NAME, "[answer] It passes.", ts_ms=T + 1)
    assert panel(root, tmp_path) == []


def test_a_later_request_leaves_the_earlier_one_open_and_each_goes_to_its_own_prompt(root, tmp_path):
    a = ask(root, "> quoted words\ncheck the demo build", T)
    first = promise(root, T + 1000)
    b = ask(root, "and draw slide four", T + 5 * MIN)
    promise(root, T + 5 * MIN + 1000)
    (row,) = panel(root, tmp_path, T + 6 * MIN)
    assert row["n"] == 2 and row["sent"] == (T + 1000) // 1000      # the open time of the oldest record
    assert [(r["text"], r["mid"]) for r in row["reqs"]] == [("and draw slide four", b), ("check the demo build", a)]
    assert by_id(root)[first]["state"] == PM.OPEN


def test_partial_replies_without_the_mark_close_nothing(root, tmp_path):
    ask(root, "check the demo build", T)
    rid = promise(root, T + 1000)
    parts = [CS.write_reply(root, NAME, f"[answer] Part {n}.", ts_ms=T + 2000 + n) for n in range(3)]
    draw(root, rid, *parts)
    assert reconcile(root, tmp_path) == 0 and by_id(root)[rid]["state"] == PM.OPEN
    assert [r["state"] for r in panel(root, tmp_path)] == ["working"]


def test_a_kept_reply_stored_and_not_drawn_keeps_the_row_and_drawing_it_closes_once(root, tmp_path):
    ask(root, "check the demo build", T)
    rid = promise(root, T + 1000)
    done = result(root, T + 2000, rid)
    assert reconcile(root, tmp_path) == 0
    assert [r["state"] for r in panel(root, tmp_path)] == ["arrived"]
    draw(root, done)
    assert reconcile(root, tmp_path, T + MIN) == 1
    rec = by_id(root)[rid]
    assert (rec["state"], rec["why"], rec["closed_by"], rec["closed_at"]) == (PM.CLOSED, PM.SHOWN, done, T + MIN)
    assert panel(root, tmp_path) == []
    assert reconcile(root, tmp_path, T + 2 * MIN) == 0 and by_id(root)[rid] == rec


def test_an_answer_in_the_record_that_was_never_reported_drawn_closes_it_after_the_fallback_time_with_its_id(root, tmp_path):
    ask(root, "check the demo build", T)
    rid = promise(root, T)
    done = result(root, T + 1000, rid)
    sent = []
    send = lambda session, text: sent.append(session) or 0
    PWA.expire(root, T + 1000 + HOUR - 1, HOUR, send)
    assert by_id(root)[rid]["state"] == PM.OPEN
    PWA.expire(root, T + 1000 + HOUR, HOUR, send)
    rec = by_id(root)[rid]
    assert (rec["state"], rec["why"], rec["closed_by"], sent) == (PM.CLOSED, PM.FROM_RECORD, done, [])
    assert panel(root, tmp_path, T + 2 * HOUR) == []


def test_an_answer_kept_back_from_the_chat_closes_nothing_and_alerts_nobody(root):
    rid = promise(root, T)
    done = result(root, T + 1000, rid)
    sent = []
    PWA.expire(root, T + 100 * HOUR, HOUR, lambda s, t: sent.append(s) or 0, held=lambda session: frozenset([done]))
    assert by_id(root)[rid]["state"] == PM.OPEN and sent == []


def test_a_record_with_no_answer_stays_open_however_old_and_the_lead_is_told_once_across_restarts(root, tmp_path):
    ask(root, "check the demo build", T)
    rid = promise(root, T)
    result(root, T + 1000)      # a reply without the mark answers no promise
    sent = []
    send = lambda session, text: sent.append((session, text)) or 0
    PWA.expire(root, T + HOUR - 1, HOUR, send)
    assert sent == []
    for later in (0, 1, 20, 90, 30 * 24 * 60):      # a restart is another call over the same files
        PWA.expire(root, T + HOUR + later * MIN, HOUR, send)
    assert [s for s, _ in sent] == [NAME] and rid in sent[0][1] and "demo build" not in sent[0][1]
    assert by_id(root)[rid]["state"] == PM.OPEN and "closed_at" not in by_id(root)[rid]
    assert [r["id"] for r in panel(root, tmp_path, T + 100 * HOUR)] == [rid]


def test_an_alert_that_certainly_failed_is_tried_again_and_a_cut_off_one_is_not(root):
    promise(root, T)
    codes = []
    PWA.expire(root, T + HOUR, HOUR, lambda s, t: codes.append(5) or 5)
    PWA.expire(root, T + HOUR + MIN, HOUR, lambda s, t: codes.append(5) or 5)
    assert codes == [5]
    PWA.expire(root, T + HOUR + 11 * MIN, HOUR, lambda s, t: codes.append(0) or 0)
    assert codes == [5, 0]

    promise(root, T + 2 * HOUR)

    def cut(session, text):
        codes.append(-1)
        raise TimeoutError("cut off")
    PWA.expire(root, T + 3 * HOUR, HOUR, cut)
    PWA.expire(root, T + 4 * HOUR, HOUR, cut)
    assert codes == [5, 0, -1]


def test_the_row_counts_from_the_record_s_own_open_time(root, tmp_path):
    ask(root, "check the demo build", T)
    promise(root, T + 7 * HOUR)
    assert [r["sent"] for r in panel(root, tmp_path, T + 8 * HOUR)] == [(T + 7 * HOUR) // 1000]


def test_a_record_opened_under_the_session_s_old_name_shows_under_either_name(root, tmp_path):
    rid = "11111111-2222-4333-8444-555555555555"
    reg = root / "sessions.json"
    row = {"id": rid, "name": "demo-old", "aliases": [], "state": "live", "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": []}
    reg.write_text(json.dumps({"schema": 1, "sessions": {rid: row}}))
    made = CS.write_reply(root, "demo-old", "[pre-answer] Looking. Back soon.", ts_ms=T)
    reg.write_text(json.dumps({"schema": 1, "sessions": {rid: {**row, "name": "demo-new", "aliases": ["demo-old"]}}}))
    for name in ("demo-old", "demo-new"):
        assert [r["id"] for r in CP.panel(root, name, None, tmp_path / "projects", "Rowan", T + MIN, {})] == [made], name


def test_the_fallback_reads_its_minutes_from_config(monkeypatch):
    monkeypatch.delenv("SALA_PROMISE_FALLBACK_MINUTES", raising=False)
    assert PWA.fallback_ms() == HOUR
    monkeypatch.setenv("SALA_PROMISE_FALLBACK_MINUTES", "5")
    assert PWA.fallback_ms() == 5 * MIN


def test_an_untagged_answer_is_settled_by_naming_its_chat_message_and_nothing_else_is_taken(root, tmp_path):
    early = result(root, T - 1000)
    ask(root, "check the demo build", T)
    rid = promise(root, T)
    mine = ask(root, "any news?", T + 500)
    answer = result(root, T + 1000)      # no mark
    sent = []
    PWA.expire(root, T + HOUR, HOUR, lambda s, t: sent.append(t) or 0)
    assert by_id(root)[rid]["state"] == PM.OPEN and "sala chat settle" in sent[0]
    for wrong in ("no-such-id", rid, early, mine):
        assert PM.settle(root, rid, wrong, T + HOUR), wrong
    assert by_id(root)[rid]["state"] == PM.OPEN

    env = {**os.environ, "SALA_STATE_DIR": str(root)}
    cli = [sys.executable, "-I", "-S", str(Path(__file__).resolve().parents[2] / "lib" / "chatsettle.py"), rid]
    assert subprocess.run([*cli, "no-such-id"], env=env, capture_output=True).returncode == 1
    assert subprocess.run([*cli, answer], env=env, capture_output=True).returncode == 0
    rec = by_id(root)[rid]
    assert (rec["state"], rec["why"], rec["closed_by"]) == (PM.CLOSED, PM.SETTLED, answer)
    assert PM.settle(root, rid, answer, T + 2 * HOUR) == "the record is not open"


def test_an_answer_the_delivered_log_holds_settles_a_record_by_the_id_the_log_prints(root):
    import time
    now = int(time.time() * 1000)
    rid = promise(root, now - HOUR)
    draw(root, "uuid-of-the-answer")
    assert PM.settle(root, rid, "uuid-of-the-answer", now) == ""


class Seats:
    def __init__(self, lead="", front=""):
        self.seat = SimpleNamespace(lead=lead, contact=lambda: (front, "front" if front else ""))

    def of(self, key, entry):
        return self.seat


def test_the_lead_is_the_spawner_then_the_project_s_lead_and_front_and_never_the_session(tmp_path):
    record = ({"projects/demo": "p1", "infra/demo": "p2"}, {"p1": {"type": "project"}, "p2": {"agents": {NAME: "builder"}}}, "")
    row = {"name": NAME, "spawned_by": "demo-boss", "project": "projects/demo"}
    assert promise_lead.candidates(NAME, row, record, Seats(lead="demo-lead", front="demo-front")) == ["demo-boss", "demo-lead", "demo-front"]
    assert promise_lead.candidates(NAME, {**row, "spawned_by": NAME, "project": "gone"}, record, Seats(lead=NAME, front="demo-front")) == ["demo-front"]
    assert promise_lead.candidates(NAME, {}, (None, None, "no record"), Seats(lead="x")) == []


def test_a_promise_whose_answer_is_held_is_pressable_and_no_held_row_is_cut_off():
    records = [{"id": f"r:{NAME}:{n}", "opened_at": T + n, "text": "Looking."} for n in range(21)]
    answered = {r["id"]: f"m{n}" for n, r in enumerate(records)}
    held = [[{"id": line, "text": "The answer is ready."}] for line in answered.values()]
    rows = promiserows.compute(records, answered, held)
    assert len(rows) == 21 and all((r["state"], r["pressable"]) == ("answer-ready", True) for r in rows)
    assert sorted(r["answer"] for r in rows) == sorted(answered.values())
