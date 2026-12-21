"""The reader of the strip's facts (`stripfacts.read_facts`), on small made-up transcripts written under pytest's tmp_path (removed by pytest).

Held here: what counts as his message (human, typed or queued, the sala mark first, a queued attachment, slash command; never a peer, a notice or a sidechain);
what a launch is (a background Agent or Bash, a stackshot message found by the call's text, not a foreground Agent, a Monitor or a plain Bash); how a notice
becomes an end (the status map, no tool-use-id resolved by its task-id or dropped, "waiting on its own background work" dropped, a notice that lands in the open turn shares its turn);
that a peer reply ends a message launch only by id (the sender's `message id m-...` and the reply header's ` · re m-...`) and otherwise ends nothing; the drawn lines of both log files; the window that grows until it reaches back past `since`; the cache."""

from __future__ import annotations

import calendar
import json
from pathlib import Path

import pytest

from sala_web import chatturns as CT
from sala_web import stripfacts as SF
from sala_web import stripproject as SP

HERE = Path(__file__).parent
T0 = calendar.timegm((2026, 12, 7, 1, 0, 0))


def iso(sec: float) -> str:
    ms = int(round(sec * 1000))
    return "2026-12-07T01:%02d:%02d.%03dZ" % (ms // 60000, ms // 1000 % 60, ms % 1000)


def user(uuid, sec, text, origin="human", **kw):
    d = {"type": "user", "uuid": uuid, "timestamp": iso(sec), "isSidechain": False, "message": {"role": "user", "content": text}}
    if origin:
        d["origin"] = {"kind": origin}
    d.update(kw)
    return d


def assistant(uuid, sec, content, stop="end_turn", **kw):
    d = {"type": "assistant", "uuid": uuid, "timestamp": iso(sec), "isSidechain": False,
         "message": {"role": "assistant", "model": "m", "stop_reason": stop, "content": content}}
    d.update(kw)
    return d


def say(text):
    return [{"type": "text", "text": text}]


def use(ident, name, **inp):
    return [{"type": "tool_use", "id": ident, "name": name, "input": inp}]


def notice(ident, status="completed", summary="Task finished"):
    tag = f"<tool-use-id>{ident}</tool-use-id>\n" if ident else ""
    return f"<task-notification>\n<task-id>t</task-id>\n{tag}<status>{status}</status>\n<summary>{summary}</summary>\n</task-notification>"


def write(path: Path, lines) -> Path:
    path.write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")
    return path


def read(path, now=T0 + 3600, since=None, logs=(), cache=None):
    return SF.read_facts(path, logs, now, since, cache)


def ids(rows, key="id"):
    return [r[key] for r in rows]


def test_the_fixture_gives_the_facts(tmp_path):
    f = read(HERE / "strip_replay_transcript.jsonl", logs=[tmp_path / "none.1", HERE / "strip_replay_chat_rendered.txt"])
    assert ids(f["messages"]) == ["h1", "h2", "h4"]
    assert [(m["id"], m["turn"], m["text"]) for m in f["messages"]][0] == ("h1", "h1", "check the nightly build")
    assert [(w["id"], w["kind"], w["turn"]) for w in f["launched"]] == [("toolu_A", "agent", "h1"), ("toolu_B", "bash", "h2"), ("toolu_M", "message", "h4")]
    assert f["launched"][2]["text"] == "please look at the log"
    assert [(e["id"], e["status"], e["turn"]) for e in f["ends"]] == [("toolu_B", "failed", "h2"), ("toolu_A", "done", "n2")]
    assert ids(f["replies"], "uuid") == ["a2", "a3", "a5", "a9", "a10", "a11", "a13", "a6"]
    assert ids(f["drawn"], "uuid") == ["h1", "a2", "a6"]
    assert "session" not in f


def test_what_is_his_message(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("typed", 1, "typed one", promptSource="typed"),
        assistant("r0", 2, say("ok")),
        user("queued", 3, "queued one", promptSource="queued"),
        assistant("r1", 4, say("ok")),
        user("mark", 5, "  <!-- sala --> wake", promptSource="typed"),
        user("meta", 6, "skill text", isMeta=True),
        user("peer", 7, "Another Claude session sent a message:\nfrom: x\nhi", origin="peer", isMeta=True),
        user("plugin", 8, "hook text", origin="plugin"),
        assistant("r2", 9, say("ok")),
        user("slash", 10, "<command-name>/model</command-name>\n<command-args>x</command-args>", origin=None),
        user("side", 11, "a subagent's prompt", isSidechain=True),
        {"type": "attachment", "uuid": "qc", "timestamp": iso(12), "isSidechain": False,
         "attachment": {"type": "queued_command", "prompt": "typed while busy", "origin": {"kind": "human"}}},
        {"type": "attachment", "uuid": "qn", "timestamp": iso(13), "isSidechain": False,
         "attachment": {"type": "queued_command", "prompt": notice("toolu_X"), "commandMode": "task-notification"}},
    ])
    f = read(p)
    assert ids(f["messages"]) == ["typed", "queued", "slash", "qc"]
    assert ids(f["ends"]) == ["toolu_X"]         # a queued notice is an end and never a message


