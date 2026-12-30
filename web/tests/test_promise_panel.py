"""The "Answer in preparation" panel as a view of the open promise records (promises.py, promiserows.py, promisewatch.py, chatpage.panel).

Held here:
  - rows: a prompt alone is no row; one message of his is one row, however many promises it got; a record that names no message has its own; the count is the rows;
  - closing: only the chat drawing a reply that carries `kept:<id>`, `sala chat settle` naming a reply the chat drew, or the owner's removal. A reply that is stored, held
    back or an interim final reply closes nothing, and time closes nothing;
  - alerts: a late promise is told once to a lead, and a send that failed or was cut off is tried again;
  - scope: a promise that is not to be answered in this chat opens no record, and an old one is voided.
The inputs copy the shape of real records and store lines; all names and texts are invented. Every temporary folder is removed as the test ends."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatpage as CP
from sala_web import chatrendered as RN
from sala_web import chatstore as CS
from sala_web import chatview as CV
from sala_web import promiserows
from sala_web import promises as PM
from sala_web import promisewatch as PWA
from test_strip_facts import T0, assistant, made, say, sent as sent_result, use, user, write

LIB = Path(__file__).resolve().parents[2] / "lib"
sys.path.insert(0, str(LIB))
import promise_lead  # noqa: E402

NAME = "demo-chat"
MIN = 60_000
T = 1_800_000_000_000
HOUR = 60 * MIN
ADDRESSED = "<!-- addressed: i:a1,i:b2 -->"
RELAY = '<cross-session-message from-name="demo-relay">\nwhich option?\n</cross-session-message>'
SID = "11111111-2222-4333-8444-555555555555"
OTHER_SID = "99999999-2222-4333-8444-555555555555"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_age_roll(monkeypatch):
    """The lines are written at fixed dates, so the store's age limits stay out of these tests."""
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)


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


def draw(root, *ids, name=NAME):
    RN.record(root, name, [{"id": i, "kind": "assistant", "text": "shown"} for i in ids])


def panel(root, tmp_path, now=T + MIN, name=NAME):
    return CP.panel(root, name, None, tmp_path / "projects", "Rowan", now, {})


def reconcile(root, tmp_path, now=T + MIN, name=NAME):
    return PWA.reconcile(root, name, None, tmp_path / "projects", "Rowan", {}, now)


def by_id(root):
    return {r["id"]: r for r in PM.all_records(root)}


def registry(root, *rows):
    """The session registry beside the store: `rows` are (id, name, *old names)."""
    (root / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {
        i: {"id": i, "name": name, "aliases": old, "state": "live", "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": []} for i, name, *old in rows}}))


def watched(root, tmp_path, monkeypatch, rounds=3):
    """The server's own loop over `root` for a few rounds, the alert command replaced by one that writes down what it was given. Returns the alerts it was asked to send."""
    told = tmp_path / "told"
    (tmp_path / "alert.sh").write_text('{ printf "%s " "$1"; cat; echo; } >> "' + str(told) + '"\n')
    monkeypatch.setattr(PWA, "ALERT_SH", tmp_path / "alert.sh")
    monkeypatch.setattr(PWA, "TICK_S", 0.0)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    n = [0]

    def rows():
        n[0] += 1
        return []

    async def some():
        loop = asyncio.create_task(PWA.watch_loop(SimpleNamespace(promise_cache={}), SimpleNamespace(sala_state_dir=root, projects_dir=tmp_path / "projects"), rows))
        end = time.monotonic() + 20
        while n[0] < rounds + 1 and time.monotonic() < end:
            await asyncio.sleep(0.01)
        loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop
    asyncio.run(some())
    assert n[0] > rounds, "the loop ran"
    return told.read_text().splitlines() if told.exists() else []


# ── the rows ─────────────────────────────────────────────────────────────────────────────────────

def test_a_prompt_with_no_promise_is_no_row(root, tmp_path):
    ask(root, "please check the demo build", T)
    CS.write_reply(root, NAME, "[answer] It passes.", ts_ms=T + 1)
    assert panel(root, tmp_path) == []


