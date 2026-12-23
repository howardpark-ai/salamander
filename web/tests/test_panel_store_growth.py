"""The panel's read of the chat store stays cheap while the transcript and the store grow (panelstore.py), on made-up lines under tmp_path.

Held here:
  - a store with 2000 lines is read and parsed once, not once per request, while the transcript grows on every request (counted, not timed);
  - a store that grows by a line is read from its new lines on: each line is parsed once over the whole run, and a void line, a half line or a file that shrank
    make a whole read, with the lines the whole read gives;
  - the panel's read of the file's rows (panelstore._rows_of) is the store's own, on lines of every kind, and its one-pass read of the rows (panelstore._cols)
    is the store's fold and the screen's reading of the lines;
  - the facts the panel corrects with a memo kept from call to call (panelstore.apply) are the facts a call from nothing gives and the module text's rule
    done line by line, and no later call changes an answer given before;
  - the match of the store's lines to the transcript's, kept from one call to the next (panelstore._Pairing), is the match a call from nothing gives, for any
    mix of added transcript lines, added store lines, repeated words and words inside one another, and the match from nothing is the rule done line by line.
Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import copy
import json
import os
import random
import shutil
from types import SimpleNamespace

import pytest

from sala_web import chatcausal as CC
from sala_web import chatpage as CP
from sala_web import chatkeep as CK
from sala_web import chatstore as CS
from sala_web import chatturns as CT
from sala_web import chatview as CV
from sala_web import panelstore as PS
from sala_web import stripsource as SS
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
    SS.held(w.sess, w.projects, w.state, T0 + i + 1, w.cache.setdefault("strip", {}), CC._FACTS, CC._LOCK, "Rowan")    # the panel's read when a reply keeps an open record
    return CP.assemble(name=NAME, display="A", owner="Rowan", sess=w.sess, projects_dir=w.projects, zone=None, now_ms=int((T0 + i + 1) * 1000),
                       board_doc={"sessions": {}}, cache=w.cache, rendered_dir=w.state)


def counted(monkeypatch):
    """Counts the store's lines parsed and the lines read as the screen reads them (panelstore._cols), from here on."""
    seen = {"parsed": 0, "lines": 0}
    rows_of, cols = PS._rows_of, PS._cols

    def counting_rows(data):
        rows = rows_of(data)
        seen["parsed"] += len(rows)
        return rows

    def counting_cols(*a, **kw):
        got = cols(*a, **kw)
        seen["lines"] += len(got[0])
        return got

    monkeypatch.setattr(PS, "_rows_of", counting_rows)
    monkeypatch.setattr(PS, "_cols", counting_cols)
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


PIECES = [b'{"id": "a", "x": 1}', b'{"id": "b"}  ', b'{"id": "c"}\r', b' {"id": "d"}', b'\xef\xbb\xbf{"id": "e"}', b'{"id": "f"', b'}', b'{"id": "g", "s": "\xe2\x82',
          b'\xac"}', b'{"id": 5}', b'[1, 2]', b'"x"', b'', b'   ', b'\x0b', b'{"id": "h"} {"id": "i"}', b'{"id": "j"}, ', b'{"id": "k", "n": NaN}', b'\xff\xfe',
          b'{"id": "l", "u": "\\ud800"}', b'{"id": "m"}\t\r ', b'{"id": "n", "deep": ' + b'[' * 50 + b']' * 50 + b'}', b'{', b'{"id": "o", "t": "a\tb"}', b'null',
          b'{"id": "p"}x', b'\xe2\x82', b'{"id": "q", "k": {"id": 1}}', b'{"a": 1, "id": "r", "a": 2}', b'{"id": "s"}\x0c', b'{"id": "t", "v": tru', b'e}']


@pytest.mark.parametrize("seed", range(10))
def test_the_panels_rows_of_a_file_are_the_rows_the_store_reads(tmp_path, seed):
    """panelstore._rows_of (one decode of the file, a scan a line) gives chatstore._raw's rows for the same file: whole, broken, joined and split lines, two on
    one line, bytes that are no text, a byte order mark, carriage returns and space."""
    rnd = random.Random(5000 + seed)
    root = tmp_path / "state"
    path = CS._dir(root) / f"{CS._stem(NAME)}.jsonl"
    path.parent.mkdir(parents=True)
    for _ in range(300):
        parts = [rnd.choice(PIECES) for _ in range(rnd.randint(0, 12))]
        data = b"".join(p + rnd.choice([b"\n", b"\n", b"\r\n", b"\n\n", b""]) for p in parts)
        path.write_bytes(data)
        assert repr(PS._rows_of(data)) == repr(CS._raw(root, NAME))      # repr: a NaN is no equal of itself