def test_what_is_a_launch(tmp_path):
    code = 'async () => { await codemode.stackshot_message({board: "b", to: "p", text: "say \\"hi\\" to it"}); }'
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_1", "Agent", run_in_background="true"), "tool_use"),
        assistant("a2", 2, use("toolu_2", "Agent", description="foreground"), "tool_use"),
        assistant("a3", 3, use("toolu_3", "Bash", run_in_background=True), "tool_use"),
        assistant("a4", 4, use("toolu_4", "Bash", command="ls"), "tool_use"),
        assistant("a5", 5, use("toolu_5", "Monitor", command="tail -f x"), "tool_use"),
        assistant("a6", 6, use("toolu_6", "mcp__portal__portal_codemode_execute", code=code), "tool_use"),
        assistant("a7", 7, use("toolu_7", "mcp__portal__portal_codemode_execute", code="async () => codemode.gbrain_search({q: 1})"), "tool_use"),
        assistant("a8", 8, use("toolu_8", "Bash", run_in_background=True), "tool_use", isSidechain=True),
    ])
    got = [(w["id"], w["kind"]) for w in read(p)["launched"]]
    assert got == [("toolu_1", "agent"), ("toolu_3", "bash"), ("toolu_6", "message")]
    assert read(p)["launched"][2]["text"] == 'say "hi" to it'
    assert {w["turn"] for w in read(p)["launched"]} == {"h"}


def test_a_direct_stackshot_message_call_is_a_launch_but_another_servers_message_is_not(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_1", "mcp__stackshot__message", to=" Agent-A ", text="hello there"), "tool_use"),
        assistant("a2", 2, use("toolu_2", "mcp__other__message", to="agent-a", text="not ours"), "tool_use"),
        assistant("a3", 3, use("toolu_3", "mcp__stackshot2__message", to="agent-a", text="not ours"), "tool_use"),
    ])
    got = read(p)["launched"]
    assert [(w["id"], w["kind"], w["text"], w.get("to")) for w in got] == [("toolu_1", "message", "hello there", "agent-a")]


@pytest.mark.parametrize("status,mapped", [("completed", "done"), ("killed", "stopped"), ("failed", "failed"), ("stopped", "failed"), ("", "failed")])
def test_the_status_map(tmp_path, status, mapped):
    p = write(tmp_path / "t.jsonl", [user("n", 1, notice("toolu_1", status), origin="task-notification")])
    assert [e["status"] for e in read(p)["ends"]] == [mapped]


def test_a_notice_without_an_id_or_waiting_is_no_end(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("n1", 1, notice(None), origin="task-notification"),
        user("n2", 2, notice("toolu_1", summary='Agent "x" is waiting on its own background work'), origin="task-notification"),
        user("n3", 3, "<task-notification>\n<summary>CI result</summary>\n</task-notification>", origin="task-notification"),
    ])
    assert read(p)["ends"] == []


def test_a_notice_in_the_open_turn_shares_the_turn_and_one_after_a_reply_opens_its_own(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_1", "Bash", run_in_background=True), "tool_use"),
        user("n1", 2, notice("toolu_1"), origin="task-notification"),
        assistant("a2", 3, say("done")),
        user("n2", 4, notice("toolu_2"), origin="task-notification"),
        assistant("a3", 5, say("done too")),
    ])
    f = read(p)
    assert [(e["id"], e["turn"]) for e in f["ends"]] == [("toolu_1", "h"), ("toolu_2", "n2")]
    assert [(r["uuid"], r["turn"]) for r in f["replies"]] == [("a2", "h"), ("a3", "n2")]


def test_an_answer_in_place_and_the_notice_of_later_work_are_in_two_turns(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_1", "Bash", run_in_background=True), "tool_use"),
        assistant("a2", 2, say("on it")),
        user("n1", 10, notice("toolu_1"), origin="task-notification"),
        assistant("a3", 11, say("done")),
    ])
    f = read(p)
    assert [(r["uuid"], r["turn"]) for r in f["replies"]] == [("a2", "h"), ("a3", "n1")]
    rows = SP.project(f, T0 + 60)
    assert [(r.state, r.answer) for r in rows] == [("deliver-now", "a3")]


def test_no_peer_reply_ends_a_message_launch(tmp_path):
    # a reply that names no message (a transcript from before the ids) gives a message launch no end.
    code = "async () => codemode.stackshot_message({to: 'p', text: 'please look at the log'})"
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "ask the peer"),
        assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=code), "tool_use"),
        user("p", 5, "Another Claude session sent a message:\nfrom: p\nlooked", origin="peer", isMeta=True),
        assistant("a2", 6, say("they looked")),
    ])
    f = read(p)
    assert f["ends"] == []
    assert [(r.state, r.why) for r in SP.project(f, T0 + 3600)] == [("open", "")]


CODE = "async () => codemode.stackshot_message({to: 'p', text: 'please look at the log'})"