def test_each_message_of_his_is_its_own_row_with_its_own_words_and_time(root, tmp_path):
    a = ask(root, "> quoted words\ncheck the demo build", T)
    first = promise(root, T + 1000)
    b = ask(root, "and draw slide four", T + 5 * MIN)
    second = promise(root, T + 5 * MIN + 1000)
    rows = panel(root, tmp_path, T + 6 * MIN)
    assert [(r["id"], r["text"], r["mid"], r["sent"]) for r in rows] == [(second, "and draw slide four", b, (T + 5 * MIN + 1000) // 1000), (first, "check the demo build", a, (T + 1000) // 1000)]
    assert by_id(root)[first]["state"] == PM.OPEN


def test_several_promises_for_one_message_are_one_row_and_the_row_stays_until_each_is_kept(root, tmp_path):
    ask(root, "check the demo build", T)
    first, second = promise(root, T + 1000), promise(root, T + 2000, "[pre-answer] Still on it.")
    (row,) = panel(root, tmp_path)
    assert (row["id"], row["text"], row["sent"]) == (first, "check the demo build", (T + 1000) // 1000)
    done = result(root, T + 3000, first)
    draw(root, done)
    assert reconcile(root, tmp_path) == 1
    assert [r["id"] for r in panel(root, tmp_path)] == [second]
    draw(root, result(root, T + 4000, second))
    assert reconcile(root, tmp_path) == 1 and panel(root, tmp_path) == []


def test_a_merged_row_counts_and_lists_its_records_and_shows_when_one_is_kept(root, tmp_path):
    mid = ask(root, "> quoted words\ncheck the demo build", T)
    first, second = promise(root, T + 1000), promise(root, T + 2000, "[pre-answer] Still on it.")
    (row,) = panel(root, tmp_path)
    assert row["n"] == 2
    assert [(q["id"], q["text"], q["mid"], q["sent"], q["state"]) for q in row["reqs"]] == [
        (second, "check the demo build", mid, (T + 2000) // 1000, "working"), (first, "check the demo build", mid, (T + 1000) // 1000, "working")]
    done = result(root, T + 3000, first)
    (row,) = panel(root, tmp_path)
    assert [(q["id"], q["state"]) for q in row["reqs"]] == [(second, "working"), (first, "arrived")]
    draw(root, done)
    assert reconcile(root, tmp_path) == 1
    (row,) = panel(root, tmp_path)
    assert row["id"] == second and "n" not in row and "reqs" not in row


def test_each_entry_of_a_merged_row_opens_its_own_held_reply():
    asked = {"id": f"r:{NAME}:1", "title": "check the demo build", "mid": "u1"}
    records = [{"id": f"r:{NAME}:{n}", "opened_at": T + n * 1000, "text": "Looking.", "asked": asked} for n in (2, 3)]
    answered = {records[0]["id"]: "m1", records[1]["id"]: "m2"}
    (row,) = promiserows.compute(records, answered, [held("m1", pressable=True), held("m2", pressable=False)])
    assert [(q["id"], q["state"], q["answer"], q.get("pressable", False)) for q in row["reqs"]] == [
        (records[1]["id"], "answer-ready", "m2", False), (records[0]["id"], "answer-ready", "m1", True)]


@pytest.mark.parametrize("how", ["the promise itself", "its kept reply", "an unmarked reply to the same message"])
def test_a_reply_held_for_a_removed_row_is_no_row_again(root, tmp_path, monkeypatch, how):
    ask(root, "check the demo build", T)
    rid = promise(root, T + 1000)
    entry = held(rid)
    if how == "its kept reply":
        entry = held(result(root, T + 2000, rid))
    elif how == "an unmarked reply to the same message":
        ((path, _),) = PM.entries(root)
        PM.update(root, path, lambda r: r["asked"].update(mid="u1"))
        entry = held("a1", mid="u1")
    other = held("a9", sent=T // 1000 + 5)
    monkeypatch.setattr(CP.SS, "held", lambda *a: [entry, other])

    def shown():
        return CP.panel(root, NAME, SimpleNamespace(), tmp_path / "projects", "Rowan", T + MIN, {})

    assert [(r.get("id"), r.get("answer")) for r in shown()] == [(None, "a9"), (rid, entry["answer"])]
    assert PM.remove(root, rid, T + MIN) == ""
    assert [(r.get("id"), r.get("answer")) for r in shown()] == [(None, "a9")]


def test_a_record_that_names_no_message_has_its_own_row(root, tmp_path):
    """The records on file before `asked` was kept name no message: eight of them are eight rows, each with its own reply's words."""
    made = [promise(root, T + n * 1000, f"[pre-answer] Matter number {n}. Back soon.") for n in range(8)]
    assert all("asked" not in r for r in PM.all_records(root))
    rows = panel(root, tmp_path)
    assert [r["id"] for r in rows] == made[::-1] and [r["text"] for r in rows] == [f"Matter number {n}." for n in range(7, -1, -1)]


def test_the_count_is_the_number_of_rows(root, tmp_path):
    import datetime
    for n in range(3):
        ask(root, f"request number {n}", T + n * MIN)
        promise(root, T + n * MIN + 1000)
        promise(root, T + n * MIN + 2000)
    doc = CP.assemble(name=NAME, display="Demo", owner="Rowan", sess=None, projects_dir=tmp_path / "projects", zone=datetime.timezone.utc, now_ms=T + HOUR, board_doc={}, cache={}, rendered_dir=root)
    assert doc["count"] == len(doc["motion"]) == 3 and [(r["n"], len(r["reqs"])) for r in doc["motion"]] == [(2, 2)] * 3


def test_a_promise_made_in_a_turn_he_did_not_start_is_not_put_on_his_last_message(root, tmp_path):
    ask(root, "check the demo build", T)
    first = promise(root, T + 1000)
    CS.write_input(root, NAME, RELAY, "hook-prompt", ts_ms=T + 2000)
    second = promise(root, T + 3000, "[for Rowan] [pre-answer] The relay needs a look. Back soon.")
    assert "asked" in by_id(root)[first] and "asked" not in by_id(root)[second]
    assert [r["id"] for r in panel(root, tmp_path)] == [second, first]


def test_the_row_counts_from_the_record_s_own_open_time(root, tmp_path):
    ask(root, "check the demo build", T)
    promise(root, T + 7 * HOUR)
    assert [r["sent"] for r in panel(root, tmp_path, T + 8 * HOUR)] == [(T + 7 * HOUR) // 1000]


def held(answer, *ids, mid="", text="", pressable=True, past=False, sent=T // 1000):
    """One entry of stripsource.held."""
    return {"answer": answer, "ids": [answer, *ids], "mid": mid, "text": text, "head": "The answer is ready.", "sent": sent, "pressable": pressable, "past": past}


def test_a_promise_whose_answer_is_held_is_pressable_and_no_held_row_is_cut_off():
    records = [{"id": f"r:{NAME}:{n}", "opened_at": T + n, "text": "Looking."} for n in range(21)]
    answered = {r["id"]: f"m{n}" for n, r in enumerate(records)}
    rows = promiserows.compute(records, answered, [held(line) for line in answered.values()])
    assert len(rows) == 21 and all((r["state"], r["pressable"]) == ("answer-ready", True) for r in rows)
    assert sorted(r["answer"] for r in rows) == sorted(answered.values())


def test_a_held_reply_with_no_mark_is_the_row_of_its_message_else_a_row_of_its_own():
    record = {"id": f"r:{NAME}:2", "opened_at": T, "text": "Looking.", "asked": {"id": f"r:{NAME}:1", "title": "check the demo build", "mid": "u1"}}
    (row,) = promiserows.compute([record], {}, [held("a1", mid="u1", text="check the demo build")])
    assert (row["id"], row["state"], row["answer"], row["pressable"]) == (record["id"], "answer-ready", "a1", True)
    rows = promiserows.compute([record], {}, [held("a2", sent=T // 1000 + 5), held("a3", past=True)])
    assert [(r.get("id"), r["state"], r.get("answer")) for r in rows] == [(None, "answer-ready", "a2"), (record["id"], "working", None)]
    assert rows[0]["pressable"] is True and rows[0]["text"] == "The answer is ready." and "reply_head" not in rows[0]


def test_a_kept_reply_he_has_written_past_is_still_opened_from_its_row():
    record = {"id": f"r:{NAME}:2", "opened_at": T, "text": "Looking."}
    (row,) = promiserows.compute([record], {record["id"]: "m1"}, [held("m0", "m1", past=True)])
    assert (row["state"], row["answer"], row["pressable"]) == ("answer-ready", "m0", True)


# ── what closes a record ─────────────────────────────────────────────────────────────────────────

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


@pytest.mark.parametrize("tail", ["", "\n" + ADDRESSED], ids=["alone", "then-addressed"])
@pytest.mark.parametrize("many", [1, 2])
def test_each_form_of_the_mark_closes_the_records_it_names(root, tmp_path, many, tail):
    ids = [promise(root, T + n) for n in range(3)]
    done = CS.write_reply(root, NAME, "[answer] It is done.\n<!-- kept: " + ",".join("q:" + i for i in ids[:many]) + " -->" + tail, ts_ms=T + 1000)
    draw(root, done)
    assert reconcile(root, tmp_path) == many
    assert [by_id(root)[i]["state"] for i in ids] == [PM.CLOSED] * many + [PM.OPEN] * (3 - many)


@pytest.mark.parametrize("tail", ["", "\n" + ADDRESSED], ids=["alone", "then-addressed"])
def test_the_mark_none_names_no_record_and_closes_nothing(root, tmp_path, tail):
    rid = promise(root, T)
    done = CS.write_reply(root, NAME, "[answer] An aside.\n<!-- kept: q:none -->" + tail, ts_ms=T + 1000)
    draw(root, done)
    assert reconcile(root, tmp_path) == 0 and by_id(root)[rid]["state"] == PM.OPEN
    assert not next(d for d in CS.lines(root, NAME) if d["id"] == done).get("kept")


def test_an_interim_reply_with_the_mark_closes_nothing(root, tmp_path):
    rid = promise(root, T)
    more = promise(root, T + 1000, f"[pre-answer] Nearly there <!-- kept: q:{rid} -->")
    draw(root, more)
    assert reconcile(root, tmp_path) == 0 and by_id(root)[rid]["state"] == PM.OPEN
    assert by_id(root)[more]["text"] == "Nearly there", "the marker is in no row's words"


def test_time_never_closes_a_promise_whose_answer_the_chat_has_not_shown(root, tmp_path, monkeypatch):
    """The server's own loop, hours after the answer was written: the record stays open, its row stays, and the lead is told once where the answer is."""
    now = int(time.time() * 1000)
    rid = promise(root, now - 5 * HOUR)
    done = result(root, now - 4 * HOUR, rid)
    ask(root, "an unrelated matter", now - 3 * HOUR)      # he has written since: a held reply is then listed nowhere else
    told = watched(root, tmp_path, monkeypatch)
    assert by_id(root)[rid]["state"] == PM.OPEN
    assert [r["state"] for r in panel(root, tmp_path, now)] == ["arrived"]
    assert len(told) == 1 and told[0].startswith(NAME + " ") and f"answer {done} is written, not shown" in told[0]
    assert watched(root, tmp_path, monkeypatch) == told, "a restart tells nobody again"


def test_a_reply_drawn_under_the_session_s_old_name_closes_the_record_after_a_rename(root, tmp_path):
    registry(root, (SID, "demo-old"))
    rid = CS.write_reply(root, "demo-old", "[pre-answer] Looking. Back soon.", ts_ms=T)
    done = CS.write_reply(root, "demo-old", f"[answer] Here. <!-- kept: q:{rid} -->", ts_ms=T + 1000)
    draw(root, done, name="demo-old")
    registry(root, (SID, "demo-new", "demo-old"))
    for name in ("demo-old", "demo-new"):
        assert [r["id"] for r in panel(root, tmp_path, name=name)] == [rid], name
    assert reconcile(root, tmp_path, name="demo-new") == 1 and by_id(root)[rid]["closed_by"] == done


def test_settle_takes_only_an_answer_the_chat_has_shown(root):
    early = result(root, T - 1000)
    ask(root, "check the demo build", T)
    rid = promise(root, T)
    mine = ask(root, "any news?", T + 500)
    interim = promise(root, T + 600, "[pre-answer] Nearly there.")
    draw(root, early, rid, interim)
    answer = result(root, T + 1000)      # no mark
    for wrong in ("no-such-id", rid, early, mine, interim):
        assert PM.settle(root, rid, wrong, T + HOUR), wrong
    assert "not shown in the chat" in PM.settle(root, rid, answer, T + HOUR), "stored, and held back or never on the screen"
    assert by_id(root)[rid]["state"] == PM.OPEN
    draw(root, answer)
    assert PM.settle(root, rid, answer, T + HOUR) == ""
    rec = by_id(root)[rid]
    assert (rec["state"], rec["why"], rec["closed_by"]) == (PM.CLOSED, PM.SETTLED, answer)
    assert PM.settle(root, rid, answer, T + 2 * HOUR) == "the record is not open"


def cli(root, *args, **env):
    return subprocess.run([sys.executable, "-I", "-S", str(LIB / "chatsettle.py"), *args], env={**os.environ, "SALA_STATE_DIR": str(root), **env}, capture_output=True, text=True)


def test_the_settle_command_reads_a_reply_the_log_names_by_its_transcript_id(root, tmp_path):
    registry(root, (SID, NAME))
    reg = json.loads((root / "sessions.json").read_text())
    reg["sessions"][SID]["transcripts"] = [{"id": "22222222-2222-4333-8444-555555555555"}]
    (root / "sessions.json").write_text(json.dumps(reg))
    rid = promise(root, T)

    def said(uuid, at, text):
        return json.dumps({"type": "assistant", "uuid": uuid, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(at / 1000)), "isSidechain": False,
                           "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}) + "\n"
    d = tmp_path / "projects" / "-demo"
    d.mkdir(parents=True)
    (d / "22222222-2222-4333-8444-555555555555.jsonl").write_text(said("u-early", T - MIN, "Old news.") + said("u-interim", T + 1000, "[pre-answer] Nearly.") + said("u-answer", T + 2000, "[answer] Done."))
    projects = {"SALA_PROJECTS": str(tmp_path / "projects")}
    assert cli(root, rid, "u-answer", **projects).returncode == 1, "in the transcript, not shown in the chat"
    draw(root, "u-early", "u-interim", "u-answer", "u-unknown")
    for wrong in ("u-early", "u-interim", "u-unknown"):
        got = cli(root, rid, wrong, **projects)
        assert got.returncode == 1 and "refused" in got.stderr, (wrong, got)
    assert by_id(root)[rid]["state"] == PM.OPEN
    got = cli(root, rid, "u-answer", **projects)
    assert (got.returncode, by_id(root)[rid]["why"], by_id(root)[rid]["closed_by"]) == (0, PM.SETTLED, "u-answer"), got
    assert cli(root, rid).returncode == 2


# ── removed because the owner asked ──────────────────────────────────────────────────────────────

def test_a_row_the_owner_asked_to_remove_is_closed_with_its_why_and_stays_gone(root, tmp_path):
    ask(root, "check the demo build", T)
    first, second = promise(root, T + 1000), promise(root, T + 2000, "[pre-answer] Still on it.")
    ask(root, "and draw slide four", T + MIN)
    kept = promise(root, T + MIN + 1000)
    assert len(panel(root, tmp_path)) == 2
    got = cli(root, "--remove", second)      # any record of the row
    assert got.returncode == 0, got
    for rid in (first, second):
        rec = by_id(root)[rid]
        assert (rec["state"], rec["why"], rec["closed_by"]) == (PM.CLOSED, "purged_on_request", "owner")
    assert [r["id"] for r in panel(root, tmp_path)] == [kept]
    before = by_id(root)
    line = next(d for d in CS.lines(root, NAME) if d["id"] == first)
    PM.open_for(root, NAME, line, NAME)      # the same reply seen again does not bring it back
    draw(root, result(root, T + 2 * MIN, first))
    assert reconcile(root, tmp_path) == 0 and by_id(root) == before
    assert cli(root, "--remove", first).returncode == 1 and cli(root, "--remove", "no-such-record").returncode == 1 and cli(root, "--remove").returncode == 2


def test_a_close_with_an_unknown_why_still_raises(root):
    rid = promise(root, T)
    (path, _), = PM.entries(root)
    for why in ("purged_by_nobody", "record", "timeout"):
        with pytest.raises(ValueError):
            PM.close(root, path, why, T + 1, "owner")
    assert by_id(root)[rid]["state"] == PM.OPEN


# ── the alert ────────────────────────────────────────────────────────────────────────────────────

def test_a_late_record_stays_open_and_the_lead_is_told_once_across_restarts(root, tmp_path):
    ask(root, "check the demo build", T)
    rid = promise(root, T)
    result(root, T + 1000)      # a reply without the mark answers no promise
    sent = []

    def send(session, text):
        sent.append((session, text))
        return 0
    PWA.expire(root, NAME, T + HOUR - 1, HOUR, send)
    assert sent == []
    for later in (0, 1, 20, 90, 30 * 24 * 60):      # a restart is another call over the same files
        PWA.expire(root, NAME, T + HOUR + later * MIN, HOUR, send)
    assert [s for s, _ in sent] == [NAME] and f"{rid} (no answer written)" in sent[0][1] and "demo build" not in sent[0][1] and "sala chat settle" in sent[0][1]
    assert by_id(root)[rid]["state"] == PM.OPEN and "closed_at" not in by_id(root)[rid]
    assert [r["id"] for r in panel(root, tmp_path, T + 100 * HOUR)] == [rid]


def test_an_alert_that_failed_or_was_cut_off_is_tried_again_and_is_marked_sent_only_once_it_went(root):
    rid = promise(root, T)
    codes = []

    def send(code):
        def f(session, text):
            codes.append(code)
            if code is None:
                raise TimeoutError("cut off")
            return code
        return f

    def alert():
        return by_id(root)[rid]["alert"]["state"]
    PWA.expire(root, NAME, T + HOUR, HOUR, send(5))
    PWA.expire(root, NAME, T + HOUR + MIN, HOUR, send(5))
    assert codes == [5] and alert() == "due", "not before its next try"
    PWA.expire(root, NAME, T + HOUR + 11 * MIN, HOUR, send(None))
    assert codes == [5, None] and alert() == "due", "a send cut off is not known to have arrived"
    PWA.expire(root, NAME, T + HOUR + 22 * MIN, HOUR, send(0))
    PWA.expire(root, NAME, T + 9 * HOUR, HOUR, send(0))
    assert codes == [5, None, 0] and alert() == "sent"


def test_once_no_alerted_record_is_open_the_alert_is_closed_once(root):
    first, second = promise(root, T), promise(root, T + MIN)
    codes, calls = [5, 0], []

    def over(session):
        calls.append(session)
        return codes.pop(0)
    PWA.settle_alerts(root, NAME, T, over)
    PWA.expire(root, NAME, T + 2 * HOUR, HOUR, lambda s, t: 0)
    paths = {r["id"]: p for p, r in PM.open_of(root, NAME)}
    PM.close(root, paths[first], PM.SHOWN, T + 3 * HOUR, "m1")
    PWA.settle_alerts(root, NAME, T + 3 * HOUR, over)
    assert calls == [], "one alerted record is still open"
    PM.close(root, paths[second], PM.SHOWN, T + 3 * HOUR, "m2")
    for later in (0, 1, 11, 22):
        PWA.settle_alerts(root, NAME, T + 3 * HOUR + later * MIN, over)
    assert calls == [NAME, NAME], "tried again after the failure, not at once, then never more"


def test_an_ended_record_closes_its_alert_whichever_session_is_the_chat(root):
    rid, calls = promise(root, T), []
    PWA.expire(root, NAME, T + HOUR, HOUR, lambda s, t: 0)
    PWA.settle_all(root, T + HOUR, lambda s: calls.append(s) or 0)
    assert calls == [], "still open"
    (path, rec), = PM.entries(root)
    PM.update(root, path, lambda r: r.update(state=PM.VOID, why=PM.NOT_IN_CHAT))  # the chat moved to another session
    for later in (1, 2):
        PWA.settle_all(root, T + HOUR + later * MIN, lambda s: calls.append(s) or 0)
    assert calls == [NAME] and by_id(root)[rid]["alert"]["over"] is True


def test_an_alert_left_half_sent_by_a_stop_is_due_again(root):
    rid = promise(root, T)
    (path, _), = PM.entries(root)
    PM.update(root, path, lambda r: r.update(alert={"state": "sending", "tries": 1, "next": 0, "since": T + HOUR}))      # what the version before wrote ahead of a send
    sent = []
    PWA.expire(root, NAME, T + 2 * HOUR, HOUR, lambda s, t: sent.append(s) or 0)
    assert sent == [NAME] and by_id(root)[rid]["alert"]["state"] == "sent"


def test_an_alert_nobody_takes_is_given_up_after_a_day_and_marked_failed(root):
    rid = promise(root, T)
    PWA.expire(root, NAME, T + HOUR, HOUR, lambda s, t: 5)
    PWA.expire(root, NAME, T + 27 * HOUR, HOUR, lambda s, t: pytest.fail("given up"))
    assert by_id(root)[rid]["alert"]["state"] == "failed" and by_id(root)[rid]["state"] == PM.OPEN


def alarms(root):
    path = root / "undelivered-alarms.json"
    return json.loads(path.read_text())["alarms"] if path.exists() else {}


def watcher_round(root, tmp_path, monkeypatch, at, code):
    """One whole round of the watcher, the alert command answering `code`."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    cfg = SimpleNamespace(sala_state_dir=root, projects_dir=tmp_path / "projects")
    PWA.tick(SimpleNamespace(promise_cache={}), cfg, list, at, lambda s, t: code, lambda s: 0)


def test_an_alarm_that_did_not_arrive_is_listed_until_it_does(root, tmp_path, monkeypatch):
    rid = promise(root, T)
    watcher_round(root, tmp_path, monkeypatch, T + HOUR, 5)
    watcher_round(root, tmp_path, monkeypatch, T + HOUR + 11 * MIN, 5)
    (key, entry), = alarms(root).items()
    since, last_try = (T + HOUR) // 1000, (T + HOUR + 11 * MIN) // 1000
    assert entry == {"kind": "promise", "since": since, "last_try": last_try, "tries": 2}
    text = (root / "undelivered-alarms.json").read_text()
    assert json.loads(text)["schema"] == 1 and NAME not in text and rid not in text and "Looking" not in text
    watcher_round(root, tmp_path, monkeypatch, T + HOUR + 22 * MIN, 0)
    assert alarms(root) == {}


def test_an_alarm_given_up_stays_listed_until_its_promise_is_settled(root, tmp_path, monkeypatch):
    promise(root, T)
    for at in (T + HOUR, T + 27 * HOUR, T + 28 * HOUR):
        watcher_round(root, tmp_path, monkeypatch, at, 5)
    assert [e["since"] for e in alarms(root).values()] == [(T + HOUR) // 1000]
    (path, _), = PM.entries(root)
    PM.close(root, path, PM.SETTLED, T + 29 * HOUR, "m1")
    watcher_round(root, tmp_path, monkeypatch, T + 29 * HOUR, 5)
    assert alarms(root) == {}


def test_an_alarm_list_that_cannot_be_written_is_logged_and_the_alert_is_still_due(root, tmp_path, monkeypatch, caplog):
    rid = promise(root, T)
    (root / "undelivered-alarms.json").mkdir()
    watcher_round(root, tmp_path, monkeypatch, T + HOUR, 5)
    assert "NOT written" in caplog.text or "not in its shape" in caplog.text
    assert by_id(root)[rid]["alert"]["state"] == "due"


def test_the_alert_command_is_given_longer_than_a_board_send_takes(monkeypatch):
    """A kill before the send's own limit (180 s, lib/common.sh alert_message) would send the message again."""
    seen = {}
    monkeypatch.setattr(PWA.subprocess, "run", lambda *a, **kw: seen.update(kw) or SimpleNamespace(returncode=0))
    assert PWA.send_alert(NAME, "text") == 0 and seen["timeout"] > 2 * 180


def test_the_alert_delay_is_read_from_config(monkeypatch):
    monkeypatch.delenv("SALA_PROMISE_ALERT_MINUTES", raising=False)
    assert PWA.alert_after_ms() == HOUR
    for text, ms in (("5", 5 * MIN), ("0", HOUR), ("soon", HOUR)):
        monkeypatch.setenv("SALA_PROMISE_ALERT_MINUTES", text)
        assert PWA.alert_after_ms() == ms, text
    example = (LIB.parent / "config.example").read_text()
    assert "\n#SALA_PROMISE_ALERT_MINUTES=" in example and "SALA_PROMISE_TIMEOUT_MINUTES" not in example


class Seats:
    def __init__(self, lead="", front=""):
        self.seat = SimpleNamespace(lead=lead, contact=lambda: (front, "front" if front else ""))

    def of(self, key, entry):
        return self.seat

    def stand_in(self, name):
        return ""


def test_the_lead_is_the_project_s_then_its_front_then_the_spawner_and_never_the_session(tmp_path):
    record = ({"projects/demo": "p1", "infra/demo": "p2"}, {"p1": {"type": "project"}, "p2": {"agents": {NAME: "builder"}}}, "")
    row = {"name": NAME, "spawned_by": "demo-boss", "project": "projects/demo"}
    assert promise_lead.candidates(NAME, row, record, Seats(lead="demo-lead", front="demo-front")) == ["demo-lead", "demo-front", "demo-boss"]
    assert promise_lead.candidates(NAME, {**row, "spawned_by": NAME, "project": "gone"}, record, Seats(lead=NAME, front="demo-front")) == ["demo-front"]
    assert promise_lead.candidates(NAME, {}, (None, None, "no record"), Seats(lead="x")) == []


# ── only what is promised in this chat ───────────────────────────────────────────────────────────

def test_a_promise_not_to_be_answered_in_this_chat_opens_no_record(root, monkeypatch):
    registry(root, (SID, NAME), (OTHER_SID, "demo-worker"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    CS.write_reply(root, "demo-worker", "[pre-answer] Looking. Back soon.", ts_ms=T)
    CS.write_reply(root, NAME, "[sessions only] [pre-answer] Looking. Back soon.", ts_ms=T + 1)
    CS.write_input(root, NAME, RELAY, "hook-prompt", ts_ms=T + 2)
    CS.write_reply(root, NAME, "[pre-answer] Looking for the relay.", ts_ms=T + 3)
    assert PM.all_records(root) == []
    ask(root, "check the demo build", T + 4)
    promise(root, T + 5)      # the chat session's final reply is not in its chat: only what it sends promises there
    assert PM.all_records(root) == []
    rid, _ = CS.write_send(root, NAME, "Looking. Back soon.", send="answer", owner="Rowan", interim=True, ts_ms=T + 6)
    assert len(PM.all_records(root)) == 1 and [line["id"] for line in CS.lines(root, NAME) if line.get("send")] == [rid]


def old_records(root):
    """Records as the version before left them: of a session outside the chat, of a chat line to other sessions, and a real one."""
    outside = CS.append(root, "demo-worker", frm="demo-worker", to="sessions", body="Looking.", label="pre-answer", ts_ms=T, within=lambda line, stem: PM.open_for(root, "demo-worker", line, stem))
    aside = CS.append(root, NAME, frm=NAME, to="sessions", body="Looking.", label="pre-answer", ts_ms=T, within=lambda line, stem: PM.open_for(root, NAME, line, stem))
    return outside, aside, promise(root, T + 1000)


def test_the_first_round_voids_the_records_that_are_not_for_this_chat_with_a_reason_and_alerts_nobody_about_them(root, tmp_path, monkeypatch):
    registry(root, (SID, NAME), (OTHER_SID, "demo-worker"))
    outside, aside, mine = old_records(root)
    told = watched(root, tmp_path, monkeypatch)
    got = by_id(root)
    assert [(got[i]["state"], got[i]["why"]) for i in (outside, aside)] == [("void", "not_in_chat")] * 2
    assert got[mine]["state"] == PM.OPEN and [r["id"] for r in panel(root, tmp_path)] == [mine]
    assert not any(outside in line or aside in line for line in told)


def test_a_chat_setting_that_names_no_session_voids_nothing(root):
    old_records(root)
    assert PM.void_outside(root, NAME, T + HOUR) == 0, "no registry"
    registry(root, (OTHER_SID, "demo-worker"))
    assert PM.void_outside(root, NAME, T + HOUR) == 0, "a registry that does not know the chat session"
    assert all(r["state"] == PM.OPEN for r in PM.all_records(root))


# ── a request a board item tracks ────────────────────────────────────────────────────────────────
# The server links a record to the board item that tracks its request. The link hides no row: every open record is an answer still owed in the chat.

SECOND = 1000
T0_MS = T0 * SECOND
ASKED = "please fix the demo export"


@contextlib.contextmanager
def feed(tmp_path, *items):
    """A local board server that answers GET /client/requests with `items`, and the settings that point the server's round at it."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"items": list(items)}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    (tmp_path / "token").write_text("made-up-token\n")
    (tmp_path / "url").write_text(f"http://127.0.0.1:{server.server_port}\n")
    try:
        yield SimpleNamespace(sala_state_dir=tmp_path / "state", projects_dir=tmp_path / "projects", stackshot_token=tmp_path / "token",
                              stackshot_url=tmp_path / "url", home_board="demo")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def filed(message_id):
    return {"number": 7, "shown": "demo#7", "title": "Fix the demo export", "from_request": True, "message_id": message_id, "state": "open"}


def round_of(tmp_path, monkeypatch, settings, now):
    """One round of the server's own loop, with the chat session's transcript where it looks for it."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_WEB_BOARDS", str(tmp_path / "no-boards"))
    monkeypatch.delenv("STACKSHOT_URL", raising=False)
    sess = SimpleNamespace(name=NAME, agent_id="row-1", cwd="/w", session_id=SID, status="idle", sleeping=None, pid=1)
    PWA.tick(SimpleNamespace(promise_cache={}), settings, lambda: [sess], now, send=lambda *a: 0)


def transcript(tmp_path, *lines):
    (tmp_path / "projects" / "-w").mkdir(parents=True)
    write(tmp_path / "projects" / "-w" / f"{SID}.jsonl", lines)


def drawn_ids(root, tmp_path, now=T + MIN):
    return [r["id"] for r in panel(root, tmp_path, now)]


def test_a_request_that_names_one_item_is_a_row_while_no_answer_is_written(root, tmp_path):
    ask(root, "where is demo#7 now?", T)
    rid = promise(root, T + 1000)
    (row,) = panel(root, tmp_path)
    assert (row["id"], row["state"]) == (rid, "working")
    assert by_id(root)[rid]["item"] == "demo#7"


@pytest.mark.parametrize("text", ["merge demo#7 into demo#8", "check account q17", "count to 7", "please check the demo build"])
def test_a_request_that_does_not_name_exactly_one_item_is_not_linked(root, text):
    ask(root, text, T)
    rid = promise(root, T + 1000)
    assert "item" not in by_id(root)[rid]


def test_a_linked_promise_that_is_itself_held_is_in_its_own_row(root, tmp_path, monkeypatch):
    ask(root, "where is demo#7 now?", T)
    rid = promise(root, T + 1000)
    monkeypatch.setattr(CP.SS, "held", lambda *a: [held(rid)])
    rows = CP.panel(root, NAME, SimpleNamespace(), tmp_path / "projects", "Rowan", T + MIN, {})
    assert [(r.get("id"), r["answer"]) for r in rows] == [(rid, rid)]


def test_the_item_link_changes_no_row():
    asked = {"id": f"r:{NAME}:1", "title": "check the demo build", "mid": "u1"}
    plain = [{"id": f"r:{NAME}:{n}", "opened_at": T + n * 1000, "text": "Looking.", "asked": asked} for n in (2, 3)]
    linked = [plain[0], {**plain[1], "item": "demo#7"}]
    first, second, answer = plain[0]["id"], plain[1]["id"], f"r:{NAME}:4"
    for answered, replies in (({}, []), ({second: answer}, []), ({first: answer}, [held(answer, mid="u1")]), ({}, [held(first, mid="u1")])):
        assert promiserows.compute(linked, answered, replies) == promiserows.compute(plain, answered, replies)


def test_a_linked_record_stays_open_and_the_lead_is_still_told(root):
    ask(root, "where is demo#7 now?", T)
    rid = promise(root, T)
    sent = []
    PWA.expire(root, NAME, T + HOUR, HOUR, lambda session, text: sent.append(text) or 0)
    assert len(sent) == 1 and rid in sent[0]
    assert by_id(root)[rid]["state"] == PM.OPEN


@pytest.mark.parametrize("cleared", [False, True], ids=["before the first round", "after a clear"])
def test_an_arrived_row_carries_the_id_the_thread_draws_its_prompt_under(root, tmp_path, monkeypatch, cleared):
    transcript(tmp_path, user("h1", 0, ASKED), assistant("a2", 3, say("[pre-answer] Looking.")), assistant("a3", 9, say("[answer] Here it is.")))
    ask(root, ASKED, T0_MS)
    rid = promise(root, T0_MS + 3000, "[pre-answer] Looking.")
    result(root, T0_MS + 9000, rid)
    sid = SID
    if cleared:      # the record has the prompt's id in a transcript the session has left since
        with feed(tmp_path) as settings:
            round_of(tmp_path, monkeypatch, settings, T0_MS + MIN)
        assert by_id(root)[rid]["asked"]["mid"] == "h1"
        sid = OTHER_SID
        write(tmp_path / "projects" / "-w" / f"{sid}.jsonl", [user("h2", 30, "one more thing")])
    sess = SimpleNamespace(name=NAME, agent_id="", cwd="/w", session_id=sid, status="idle", sleeping=None, pid=1)
    thread = CV.answer(name=NAME, sess=sess, projects_dir=tmp_path / "projects", owner="Rowan", n=50, before=None, after=None, host="", cache={}, state_dir=root)
    (prompt,) = [m["uuid"] for m in thread["messages"] if m["role"] == "user" and ASKED in json.dumps(m)]
    (row,) = CP.panel(root, NAME, sess, tmp_path / "projects", "Rowan", T0_MS + MIN, {})
    assert (row["id"], row["state"], row["mid"]) == (rid, "arrived", prompt)


MAIN_KEYS = ("id", "session", "sid", "reply_id", "opened_at", "text", "state")


def as_main_wrote_them(root):
    """Cut each record to the fields it had before records named their request: no `asked`, no `item`."""
    for path, _ in PM.entries(root):
        rec = json.loads(path.read_text("utf-8"))
        path.write_text(json.dumps({k: rec[k] for k in MAIN_KEYS}) + "\n", "utf-8")


def test_the_first_round_gives_an_older_record_its_request_so_one_message_is_one_row(root, tmp_path, monkeypatch):
    mid = ask(root, "> quoted words\ncheck the demo build", T)
    rids = [promise(root, T + 1000), promise(root, T + 2000)]
    as_main_wrote_them(root)
    assert drawn_ids(root, tmp_path) == rids[::-1]
    with feed(tmp_path) as settings:
        round_of(tmp_path, monkeypatch, settings, T + MIN)
    (row,) = panel(root, tmp_path)
    assert (row["n"], row["text"]) == (2, "check the demo build")
    assert [(r["asked"]["id"], r["state"]) for r in by_id(root).values()] == [(mid, PM.OPEN)] * 2


def test_an_older_record_whose_request_names_an_item_is_linked_by_the_first_round(root, tmp_path, monkeypatch):
    ask(root, "where is demo#7 now?", T)
    rid = promise(root, T + 1000)
    as_main_wrote_them(root)
    with feed(tmp_path) as settings:
        round_of(tmp_path, monkeypatch, settings, T + MIN)
    assert drawn_ids(root, tmp_path) == [rid]
    assert (by_id(root)[rid]["item"], by_id(root)[rid]["state"]) == ("demo#7", PM.OPEN)


@pytest.mark.parametrize("case", ["a turn something else started", "a reply no longer in the store"])
def test_an_older_record_with_no_request_to_find_stays_as_it_was(root, tmp_path, monkeypatch, case):
    ask(root, "check the demo build", T)
    rid = promise(root, T + 1000)
    as_main_wrote_them(root)
    if case == "a turn something else started":      # such a record is no longer opened; the older ones are there: another's message stands between his and the reply
        (store,) = (root / "chat-record" / "store").glob("*.jsonl")
        first, *rest = store.read_text("utf-8").splitlines()
        other = {**json.loads(first), "id": f"r:{NAME}:99", "from": "other"}
        store.write_text("\n".join([first, json.dumps(other), *rest]) + "\n", "utf-8")
    if case == "a reply no longer in the store":
        ((path, rec),) = PM.entries(root)
        path.write_text(json.dumps({**rec, "id": rid + "0", "reply_id": rid + "0"}), "utf-8")
        rid += "0"
    with feed(tmp_path) as settings:
        round_of(tmp_path, monkeypatch, settings, T + MIN)
    (rec,) = PM.all_records(root)
    assert (rec["id"], "asked" in rec, "item" in rec, rec["state"]) == (rid, False, False, PM.OPEN)


@pytest.mark.parametrize("on_board, item", [(True, "demo#7"), (False, None)])
def test_a_hand_off_filed_as_an_item_links_the_record(root, tmp_path, monkeypatch, on_board, item):
    transcript(tmp_path, user("h1", 0, ASKED),
               assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code="codemode.stackshot_message({to: 'demo-worker', text: 'go'})"), "tool_use"),
               sent_result("toolu_M", 2, "m-0a1b2c3d"),
               assistant("a2", 3, say("[pre-answer] Looking.")))
    ask(root, ASKED, T0_MS)
    rid = promise(root, T0_MS + 3000, "[pre-answer] Looking.")
    items = [filed("m-0a1b2c3d")] if on_board else [filed("m-99999999")]
    with feed(tmp_path, *items) as settings:
        round_of(tmp_path, monkeypatch, settings, T0_MS + MIN)
    assert drawn_ids(root, tmp_path, T0_MS + MIN) == [rid]
    assert (by_id(root)[rid].get("item"), by_id(root)[rid]["state"]) == (item, PM.OPEN)


def test_an_item_the_session_created_for_the_request_links_the_record(root, tmp_path, monkeypatch):
    code = "codemode.stackshot_create({subject: 'demo', board: 'demo', mover: 'demo-worker'})"
    transcript(tmp_path, user("h1", 0, ASKED),
               assistant("a1", 1, use("toolu_C", "mcp__portal__portal_codemode_execute", code=code), "tool_use"),
               made("toolu_C", 2, "created [demo#9](x)"),
               assistant("a2", 3, say("[pre-answer] Looking.")))
    ask(root, ASKED, T0_MS)
    rid = promise(root, T0_MS + 3000, "[pre-answer] Looking.")
    with feed(tmp_path) as settings:
        round_of(tmp_path, monkeypatch, settings, T0_MS + MIN)
    assert drawn_ids(root, tmp_path, T0_MS + MIN) == [rid]
    assert (by_id(root)[rid]["item"], by_id(root)[rid]["state"]) == ("demo#9", PM.OPEN)
