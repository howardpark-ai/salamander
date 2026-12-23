"""The panel's store work is kept for each session, so a poll that goes round many sessions does not read each one's store again (panelstore.slot,
stripsource._with_store), on made-up lines under tmp_path.

Held here:
  - sessions read in turn through ONE cache, each with a growing transcript and an unchanged store: after the first round no store line is parsed or drawn
    again (counted, not timed);
  - the work of one session is not thrown out by another: the cache keeps at most panelstore.SLOTS sets, the least recently used first;
  - the rows a shared cache gives are the rows a cold cache gives, with a void line and a half line in a store (a whole read) and a store that grew;
  - two requests of the same session at once on one cache (the page's threadpool) give what each gives alone: one waits while the other works on the slot.
Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import shutil
import threading
from types import SimpleNamespace

import pytest

from sala_web import chatpage as CP
from sala_web import chatstore as CS
from sala_web import chatview as CV
from sala_web import panelstore as PS
from sala_web import stripsource as SSRC
from test_strip_facts import T0, assistant, say, user

N = 60
NAMES = ["demo-a", "demo-b", "demo-c"]


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_age_roll(monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)


def text(name: str, i: int) -> str:
    return f"message number {i} of {name} about the demo topic"


def transcript_line(name: str, i: int) -> str:
    d = user(f"{name}-u{i}", i, text(name, i)) if i % 2 == 0 else assistant(f"{name}-u{i}", i, say(text(name, i)))
    return json.dumps(d) + "\n"


def put_store(state, name: str, i: int) -> None:
    ms = int((T0 + i) * 1000 + 300)
    if i % 2 == 0:
        CS.write_input(state, name, text(name, i), "hook-prompt", ts_ms=ms)
    else:
        CS.write_reply(state, name, text(name, i), ts_ms=ms)


class Many:
    """Several chat sessions, each with a transcript and a store, read in turn as one page does: the chat session setting names the one read."""

    def __init__(self, tmp, monkeypatch, names):
        monkeypatch.setenv("SALA_CONFIG", str(tmp / "no-such-config"))
        monkeypatch.delenv(CV.FLAG, raising=False)
        self.monkeypatch = monkeypatch
        self.state, self.projects = tmp / "state", tmp / "projects"
        self.state.mkdir()
        (self.projects / "-w").mkdir(parents=True)
        self.names, self.steps, self.cache = names, {}, {}
        self.tr, self.sess = {}, {}
        for k, name in enumerate(names):
            sid = f"00000000-0000-0000-0000-00000000{k:04d}"
            self.tr[name] = self.projects / "-w" / f"{sid}.jsonl"
            self.tr[name].write_text("".join(transcript_line(name, i) for i in range(N)), encoding="utf-8")
            for i in range(N):
                put_store(self.state, name, i)
            self.sess[name] = SimpleNamespace(cwd="/w", session_id=sid, status="busy", sleeping=None, pid=1)
            self.steps[name] = 0

    def request(self, name, cache=None, grow=True):
        if grow:
            with open(self.tr[name], "a", encoding="utf-8") as f:
                f.write(transcript_line(name, N + self.steps[name]))
            self.steps[name] += 1
        i = N + self.steps[name]
        self.monkeypatch.setenv("SALA_CHAT_SESSION", name)
        return CP.assemble(name=name, display="A", owner="Rowan", sess=self.sess[name], projects_dir=self.projects, zone=None, now_ms=int((T0 + i + 1) * 1000),
                           board_doc={"sessions": {}}, cache=self.cache if cache is None else cache, rendered_dir=self.state)


@pytest.fixture
def many(tmp_path, monkeypatch):
    return Many(tmp_path, monkeypatch, NAMES)


def counted(monkeypatch):
    seen = {"parsed": 0, "lines": 0}
    rows_of, line = PS._rows_of, CV._Line

    def counting_rows(data):
        rows = rows_of(data)
        seen["parsed"] += len(rows)
        return rows

    class CountingLine(line):
        __slots__ = ()

        def __init__(self, *a, **kw):
            seen["lines"] += 1
            super().__init__(*a, **kw)

    monkeypatch.setattr(PS, "_rows_of", counting_rows)
    monkeypatch.setattr(CV, "_Line", CountingLine)
    return seen


def test_sessions_read_in_turn_do_not_read_each_others_store_again(many, monkeypatch):
    for name in NAMES:
        many.request(name)      # the first read of each
    seen = counted(monkeypatch)
    whole = []
    real_whole = PS._whole
    monkeypatch.setattr(PS, "_whole", lambda *a: whole.append(a[1]) or real_whole(*a))
    for _ in range(4):
        for name in NAMES:
            many.request(name)
    assert seen == {"parsed": 0, "lines": 0}
    assert whole == []


def test_the_cache_keeps_the_least_recently_used_sessions_work_out_past_its_bound(monkeypatch):
    monkeypatch.setattr(PS, "SLOTS", 2)
    cache: dict = {}
    a = PS.slot(cache, "/srv/u/state", "demo-a", "p-a")
    PS.slot(cache, "/srv/u/state", "demo-b", "p-b")
    assert PS.slot(cache, "/srv/u/state", "demo-a", "p-a") is a      # a is the more recent now
    PS.slot(cache, "/srv/u/state", "demo-c", "p-c")      # b goes
    assert PS.slot(cache, "/srv/u/state", "demo-a", "p-a") is a
    assert len(cache["store-slots"]) == 2
    assert ("/srv/u/state", "demo-b", "p-b") not in cache["store-slots"]


def facts_with_store(many, name, cache):
    """The strip's facts with the store's lines drawn in (stripsource._with_store), as the panel's gate reads them, and the facts as the transcript gave them."""
    at = T0 + N + many.steps[name] + 1
    many.monkeypatch.setenv("SALA_CHAT_SESSION", name)
    path = many.tr[name]
    facts = SSRC.gather(path, many.state, many.sess[name], at, {})
    done = SSRC._with_store(facts, many.state, name, at, cache, (str(path), path.stat().st_size))
    return facts, done