def sent(ident, sec, *mids, uuid="r"):
    """The sender's tool result of a stackshot message call: a `message id m-...` line for each message it sent."""
    body = "\n".join(f"delivered to p\nmessage id {m} (a reply to it passes reply_to={m!r})" for m in mids)
    return {"type": "user", "uuid": uuid, "timestamp": iso(sec), "isSidechain": False,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": ident, "content": [{"type": "text", "text": body}]}]}}


def peer(uuid, sec, header_tail, body="looked"):
    return user(uuid, sec, f"[stackshot message] from p · 2026-12-07 10:00 KST{header_tail}\n{body}", origin="peer", isMeta=True)


def id_transcript(tmp_path, *middle):
    return write(tmp_path / "t.jsonl", [
        user("h", 0, "ask the peer"),
        assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
        *middle,
    ])


def test_a_peer_reply_that_names_the_message_ends_the_launch(tmp_path):
    p = id_transcript(tmp_path, sent("toolu_M", 2, "m-0a1b2c3d"), assistant("a2", 3, say("asked")),
                      peer("p", 5, " · id m-99887766 · re m-0a1b2c3d"), assistant("a3", 6, say("they looked")))
    f = read(p)
    assert f["ends"] == [{"id": "toolu_M", "ts": T0 + 5, "turn": "p", "status": "done"}]
    assert [(r.state, r.answer) for r in SP.project(f, T0 + 3600)] == [("deliver-now", "a3")]


def test_no_end_without_the_ids_on_both_sides(tmp_path):
    # no id in the sender's result; a reply with no `re`; a reply naming another id; the id only in the body text; a header of a held line (no id at all)
    for middle in (
        [sent("toolu_M", 2), peer("p", 5, " · id m-99887766 · re m-0a1b2c3d")],
        [sent("toolu_M", 2, "m-0a1b2c3d"), peer("p", 5, " · id m-99887766")],
        [sent("toolu_M", 2, "m-0a1b2c3d"), peer("p", 5, " · id m-99887766 · re m-ffffffff")],
        [sent("toolu_M", 2, "m-0a1b2c3d"), peer("p", 5, " · id m-99887766", body="re: x · re m-0a1b2c3d")],
        [sent("toolu_M", 2, "m-0a1b2c3d"), peer("p", 5, "")],
    ):
        f = read(id_transcript(tmp_path, *middle))
        assert f["ends"] == [], middle


def test_a_launch_that_sent_two_messages_ends_when_both_are_answered(tmp_path):
    first = [sent("toolu_M", 2, "m-0a1b2c3d", "m-1a2b3c4d"), peer("p", 5, " · id m-99887766 · re m-0a1b2c3d")]
    assert read(id_transcript(tmp_path, *first))["ends"] == []
    both = id_transcript(tmp_path, *first, peer("q", 9, " · id m-99887755 · re m-1a2b3c4d"))
    f = read(both)
    assert [(e["id"], e["ts"]) for e in f["ends"]] == [("toolu_M", T0 + 9)]


def test_a_reply_is_the_replys_own_only_by_a_peer_never_by_the_owner_or_sala(tmp_path):
    p = id_transcript(tmp_path, sent("toolu_M", 2, "m-0a1b2c3d"), user("x", 5, "typed · re m-0a1b2c3d"))
    assert read(p)["ends"] == []


def test_the_drawn_lines_of_both_files_and_a_missing_one(tmp_path):
    new, old = tmp_path / "chat-rendered.log", tmp_path / "chat-rendered.log.1"
    old.write_text("2026-12-07T10:00:00+09:00\tchat\tA\tassistant\th\tx\n"
                   "2026-12-07T10:00:01+09:00\tchat\trow:5:ab\trow\th\tx\n"
                   "bad line\n"
                   "2026-12-07T10:00:02\tchat\tNOZONE\tassistant\th\tx\n", encoding="utf-8")
    new.write_text("2026-12-07T10:05:00+09:00\tchat\tB\tuser\th\ty\n", encoding="utf-8")
    p = write(tmp_path / "t.jsonl", [])
    f = read(p, logs=[old, new, tmp_path / "gone.log"])
    assert [(d["uuid"], d["ts"]) for d in f["drawn"]] == [("A", T0), ("B", T0 + 300)]      # 10:00 KST is 01:00 UTC
    assert read(p, logs=[tmp_path / "gone.log"])["drawn"] == []


def test_a_missing_transcript_gives_empty_facts(tmp_path):
    assert read(tmp_path / "none.jsonl") == {"messages": [], "launched": [], "ends": [], "replies": [], "created": [], "drawn": [], "window_capped": False, "oldest_covered": None}


def _long(tmp_path):
    lines = [user("h", 0, "go"), assistant("a1", 1, use("toolu_1", "Bash", run_in_background=True), "tool_use")]
    for i in range(300):
        lines.append(assistant(f"f{i}", 2 + i * 0.1, say("x" * 60)))
    lines.append(user("n1", 40, notice("toolu_1"), origin="task-notification"))
    lines.append(assistant("a2", 41, say("done")))
    return write(tmp_path / "t.jsonl", lines)


def test_the_window_grows_until_it_reaches_back_past_since(tmp_path, monkeypatch):
    p = _long(tmp_path)
    size = p.stat().st_size
    monkeypatch.setattr(CT, "WINDOW_FIRST", 4096)
    monkeypatch.setattr(CT, "WINDOW_CAP", 1 << 20)
    assert size > 4 * 4096
    near = read(p, since=T0 + 39)              # the notice is inside the first window and the launch is not
    assert ids(near["ends"]) == ["toolu_1"] and near["launched"] == []
    far = read(p, since=T0)                     # reaches back to the launch
    assert ids(far["launched"]) == ["toolu_1"] and ids(far["messages"]) == ["h"]
    assert [(r.state) for r in SP.project(far, T0 + 60)] == ["deliver-now"]


def test_the_cap_stops_the_growth(tmp_path, monkeypatch):
    p = _long(tmp_path)
    monkeypatch.setattr(CT, "WINDOW_FIRST", 4096)
    monkeypatch.setattr(CT, "WINDOW_CAP", 8192)
    assert read(p, since=T0)["launched"] == []


def test_the_cache(tmp_path, monkeypatch):
    p = _long(tmp_path)
    monkeypatch.setattr(CT, "WINDOW_FIRST", 4096)
    monkeypatch.setattr(CT, "WINDOW_CAP", 1 << 20)
    calls = []
    real = CT._read_window
    monkeypatch.setattr(CT, "_read_window", lambda *a: calls.append(a[2]) or real(*a))
    cache: dict = {}
    first = read(p, since=T0 + 39, cache=cache)
    n = len(calls)
    assert read(p, since=T0 + 39, cache=cache) == first and len(calls) == n          # unchanged: no read
    assert read(p, since=T0 + 45, cache=cache) == first and len(calls) == n          # a later `since` is covered by the read
    deeper = read(p, since=T0, cache=cache)                                          # an earlier one is not
    assert len(calls) > n and ids(deeper["launched"]) == ["toolu_1"]
    n = len(calls)
    first["ends"].clear()                                                            # a caller's edit does not reach the cache
    assert ids(read(p, since=T0, cache=cache)["ends"]) == ["toolu_1"] and len(calls) == n
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(assistant("a3", 42, say("more"))) + "\n")
    assert "a3" in ids(read(p, since=T0, cache=cache)["replies"], "uuid")      # a grown file is read again (what it grew by: the incremental tests)