BODIES = ["go on", "  go   on  ", "<!-- sala --> a relayed line", "[stackshot demo] a note", "from: demo-b\n[note] hello",
          "<system-reminder>sent from the web</system-reminder> go on", "[open-reply r1] yes", "No response requested.", "", "   ", "[for demo-b] done",
          "done\n\nWrite-up: none", "Write-up: none", 5, None]


def a_row(rnd: random.Random, ids: list[str]) -> dict:
    """A store row as chatstore._raw reads it (a string id), any field missing or odd, and now and then one whose number or time no reader can read."""
    d = {"id": rnd.choice(ids)}
    for key, values in (("kind", ["text"] * 6 + ["void", "claim", "turn_end", "note", 3]), ("from", ["user", "user", "demo-a", "other", ""]), ("to", ["user", "demo-a"]),
                        ("status", ["ok", "ok", "ok", "refused", None]), ("src", ["hook-prompt", "web", "hook-stop", ""]), ("body", BODIES),
                        ("seq", [1, 2, 0, None, "7", 2.5, True]), ("ts", [1000, 2000, 1500.5, None, "12", True, 0]), ("ref", ids)):
        if rnd.random() < 0.9:
            d[key] = rnd.choice(values)
    if rnd.random() < 0.01:
        d[rnd.choice(["seq", "ts"])] = rnd.choice(["x", [1]])
    return d


def read_as_columns(read, rows: list[dict], by: str):
    """(ids, times, words, roles, drawn, nothing to read, who starts the next turn) of a read of `rows`, or the name of what it raised."""
    try:
        got, after = read(copy.deepcopy(rows), by)
    except Exception as ex:      # noqa: BLE001 - which lines fail is part of what is compared
        return type(ex).__name__
    return got.ids, got.ts, got.words, got.role, got.shown, got.void, after


def by_after(rows: list[dict], by: str) -> str:
    """Who started the turn the next reply answers once the folded `rows` are read (chatview._lines' `by`), starting from `by`."""
    for r in reversed(rows):
        if r.get("kind") == "text" and isinstance(r.get("id"), str):
            if r["from"] == "other":
                return "other"
            if r["from"] == "user":
                return "human"
    return by


def by_the_screen(rows: list[dict], by: str):
    folded = CS._fold(rows)
    return PS._Lines.of(CV._lines(folded, CT._mark_re(""), by)), by_after(folded, by)


@pytest.mark.parametrize("seed", range(20))
def test_the_one_pass_read_is_the_fold_and_the_screens_reading(seed):
    """panelstore._cols gives what chatstore._fold and chatview._lines give (and the turn's starter after them), on rows of every kind: control lines, voided and refused lines,
    delivered messages, another's message, stubs, odd fields, a repeated id and a line no reader can read."""
    rnd = random.Random(3000 + seed)
    for _ in range(20):
        ids = [f"r:demo-a:{k}" for k in range(rnd.randint(1, 12))]
        rows = [a_row(rnd, ids) for _ in range(rnd.randint(0, 30))]
        by = rnd.choice(["human", "other"])
        want = read_as_columns(by_the_screen, rows, by)
        assert read_as_columns(lambda r, b: PS._cols(r, CT._mark_re(""), b), rows, by) == want


def line(words: str, ts: float, void: bool = False):
    return SimpleNamespace(words=words, ts=ts, void=void)


