"""The panel's read of the chat store stays cheap while the transcript and the store grow (panelstore.py), on made-up lines under tmp_path.

Held here:
  - a store with 2000 lines is read and parsed once, not once per request, while the transcript grows on every request (counted, not timed);
  - a store that grows by a line is read from its new lines on: each line is parsed once over the whole run, and a void line, a half line or a file that shrank
    make a whole read, with the lines the whole read gives;
  - the match of the store's lines to the transcript's, kept from one call to the next (panelstore._Pairing), is the match a call from nothing gives, for any
    mix of added transcript lines, added store lines, repeated words and words inside one another.
Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import os
import random
import shutil
from types import SimpleNamespace

import pytest

from sala_web import chatpage as CP
from sala_web import chatstore as CS
from sala_web import chatturns as CT
from sala_web import chatview as CV
from sala_web import panelstore as PS
from test_strip_facts import T0, assistant, say, user

NAME = "demo-a"
SID = "00000000-0000-0000-0000-00000000aaaa"
N = 2000


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_age_roll(monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)


def text(i: int) -> str:
    return f"message number {i} about the demo topic"


def put_store(state, i: int) -> None:
    ms = int((T0 + i) * 1000 + 300)
    if i % 2 == 0:
        CS.write_input(state, NAME, text(i), "hook-prompt", ts_ms=ms)
    else:
        CS.write_reply(state, NAME, text(i), ts_ms=ms)


def transcript_line(i: int) -> str:
    d = user(f"u{i}", i, text(i)) if i % 2 == 0 else assistant(f"u{i}", i, say(text(i)))
    return json.dumps(d) + "\n"


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv(CV.FLAG, raising=False)
    state, projects = tmp_path / "state", tmp_path / "projects"
    state.mkdir()
    (projects / "-w").mkdir(parents=True)
    tr = projects / "-w" / f"{SID}.jsonl"
    tr.write_text("".join(transcript_line(i) for i in range(N)), encoding="utf-8")
    for i in range(N):
        put_store(state, i)
    sess = SimpleNamespace(cwd="/w", session_id=SID, status="busy", sleeping=None, pid=1)
    return SimpleNamespace(state=state, projects=projects, tr=tr, sess=sess, cache={}, step=0)


def request(w):
    """One poll of the page while a turn is busy: a line more in the transcript, the page assembled again."""
    i = N + w.step
    with open(w.tr, "a", encoding="utf-8") as f:
        f.write(transcript_line(i))
    w.step += 1
    return CP.assemble(name=NAME, display="A", owner="Rowan", sess=w.sess, projects_dir=w.projects, zone=None, now_ms=int((T0 + i + 1) * 1000),
                       board_doc={"sessions": {}}, cache=w.cache, rendered_dir=w.state)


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


def test_a_growing_transcript_does_not_read_an_unchanged_store_again(world, monkeypatch):
    request(world)      # the first read of the day
    seen = counted(monkeypatch)
    for _ in range(30):
        request(world)
    assert seen == {"parsed": 0, "lines": 0}


def test_a_store_that_grew_is_read_from_its_new_lines_only(world, monkeypatch):
    request(world)
    seen = counted(monkeypatch)
    for k in range(10):
        put_store(world.state, N + k)
        request(world)
    assert seen == {"parsed": 10, "lines": 10}


def test_the_lines_read_from_the_tail_are_the_lines_of_a_whole_read(world):
    cache: dict = {}
    PS.lines_of(world.state, NAME, cache)
    for k in range(5):
        put_store(world.state, N + k)
        got = PS.lines_of(world.state, NAME, cache)
        whole = CV._lines(CS.lines(world.state, NAME), CT._mark_re(""))
        assert [(x.r["id"], x.ts, x.words, x.role, x.shown) for x in got] == [(x.r["id"], x.ts, x.words, x.role, x.shown) for x in whole]


def test_a_void_line_a_half_line_or_a_shorter_file_makes_a_whole_read(world):
    cache: dict = {}
    first = PS.lines_of(world.state, NAME, cache)
    CS.write_input(world.state, NAME, "an owner's line", "hook-prompt", ts_ms=int((T0 + N) * 1000))
    CS.write_input(world.state, NAME, "a second one", "hook-prompt", ts_ms=int((T0 + N + 1) * 1000))
    path = CS._dir(world.state) / f"{CS._stem(NAME)}.jsonl"
    victim = CS.lines(world.state, NAME)[-1]["id"]
    with open(path, "ab") as f:
        f.write((json.dumps({"id": "void-1", "kind": "void", "ref": victim, "ts": int((T0 + N + 2) * 1000)}) + "\n").encode())
    got = PS.lines_of(world.state, NAME, cache)
    assert [x.r["id"] for x in got] == [x.r["id"] for x in CV._lines(CS.lines(world.state, NAME), CT._mark_re(""))]
    assert [x.shown for x in got][-1] is False and len(got) == len(first) + 2
    with open(path, "ab") as f:
        f.write(b'{"id": "half"')
    half = PS.lines_of(world.state, NAME, cache)
    assert [x.r["id"] for x in half] == [x.r["id"] for x in got]
    with open(path, "rb") as f:
        whole = f.read()
    os.truncate(path, len(whole) - 200)
    cut = PS.lines_of(world.state, NAME, cache)
    assert [x.r["id"] for x in cut] == [x.r["id"] for x in CV._lines(CS.lines(world.state, NAME), CT._mark_re(""))]


def line(words: str, ts: float):
    return SimpleNamespace(words=words, ts=ts)


WORDS = ["ok", "go on", "go on please", "yes", "deploy it", "deploy it now", "stop", "", "a", "ab", "b"]


@pytest.mark.parametrize("seed", range(40))
def test_the_match_kept_between_calls_is_the_match_from_nothing(seed):
    rnd = random.Random(seed)
    span = CV.MATCH_MS * rnd.choice([0.2, 1.0, 5.0])
    kept = PS._Pairing()
    lines: list = []
    ts: list[float] = []
    texts: list[str] = []
    for _ in range(60):
        if rnd.random() < 0.5:
            for _ in range(rnd.randint(0, 3)):
                ts.append(rnd.uniform(0, span))
                texts.append(rnd.choice(WORDS))
        if rnd.random() < 0.5:
            for _ in range(rnd.randint(0, 3)):
                lines.append(line(rnd.choice(WORDS), rnd.uniform(0, span)))
        if rnd.random() < 0.05:
            lines = lines[rnd.randint(0, len(lines)):]
        if rnd.random() < 0.03:
            ts, texts = ts[:len(ts) // 2], texts[:len(texts) // 2]
        want = PS._pair(list(lines), list(ts), list(texts))
        got = kept.run(list(lines), list(ts), list(texts))
        assert {i: id(x) for i, x in got.items()} == {i: id(x) for i, x in want.items()}