# --- stage G4a-3b-i fixes ------------------------------------------------------------------------------------------------------------------------------------
def test_a_read_that_hit_the_cap_is_cached_like_a_whole_one(tmp_path, monkeypatch):
    p = _long(tmp_path)
    monkeypatch.setattr(CT, "WINDOW_FIRST", 4096)
    monkeypatch.setattr(CT, "WINDOW_CAP", 8192)
    calls = []
    real = CT._read_window
    monkeypatch.setattr(CT, "_read_window", lambda *a: calls.append(a[2]) or real(*a))
    cache: dict = {}
    first = read(p, since=T0, cache=cache)
    n = len(calls)
    assert n > 0 and first["launched"] == []
    assert read(p, since=T0, cache=cache) == first and len(calls) == n          # the cap was hit before `since`: still no second read
    assert read(p, since=T0 - 500, cache=cache) == first and len(calls) == n    # nor for an earlier `since`: the cap is the most it reads
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(assistant("a3", 42, say("more"))) + "\n")
    assert "a3" in ids(read(p, since=T0, cache=cache)["replies"], "uuid")      # a grown file is read again (what it grew by, see the incremental tests)
    n = len(calls)
    other = tmp_path / "other.jsonl"
    other.write_bytes(p.read_bytes())
    p.unlink()
    other.rename(p)                                                             # the same bytes in a new file (a new inode) at the path
    read(p, since=T0, cache=cache)
    assert len(calls) > n                                                       # a replaced file is read again


def test_a_launch_older_than_the_cap_is_flagged_not_dropped_silently(tmp_path, monkeypatch):
    p = _long(tmp_path)
    monkeypatch.setattr(CT, "WINDOW_FIRST", 4096)
    monkeypatch.setattr(CT, "WINDOW_CAP", 8192)
    capped = read(p, since=T0)
    assert capped["launched"] == [] and capped["window_capped"] is True
    assert T0 + 1 < capped["oldest_covered"] <= T0 + 40            # the window begins after the launch (at T0 + 1)
    monkeypatch.setattr(CT, "WINDOW_CAP", 1 << 20)
    full = read(p, since=T0)
    assert ids(full["launched"]) == ["toolu_1"] and full["window_capped"] is False
    assert full["oldest_covered"] is None                          # the whole file was read: nothing is older than the window
    near = read(p, since=T0 + 39)                                  # reached back past `since` inside a small window: not capped
    assert near["window_capped"] is False
    monkeypatch.setattr(CT, "WINDOW_CAP", 8192)
    cache: dict = {}
    read(p, since=T0, cache=cache)
    assert read(p, since=T0, cache=cache)["window_capped"] is True         # the flag survives the cache
    assert read(p, since=T0 + 39, cache=cache)["window_capped"] is False   # and follows the `since` asked


def test_an_end_notice_of_an_unlaunched_id_makes_no_row_from_the_files(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        user("n1", 2, notice("toolu_never"), origin="task-notification"),
        assistant("a1", 3, say("done")),
    ])
    f = read(p)
    assert ids(f["ends"]) == ["toolu_never"] and f["launched"] == []
    assert SP.project(f, T0 + 60) == []