WORDS = ["ok", "go on", "go on please", "yes", "deploy it", "deploy it now", "stop", "", "a", "ab", "b", "No response requested.", "it said No response requested. to me"]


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
                lines.append(line(rnd.choice(WORDS), rnd.uniform(0, span), rnd.random() < 0.3))
        if rnd.random() < 0.05:
            lines = lines[rnd.randint(0, len(lines)):]
        if rnd.random() < 0.03:
            ts, texts = ts[:len(ts) // 2], texts[:len(texts) // 2]
        want = PS._pair(list(lines), list(ts), list(texts))
        got = kept.run(list(lines), list(ts), list(texts))
        assert {i: id(x) for i, x in got.items()} == {i: id(x) for i, x in want.items()}


@pytest.mark.parametrize("seed", range(12))
def test_the_match_of_a_long_day_of_few_words_is_the_match_from_nothing(seed):
    """Many lines of one text (past the count where the match looks at the time window first), and lines that come in time order (kept by appending)."""
    rnd = random.Random(1000 + seed)
    kept = PS._Pairing()
    lines: list = []
    ts: list[float] = []
    texts: list[str] = []
    clock = 0.0
    for _ in range(80):
        for _ in range(rnd.randint(0, 4)):
            clock += rnd.uniform(0, CV.MATCH_MS / 8)
            ts.append(clock if rnd.random() < 0.9 else rnd.uniform(0, clock))
            texts.append(rnd.choice(WORDS[:3]))
        for _ in range(rnd.randint(0, 3)):
            lines.append(line(rnd.choice(WORDS[:3]), rnd.uniform(max(0.0, clock - CV.MATCH_MS), clock + 1000)))
        want = PS._pair(list(lines), list(ts), list(texts))
        got = kept.run(list(lines), list(ts), list(texts))
        assert {i: id(x) for i, x in got.items()} == {i: id(x) for i, x in want.items()}


def by_the_rule(lines: list, ts: list[float], texts: list[str]) -> dict[int, object]:
    """_Pairing's rule done line by line with no index: per store line in order, the unused transcript line within MATCH_MS of the same words, else of words
    inside one another, nearest in time and then the lower index; a line with nothing to read takes words inside one another only from a transcript line with
    nothing to read."""
    out: dict[int, object] = {}
    for ln in lines:
        if not ln.words:
            continue
        near = [i for i in range(len(ts)) if i not in out and ln.ts - CV.MATCH_MS <= ts[i] <= ln.ts + CV.MATCH_MS]
        pick = [i for i in near if texts[i] == ln.words] or [i for i in near if CV._same_words(texts[i], ln.words) and (not ln.void or CK.is_void(texts[i], "other"))]
        if pick:
            out[min(pick, key=lambda i: (abs(ts[i] - ln.ts), i))] = ln
    return out


@pytest.mark.parametrize("seed", range(16))
def test_the_match_from_nothing_is_the_rule_line_by_line(seed):
    """A transcript in time order and out of it, times that tie, many lines of one text and texts that come once."""
    rnd = random.Random(4000 + seed)
    for _ in range(6):
        span = CV.MATCH_MS * rnd.choice([0.5, 2.0, 8.0])
        ts = [rnd.randint(0, 60) * span / 60 for _ in range(rnd.randint(0, 200))]
        if rnd.random() < 0.5:
            ts.sort()
        few = rnd.random() < 0.5
        texts = [rnd.choice(WORDS[:2] if few else WORDS) for _ in ts]
        lines = [line(rnd.choice(WORDS), rnd.uniform(0, span), rnd.random() < 0.3) for _ in range(rnd.randint(0, 120))]
        got = PS._pair(list(lines), list(ts), list(texts))
        assert {i: id(x) for i, x in got.items()} == {i: id(x) for i, x in by_the_rule(lines, ts, texts).items()}


REPLY_WORDS = ["done", "done it", "the build is green", "", "yes"]
OWNER_TEXTS = ["go on", "go on please", "<system-reminder>a note</system-reminder> go on", "[open-reply r1] yes", "stop", ""]


def apply_line_by_line(facts: dict, lines, since: float) -> dict:
    """panelstore.apply as the module text says it, with nothing kept and no index: each role's store lines from `since` (less the screen's slack) matched by
    the rule line by line (by_the_rule), a transcript reply that took a line the screen does not draw made void, and every drawn line with words that took no
    transcript line added in the store's order (an owner's that is no click, and not the shorter of two of the same words within DUP_MS)."""
    lo = (since - CV.SLACK_S) * 1000
    keep = [k for k in range(len(lines)) if lines.ts[k] >= lo]
    if not keep:
        return facts
    replies, messages = facts.get("replies", []), facts.get("messages", [])
    held: set[int] = set()
    voids: set[int] = set()
    for role, items in (("assistant", replies), ("user", messages)):
        ks = [k for k in keep if lines.role[k] == role]
        rows = [line(lines.words[k] if role == "assistant" or lines.shown[k] else "", lines.ts[k]) for k in ks]      # a refused owner's line takes none
        place = {id(r): k for r, k in zip(rows, ks)}
        got = by_the_rule(rows, [x["ts"] * 1000 for x in items], [PS._words(role, x.get("text") or "") for x in items])
        for i, r in got.items():
            held.add(place[id(r)])
            if role == "assistant" and not lines.shown[place[id(r)]]:
                voids.add(i)
    add_r: list[int] = []
    add_m: list[tuple[int, int | None]] = []
    twin: list[int] = []
    for k in keep:
        words = lines.words[k]
        if k in held or not lines.shown[k] or not words:
            continue
        if lines.role[k] == "assistant":
            add_r.append(k)
        elif not CT.is_click(words):
            near = next((x for x in reversed(twin) if lines.ts[k] - lines.ts[x] <= CV.DUP_MS and CV._same_words(lines.words[x], words)), None)
            if near is not None and len(lines.words[near]) >= len(words):
                continue
            twin.append(k)
            add_m.append((k, near))
    if not (voids or add_r or add_m):
        return facts
    out_r = [{**{k: v for k, v in r.items() if k != "text"}, "void": True} if i in voids else r for i, r in enumerate(replies)]
    out_r += [{"uuid": lines.ids[k], "ts": lines.ts[k] / 1000, "turn": lines.ids[k], "text": lines.words[k]} for k in add_r]
    out_m = list(messages)
    for k, near in add_m:
        if near is not None:
            out_m = [m for m in out_m if m.get("id") != lines.ids[near]]
        out_m.append({"id": lines.ids[k], "ts": lines.ts[k] / 1000, "text": lines.words[k], "turn": lines.ids[k]})
    return {**facts, "messages": out_m, "replies": out_r}


@pytest.mark.parametrize("seed", range(30))
def test_the_facts_a_kept_memo_gives_are_the_facts_from_nothing(seed):
    """panelstore.apply with the memo a slot keeps from call to call gives what a call with no memo gives, and both give the module text's rule done line by
    line, as the transcript and the store grow, the store is read again as new objects, cut, or changed in a line before its end (a line voided, worded or
    written by another), two lines of the same words come close together, and the time the facts start moves; the facts passed in are left as they were, and
    so is every answer given before (the lines a plan adds are handed to each call it answers)."""
    rnd = random.Random(2000 + seed)
    span = CV.MATCH_MS * rnd.choice([0.5, 3.0])
    memo: dict = {}
    given: list[tuple[dict, str]] = []
    replies: list[dict] = []
    messages: list[dict] = []
    cols = {"ids": [], "ts": [], "words": [], "role": [], "shown": []}
    lines = PS._Lines()
    since = 0.0
    for step in range(50):
        for _ in range(rnd.randint(0, 3)):
            n = len(replies) + len(messages)
            if rnd.random() < 0.5:
                replies.append({"uuid": f"t{n}", "ts": rnd.uniform(0, span) / 1000, "turn": f"t{n}", "text": rnd.choice(REPLY_WORDS)})
                if rnd.random() < 0.05:
                    del replies[-1]["text"]      # a void reply has no text
                elif rnd.random() < 0.05:
                    replies[-1]["text"] = None
            else:
                messages.append({"id": f"t{n}", "ts": rnd.uniform(0, span) / 1000, "text": rnd.choice(OWNER_TEXTS + [None]), "turn": f"t{n}"})
        grew = False
        for _ in range(rnd.randint(0, 3)):
            asst = rnd.random() < 0.5
            cols["ids"].append(f"s{step}-{len(cols['ids'])}")
            close = cols["ts"] and rnd.random() < 0.3      # a line written just after the one before (within DUP_MS or a little past it)
            cols["ts"].append(cols["ts"][-1] + rnd.uniform(0, 2 * CV.DUP_MS) if close else rnd.uniform(0, span))
            cols["role"].append("other" if rnd.random() < 0.05 else "assistant" if asst else "user")
            cols["words"].append(rnd.choice(REPLY_WORDS) if asst else CS._norm(rnd.choice(OWNER_TEXTS)))
            cols["shown"].append(rnd.random() < 0.8)
            grew = True
        if cols["ids"] and rnd.random() < 0.15:      # a line before the end read otherwise (a whole read after a void line, an edit)
            k = rnd.randrange(len(cols["ids"]))
            what = rnd.choice(["shown", "words", "role", "ts"])
            if what == "shown":
                cols["shown"][k] = not cols["shown"][k]
            elif what == "words":
                cols["words"][k] = rnd.choice(REPLY_WORDS + [CS._norm(t) for t in OWNER_TEXTS])
            elif what == "role":
                cols["role"][k] = rnd.choice(["assistant", "user", "other"])
            else:
                cols["ts"][k] = rnd.uniform(0, span)
            grew = True
        if rnd.random() < 0.05:
            cut = rnd.randint(0, len(cols["ids"]))
            cols = {k: v[cut:] for k, v in cols.items()}
            grew = True
        if rnd.random() < 0.04:
            replies, messages = replies[:len(replies) // 2], messages[:len(messages) // 2]
        if rnd.random() < 0.1:
            since = rnd.uniform(0, span / 1000) + CV.SLACK_S
        if grew or rnd.random() < 0.1:
            lines = PS._Lines(cols["ids"], cols["ts"], cols["words"], cols["role"], cols["shown"])
        facts = {"replies": [dict(r) for r in replies], "messages": [dict(m) for m in messages], "other": step}
        before = json.dumps(facts, sort_keys=True)
        want = PS.apply(facts, lines, since)
        assert want == apply_line_by_line(facts, lines, since)
        got = PS.apply(facts, lines, since, memo)
        assert got == want
        assert json.dumps(facts, sort_keys=True) == before
        given.append((got, json.dumps(got, sort_keys=True)))
    assert [json.dumps(g, sort_keys=True) for g, _ in given] == [s for _, s in given]