def motion(doc):
    return json.dumps(doc["motion"], sort_keys=True, default=str)


def test_a_shared_cache_gives_the_rows_a_cold_cache_gives_void_and_half_lines_included(before_the_switch, many):
    for name in NAMES:
        many.request(name)
    # a void line on one store, a half line at the end of another, a whole new line on the third
    void_name, half_name, grown = NAMES
    victim = CS.lines(many.state, void_name)[-1]["id"]
    with open(CS._dir(many.state) / f"{CS._stem(void_name)}.jsonl", "ab") as f:
        f.write((json.dumps({"id": "void-1", "kind": "void", "ref": victim, "ts": int((T0 + N) * 1000)}) + "\n").encode())
    with open(CS._dir(many.state) / f"{CS._stem(half_name)}.jsonl", "ab") as f:
        f.write(b'{"id": "half"')
    put_store(many.state, grown, N + 7)
    for _ in range(3):
        for name in NAMES:
            got = many.request(name)
            assert motion(got) == motion(many.request(name, cache={}, grow=False))
            plain, shared = facts_with_store(many, name, many.cache.setdefault("facts", {}))
            assert shared["messages"] == facts_with_store(many, name, {})[1]["messages"]
            assert shared["replies"] == facts_with_store(many, name, {})[1]["replies"]
    assert any(r.get("void") for r in facts_with_store(many, void_name, {})[1]["replies"])      # the void line took a reply off the screen
    plain, done = facts_with_store(many, grown, {})
    assert len(done["replies"]) == len(plain["replies"]) + 1      # the store's own line (no copy in the transcript) is a reply of the facts


def test_two_requests_of_one_session_at_once_give_what_each_gives_alone(many, monkeypatch):
    """The page assembles in a threadpool on one cache. Request "first" reads the session's facts before its owner's newest message reached the transcript
    (the store holds it: the panel adds it); request "second" reads them after (the transcript's copy is the line: nothing is added). "first" stops after its
    match and waits for "second" to finish: a request that could work on the slot meanwhile would leave "first" to take the plan made for the other facts."""
    name = NAMES[0]
    path, sess = many.tr[name], many.sess[name]
    put_store(many.state, name, N)      # his message, in the store only
    at = T0 + N + 2

    def facts_now():
        return SSRC.gather(path, many.state, sess, at, {}), (str(path), path.stat().st_size)

    early, early_key = facts_now()
    with open(path, "a", encoding="utf-8") as f:
        f.write(transcript_line(name, N))
    late, late_key = facts_now()
    alone = {"first": SSRC._with_store(early, many.state, name, at, {}, early_key), "second": SSRC._with_store(late, many.state, name, at, {}, late_key)}
    assert len(alone["first"]["messages"]) == len(alone["second"]["messages"]) == len(late["messages"])      # one by the store, one by the transcript
    assert alone["first"]["messages"] != alone["second"]["messages"]      # the two answers differ: the run below can tell them apart

    paired, second_done = threading.Event(), threading.Event()
    calls: dict[str, int] = {}
    real = PS._Pairing.update

    def update(self, *a):
        got = real(self, *a)
        me = threading.current_thread().name
        calls[me] = calls.get(me, 0) + 1
        if me == "first" and calls[me] == 2:      # both matches of "first" made, the plan not read yet
            paired.set()
            second_done.wait(1.0)
        return got

    monkeypatch.setattr(PS._Pairing, "update", update)
    cache: dict = {}
    got: dict = {}
    failed: list = []

    def run(who, facts, key, before=None, after=None):
        try:
            if before is not None:
                before.wait(5.0)
            got[who] = SSRC._with_store(facts, many.state, name, at, cache, key)
        except BaseException as ex:      # noqa: BLE001 - raised again below, in the test's own thread
            failed.append(ex)
        finally:
            if after is not None:
                after.set()

    threads = [threading.Thread(target=run, name="first", args=("first", early, early_key)),
               threading.Thread(target=run, name="second", args=("second", late, late_key, paired, second_done))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10.0)
    assert not failed, failed
    assert paired.is_set() and calls.get("second") == 2
    for who in ("first", "second"):
        assert got[who]["messages"] == alone[who]["messages"]
        assert got[who]["replies"] == alone[who]["replies"]