# --- stage G4b-1b: a transcript that grew is fed on, not read again ----------------------------------------------------------------------------------------
def _rest():
    """The lines of a message turn, a notice and a peer's reply, one append each."""
    return [
        [user("h2", 10, "and the second ask"), assistant("a4", 11, use("toolu_B", "Bash", run_in_background=True), "tool_use")],
        [assistant("a5", 12, use("toolu_N", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use")],
        [sent("toolu_N", 13, "m-0a1b2c3d"), assistant("a6", 14, say("asked"))],
        [user("n2", 15, notice("toolu_B"), origin="task-notification")],
        [peer("p", 16, " · id m-99887766 · re m-0a1b2c3d"), assistant("a7", 17, say("they looked"))],
    ]


def _append(p, lines):
    with p.open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(d) + "\n" for d in lines))


def _count_window_reads(monkeypatch):
    calls = []
    real = CT._read_window
    monkeypatch.setattr(CT, "_read_window", lambda *a: calls.append(a[2]) or real(*a))
    return calls


def test_appended_lines_give_the_facts_of_a_whole_read_without_a_window_read(tmp_path, monkeypatch):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), assistant("a1", 1, use("toolu_A", "Bash", run_in_background=True), "tool_use")])
    cache: dict = {}
    read(p, cache=cache)
    calls = _count_window_reads(monkeypatch)
    for chunk in _rest():
        _append(p, chunk)
        got = read(p, cache=cache)
        assert len(calls) == 0                                   # fed on from where the last read stopped
        monkeypatch.undo()
        assert got == read(p, cache={}), chunk                    # and the same facts as a whole read of the file now
        calls = _count_window_reads(monkeypatch)
    assert [e["id"] for e in got["ends"]] == ["toolu_B", "toolu_N"] and [w.get("ids") for w in got["launched"] if w["kind"] == "message"] == [["m-0a1b2c3d"]]


def test_an_unchanged_or_touched_file_costs_no_walk_and_a_partial_last_line_is_read_whole_again(tmp_path, monkeypatch):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), assistant("a1", 1, use("toolu_A", "Bash", run_in_background=True), "tool_use")])
    cache: dict = {}
    first = read(p, cache=cache)
    calls = _count_window_reads(monkeypatch)
    with p.open("a", encoding="utf-8") as f:
        f.write('{"type": "assistant", "uuid": "half"')           # a line still being written
    assert read(p, cache=cache) == first and len(calls) == 1      # not a plain append of whole lines: the window is read again, and the half line is not a fact
    n = len(calls)
    with p.open("a", encoding="utf-8") as f:
        f.write(', "timestamp": "%s", "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": []}}\n' % iso(5))
    got = read(p, cache=cache)
    assert len(calls) == n + 1                                    # the earlier read ended mid-line: no incremental state, so the window again
    monkeypatch.undo()
    assert got == read(p, cache={})


def test_a_file_written_over_in_place_is_read_again(tmp_path, monkeypatch):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), assistant("a1", 1, use("toolu_A", "Bash", run_in_background=True), "tool_use"), assistant("a2", 2, say("tail"))])
    cache: dict = {}
    read(p, cache=cache)
    calls = _count_window_reads(monkeypatch)
    inode = p.stat().st_ino
    at = p.read_bytes().rfind(b"tail")
    with p.open("r+b") as f:                                      # the same file and size, other bytes in the last line read, then a longer file
        f.seek(at)
        f.write(b"TAIL")
    _append(p, [assistant("a3", 3, say("more"))])
    assert p.stat().st_ino == inode
    got = read(p, cache=cache)
    assert len(calls) == 1                                        # the bytes before the old end differ from the last ones read: the window again
    monkeypatch.undo()
    assert got == read(p, cache={})


def test_a_transcript_that_grew_a_lot_is_read_again_from_its_window(tmp_path, monkeypatch):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go")])
    cache: dict = {}
    read(p, cache=cache)
    monkeypatch.setattr(SF, "INC_MAX", 600)
    calls = _count_window_reads(monkeypatch)
    for i in range(6):
        _append(p, [assistant(f"a{i}", 1 + i, say("x" * 100))])
        read(p, cache=cache)
    assert 1 <= len(calls) < 6                                    # some reads were incremental, and a read of the window came after the bound
    monkeypatch.undo()
    assert read(p, cache=cache) == read(p, cache={})


def test_a_reply_with_no_words_is_marked_void_and_makes_no_arrived_row(tmp_path):
    from sala_web import chatkeep as CK
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_1", "Bash", run_in_background=True), "tool_use"),
        user("n1", 2, notice("toolu_1"), origin="task-notification"),
        assistant("a2", 3, say(CK.STUB)),
        assistant("a3", 4, say(CK.STUB + "\nWrite-up: none")),
        user("h2", 5, "again"),
        assistant("a4", 6, say("a real answer")),
    ])
    f = read(p)
    assert [(r["uuid"], bool(r.get("void"))) for r in f["replies"]] == [("a2", True), ("a3", True), ("a4", False)]
    assert SP.project(f, T0 + 60) == []        # the digesting turn said nothing: no row, not arrived


FEEDBACK = "Stop hook feedback:\n[hook]: not yet"


def feedback(uuid, sec):
    return user(uuid, sec, FEEDBACK, origin=None, isMeta=True)


def summary(uuid, sec, errors):
    return {"type": "system", "subtype": "stop_hook_summary", "uuid": uuid, "timestamp": iso(sec), "isSidechain": False, "hookErrors": errors}


def voids(f):
    return [(r["uuid"], bool(r.get("void"))) for r in f["replies"]]


def test_a_reply_a_stop_hook_refused_is_void(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, say("a long answer")),
        feedback("f1", 4),
        feedback("f2", 4.1),
        summary("s1", 4.2, ["not yet"]),
        assistant("a2", 5, say("a second answer")),
    ])
    assert voids(read(p)) == [("a1", True), ("a2", False)]


def test_the_walk_takes_a_summary_line_with_errors_as_a_refusal():
    w = SF._Walk()
    w.feed([user("h", 0, "go"), assistant("a1", 1, say("answer")), summary("s1", 2, ["not yet"])])     # the file reader drops system lines; a walk fed them directly keeps the rule
    assert voids(w.facts()) == [("a1", True)]


def test_an_unrefused_reply_is_not_void(tmp_path):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), assistant("a1", 1, say("answer")), user("h2", 2, "next"), assistant("a2", 3, say("more"))])
    assert voids(read(p)) == [("a1", False), ("a2", False)]


def test_a_passed_hook_does_not_void_the_reply():
    w = SF._Walk()
    w.feed([user("h", 0, "go"), assistant("a1", 1, say("answer")), summary("s1", 2, []), summary("s2", 2.1, None)])
    assert voids(w.facts()) == [("a1", False)]


def test_only_the_reply_before_the_refusal_is_void(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, say("first")),
        assistant("a2", 2, use("toolu_1", "Bash", command="ls"), "tool_use"),
        assistant("a3", 3, say("second")),
        feedback("f1", 4),
    ])
    assert voids(read(p)) == [("a1", False), ("a3", True)]


def test_a_refusal_after_other_lines_voids_nothing(tmp_path):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), assistant("a1", 1, say("answer")), user("h2", 2, "next"), feedback("f1", 3)])
    assert voids(read(p)) == [("a1", False)]


def test_a_refusal_in_a_later_feed_voids_the_earlier_reply(tmp_path):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), assistant("a1", 1, say("answer"))])
    cache: dict = {}
    first = read(p, cache=cache)
    assert voids(first) == [("a1", False)]
    _append(p, [feedback("f1", 4)])
    assert voids(read(p, cache=cache)) == [("a1", True)]
    assert voids(first) == [("a1", False)]            # the snapshot read before is not changed
    assert read(p, cache=cache) == read(p, cache={})


def test_the_walk_marks_a_refusal_fed_apart_from_its_reply():
    w = SF._Walk()
    w.feed([user("h", 0, "go"), assistant("a1", 1, say("answer"))])
    w.feed([summary("s1", 2, ["not yet"])])
    assert voids(w.facts()) == [("a1", True)]


def test_a_row_whose_first_reply_was_refused_pairs_to_the_next_real_reply(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_1", "Bash", run_in_background=True), "tool_use"),
        user("n1", 2, notice("toolu_1"), origin="task-notification"),
        assistant("a2", 3, say("a long digest")),
        feedback("f1", 3.5),
    ])
    now = T0 + 60
    rows = SP.project(read(p, now=now), now)
    assert rows == []                      # its only reply was refused: no answer, so no row, as for a stub
    _append(p, [assistant("a3", 4, say("the digest again"))])
    rows = SP.project(read(p, now=now), now)
    assert [(r.message, r.state, r.answer) for r in rows] == [("h", "deliver-now", "a3")]


def made(ident, sec, text, as_list=True):
    """The tool result of a call: a list of text blocks (as the Portal gives it) or a plain string."""
    c = [{"type": "text", "text": text}] if as_list else text
    return {"type": "user", "uuid": f"r-{ident}", "timestamp": iso(sec), "isSidechain": False,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": ident, "content": c}]}}


def create_call(uuid, sec, ident, board="demo-dev"):
    code = "async () => codemode.stackshot_create({subject: 'demo', board: '%s'})" % board
    return assistant(uuid, sec, use(ident, "mcp__portal__portal_codemode_execute", code=code), "tool_use")


def test_a_create_result_is_a_created_fact(tmp_path):
    plain = "created [demo-dev#970](x) - it is being published now.\n[demo-dev#970](x) [open] demo"
    wrapped = '{\n  "result": "created [demo#325](x) - published.\\n..."\n}'
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "make two items"),
        create_call("a1", 1, "toolu_C1"), made("toolu_C1", 2, plain),
        create_call("a2", 3, "toolu_C2", "demo"), made("toolu_C2", 4, wrapped),
        assistant("a3", 5, say("done")),
    ])
    f = read(p)
    assert [(c["id"], c["turn"], c["ts"], c["board"], c["item"]) for c in f["created"]] == [
        ("toolu_C1", "h", T0 + 1, "demo-dev", 970), ("toolu_C2", "h", T0 + 3, "demo", 325)]
    assert f["launched"] == []                  # a create is no launch: no row


def test_a_create_by_a_tool_name_and_a_plain_string_result(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_C", "mcp__stackshot__create", board="demo"), "tool_use"),
        assistant("a2", 2, use("toolu_D", "mcp__x__Stackshot__create", board="demo"), "tool_use"),
        made("toolu_C", 3, "created [demo#7](x)", as_list=False),
        made("toolu_D", 4, "created [demo#8](x)", as_list=False),
    ])
    assert [(c["id"], c["board"], c["item"]) for c in read(p)["created"]] == [("toolu_C", "demo", 7), ("toolu_D", "demo", 8)]


@pytest.mark.parametrize("text", ["Error: Refused: the description is too long", "Refused: no", '{"result": "Refused: created [demo#5](x)"}',
                                  "Error: created [demo#5](x)", "nothing was made", ""])
def test_a_refused_or_failed_create_records_nothing(tmp_path, text):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), create_call("a1", 1, "toolu_C"), made("toolu_C", 2, text)])
    assert read(p)["created"] == []


def test_a_create_with_no_result_records_nothing_until_it_comes(tmp_path):
    p = write(tmp_path / "t.jsonl", [user("h", 0, "go"), create_call("a1", 1, "toolu_C", "demo")])
    cache: dict = {}
    assert read(p, cache=cache)["created"] == []
    _append(p, [made("toolu_C", 2, "created [demo#9](x)")])
    assert [(c["board"], c["item"]) for c in read(p, cache=cache)["created"]] == [("demo", 9)]
    assert read(p, cache=cache) == read(p, cache={})


def test_a_result_of_another_call_is_no_create(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        user("h", 0, "go"),
        assistant("a1", 1, use("toolu_B", "Bash", command="echo"), "tool_use"),
        made("toolu_B", 2, "created [demo#9](x)"),
    ])
    assert read(p)["created"] == []


def test_a_reply_fact_carries_its_first_words_label_off_and_folded(tmp_path):
    from sala_web import chatkeep as CK
    p = write(tmp_path / "t.jsonl", [
        user("h1", 0, "ask"),
        assistant("a1", 1, say("[answer]\nFound   it\n\nthe slow test " + "x" * 400)),
        assistant("a2", 2, say(CK.STUB)),
    ])
    r = {x["uuid"]: x for x in read(p)["replies"]}
    assert r["a1"]["text"].startswith("Found it the slow test x") and len(r["a1"]["text"]) == SF.TEXT_KEPT and "answer" not in r["a1"]["text"][:8]
    assert r["a2"].get("void") is True and "text" not in r["a2"]


# ---------- a notice with no tool-use-id: the task id names the launch ----------

WAITS = 'Agent "x" is waiting on its own background work'


def task_notice(task, ident=None, summary='Agent "x" finished', status="completed"):
    tag = f"<tool-use-id>{ident}</tool-use-id>\n" if ident else ""
    return f"<task-notification>\n<task-id>{task}</task-id>\n<output-file>/o/{task}.output</output-file>\n{tag}<status>{status}</status>\n<summary>{summary}</summary>\n</task-notification>"


def launch_result(ident, sec, agent, uuid="lr"):
    body = f"Async agent launched successfully.\nagentId: {agent} (internal ID)\nThe agent is working in the background."
    return {"type": "user", "uuid": uuid, "timestamp": iso(sec), "isSidechain": False,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": ident, "content": [{"type": "text", "text": body}]}]}}


def agent_turn(*agents):
    """His message M, one background Agent per (launch id, task id) with its result, and the reply R1 ending the turn."""
    out = [user("M", 0, "look into it")]
    for n, (ident, agent) in enumerate(agents):
        out += [assistant(f"u{n}", 1 + n, use(ident, "Agent", run_in_background=True), "tool_use"), launch_result(ident, 1.5 + n, agent, uuid=f"lr{n}")]
    return out + [assistant("R1", 10, say("handed off"))]


def rows_of(p):
    return [(r.state, r.why) for r in SP.project(read(p), T0 + 600)]


def test_the_real_end_without_a_tool_use_id_ends_the_launch_after_a_waiting_notice(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        *agent_turn(("toolu_A", "aaa")),
        user("n1", 20, task_notice("aaa", "toolu_A", WAITS), origin="task-notification"),
        user("n2", 30, task_notice("aaa"), origin="task-notification"),
        assistant("R2", 31, say("the agent is done")),
    ])
    f = read(p)
    assert [(e["id"], e["ts"], e["status"]) for e in f["ends"]] == [("toolu_A", T0 + 30, "done")]
    assert rows_of(p) == [("deliver-now", "")]


def test_the_launch_result_alone_pairs_the_task_id_with_the_launch(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        *agent_turn(("toolu_A", "aaa")),
        user("n2", 30, task_notice("aaa"), origin="task-notification"),
        assistant("R2", 31, say("the agent is done")),
    ])
    assert [(e["id"], e["ts"], e["status"]) for e in read(p)["ends"]] == [("toolu_A", T0 + 30, "done")]
    assert rows_of(p) == [("deliver-now", "")]


def test_a_notice_of_an_unknown_task_with_no_tool_use_id_is_still_dropped(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        *agent_turn(("toolu_A", "aaa")),
        user("n2", 30, task_notice("zzz"), origin="task-notification"),
    ])
    assert read(p)["ends"] == []
    assert rows_of(p) == [("open", "")]


def test_only_the_agent_whose_notice_has_no_id_ends_and_the_other_keeps_the_row_unfinished(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        *agent_turn(("toolu_A", "aaa"), ("toolu_B", "bbb")),
        user("n2", 30, task_notice("aaa"), origin="task-notification"),
        assistant("R2", 31, say("one is done")),
    ])
    assert [e["id"] for e in read(p)["ends"]] == ["toolu_A"]
    assert rows_of(p) == [("working", "")]          # not deliver-now: agent B has not ended


def test_a_waiting_notice_alone_never_ends_the_work(tmp_path):
    p = write(tmp_path / "t.jsonl", [
        *agent_turn(("toolu_A", "aaa")),
        user("n1", 20, task_notice("aaa", "toolu_A", WAITS), origin="task-notification"),
        user("n2", 25, task_notice("aaa", None, WAITS), origin="task-notification"),
    ])
    assert read(p)["ends"] == []
    assert rows_of(p) == [("open", "")]


def test_the_task_map_survives_a_feed_in_parts_and_is_bounded():
    lines = [*agent_turn(("toolu_A", "aaa")), user("n2", 30, task_notice("aaa"), origin="task-notification")]
    w = SF._Walk()
    w.feed(lines[:-1])
    w.feed(lines[-1:])
    assert [e["id"] for e in w.facts()["ends"]] == ["toolu_A"]
    big = SF._Walk()
    big.feed([launch_result(f"toolu_{n}", 1 + n * 0.001, f"agent{n}", uuid=f"x{n}") for n in range(SF.TASKS_KEPT + 50)])
    assert len(big.tasks) == SF.TASKS_KEPT and "agent0" not in big.tasks and f"agent{SF.TASKS_KEPT + 49}" in big.tasks


# ---------- a relayed result ends a message launch ----------

PORTAL = "mcp__portal__portal_codemode_execute"


def relay_code(to, text):
    return "async () => codemode.stackshot_message({to: %r, text: %r})" % (to, text)


def native_from(uuid, sec, who, body):
    return user(uuid, sec, f'<cross-session-message from-name="{who}">\n{body}\n</cross-session-message>', origin="peer", isMeta=True)


def handoff_to(to, text):
    return [user("h", 0, "do the demo work"), assistant("a1", 1, use("toolu_M", PORTAL, code=relay_code(to, text)), "tool_use"),
            sent("toolu_M", 2, "m-0a1b2c3d", uuid="res"), assistant("a2", 3, say("[pre-answer] I asked beta-worker."))]


TWO_ITEMS = "take demo#1 and demo#2 on, then send your result as an [answer] to gamma-relay"


def ended(tmp_path, lines):
    return [e["id"] for e in read(write(tmp_path / "t.jsonl", lines))["ends"]]


def test_a_third_peers_relay_of_every_named_item_ends_the_launch(tmp_path):
    lines = [*handoff_to("beta-worker", TWO_ITEMS), native_from("c", 540, "gamma-relay", "[answer] beta-worker is done: demo#1 is fixed and demo#2 is merged.")]
    f = read(write(tmp_path / "t.jsonl", lines))
    assert f["ends"] == [{"id": "toolu_M", "ts": T0 + 540, "turn": "c", "status": "done"}]


def test_a_relay_that_names_only_one_of_two_items_ends_nothing(tmp_path):
    assert ended(tmp_path, [*handoff_to("beta-worker", TWO_ITEMS), native_from("c", 540, "gamma-relay", "[answer] demo#1 is fixed.")]) == []


def test_a_peer_that_names_none_of_the_items_ends_nothing(tmp_path):
    assert ended(tmp_path, [*handoff_to("beta-worker", TWO_ITEMS), native_from("c", 540, "delta-other", "[answer] lunch is at noon, see demo#9 and beta-worker.")]) == []


def test_a_relay_from_before_the_launch_or_from_the_system_ends_nothing(tmp_path):
    early = native_from("e", 0.5, "gamma-relay", "demo#1 demo#2")
    sys_ = native_from("s", 9, "stackshot", "demo#1 demo#2")
    assert ended(tmp_path, [early, *handoff_to("beta-worker", TWO_ITEMS), sys_]) == []


def test_with_no_item_named_the_addressee_name_ends_it_and_only_as_a_whole_name(tmp_path):
    ask = "please look at the log and tell gamma-relay"
    base = handoff_to("beta-infra", ask)
    assert ended(tmp_path, [*base, native_from("c", 9, "gamma-relay", "Beta-Infra says the log is clean.")]) == ["toolu_M"]
    assert ended(tmp_path, [*base, native_from("c", 9, "gamma-relay", "beta-infra-2 says the log is clean, as does beta-infra_x and xbeta-infra.")]) == []
    assert ended(tmp_path, [*base, native_from("c", 9, "gamma-relay", "an unrelated note")]) == []


def test_items_named_by_the_launch_win_over_the_addressee_name(tmp_path):
    # the launch names items, so a relay that only names the addressee is not enough
    assert ended(tmp_path, [*handoff_to("beta-worker", TWO_ITEMS), native_from("c", 9, "gamma-relay", "beta-worker is busy")]) == []


def test_the_relay_text_kept_is_bounded():
    w = SF._Walk()
    w.feed([native_from(f"c{n}", 1 + n * 0.001, "gamma-relay", "x" * 5000) for n in range(SF.RELAYS_KEPT + 20)])
    assert len(w.relays) == SF.RELAYS_KEPT and all(len(r[3]) <= SF.RELAY_TEXT for r in w.relays)
