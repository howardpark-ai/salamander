"""The permanent agent id the sidebar keys the owner's saved order on (sala's registry, sessions.json; docs/session-registry.md).

A session's name changes (`sala rename`, a title the conversation carries) and so do its pid, pane and conversation id (a recycle
resumes, a /clear starts a new one). The registry row's id is minted once and outlives all of them. What a wrong answer costs: the
order the owner dragged is lost with the name, or two sessions share one place.

Which processes are the row's own claude is asked of a stand-in here (`own`); test_registered_only.py asks real panes."""

from __future__ import annotations

import json

from sala_web import sessions as S


def sess(name, sid=None, tmux=""):
    return S.Session(pid=1, session_id=sid or name, name=name, cwd="/tmp", status="idle", tmux=tmux)


def row(rid, name, transcripts=(), aliases=(), pane=None, state="live"):
    return {"id": rid, "name": name, "pane": pane or name, "state": state, "aliases": list(aliases),
            "transcripts": [{"id": t, "why": "add"} for t in transcripts]}


def in_pane(*own):
    """The identity check's pane question: the sessions in `own` run in the pane of the row they are asked about."""
    return lambda s, row: any(s is x for x in own)


def test_the_id_and_the_name_follow_the_agent_through_a_rename_and_a_new_conversation():
    rows = [row("id-a", "demo-b", ["conv-1", "conv-2"], aliases=["demo-a"]), row("id-c", "demo-c", ["conv-3"])]
    renamed = sess("demo-a", "conv-1")          # the old name still on the process, the conversation finds the row
    cleared = sess("demo-c", "conv-new")        # not recorded yet: the name finds the row, its pane proves it
    S.attach_agent_ids([renamed, cleared], rows, in_pane(cleared))
    assert (renamed.agent_id, cleared.agent_id) == ("id-a", "id-c")
    assert (renamed.name, cleared.name) == ("demo-b", "demo-c")
    assert renamed.to_json()["agentId"] == "id-a" and renamed.to_json()["aliases"] == ["demo-a"]
    assert "aliases" not in cleared.to_json()


def test_the_tmux_session_finds_the_row_when_name_and_conversation_do_not():
    rows = [row("id-a", "demo-a", ["conv-1"], pane="demo-pane")]
    s = sess("title-the-conversation-carries", "conv-x", tmux="demo-pane:@1.%1")
    S.attach_agent_ids([s], rows, in_pane(s))
    assert (s.agent_id, s.name) == ("id-a", "demo-a")


def test_a_row_belongs_to_one_session_and_a_session_with_no_row_has_no_id():
    rows = [row("id-a", "demo-a", ["conv-1"])]
    owner, twin, nobody = sess("demo-a", "conv-1"), sess("demo-a", "conv-y"), sess("demo-none")
    S.attach_agent_ids([twin, owner, nobody], rows, in_pane(owner))
    assert (owner.agent_id, twin.agent_id, nobody.agent_id) == ("id-a", None, None)
    assert (owner.name, twin.name, nobody.name) == ("demo-a", "pid-1", "demo-none")
    assert "agentId" not in nobody.to_json() and "aliases" not in nobody.to_json()   # the page keys it on its name


def test_the_conversation_beats_the_name_whatever_the_order():
    rows = [row("id-a", "demo-a", ["conv-a"]), row("id-b", "demo-b", ["conv-b"])]
    first, second = sess("demo-a", "conv-b"), sess("demo-b", "conv-a")      # a rename half done: names crossed
    S.attach_agent_ids([first, second], rows, in_pane())
    assert (first.agent_id, second.agent_id) == ("id-b", "id-a")
    assert (first.name, second.name) == ("demo-b", "demo-a")


def test_a_name_or_a_tmux_session_alone_is_no_identity():
    rows = [row("id-a", "demo-a", ["conv-1"], aliases=["demo-old"], pane="demo-pane"),
            row("id-b", "demo-b", ["conv-b"], state="retired")]
    names = ("demo-a", "demo-old", "id-a", "conv-1", "demo-b", "demo-other")
    runs = [sess(n, "conv-x", tmux="demo-pane:@1.%1") for n in names]
    S.attach_agent_ids(runs, rows, in_pane())
    assert [s.agent_id for s in runs] == [None] * 6
    assert [s.name for s in runs] == ["pid-1"] * 5 + ["demo-other"]      # only a name no session has or had is kept


def test_of_two_processes_with_a_rows_conversations_the_one_in_its_pane_is_it_else_the_latest():
    rows = [row("id-a", "demo-a", ["conv-1", "conv-2"])]
    for own, want in ((0, ["id-a", None]), (1, [None, "id-a"]), (None, [None, "id-a"])):
        pair = [sess("demo-a", "conv-1"), sess("demo-a", "conv-2")]
        S.attach_agent_ids(pair, rows, in_pane(*([] if own is None else [pair[own]])))
        assert [s.agent_id for s in pair] == want


def test_a_retired_row_is_no_ones_and_a_bad_registry_registers_nobody(tmp_path):
    f = tmp_path / "sessions.json"
    assert S.load_registry_rows(f) == []                                    # missing
    f.write_text("{not json")
    assert S.load_registry_rows(f) == []                                    # unreadable
    f.write_text(json.dumps({"sessions": {"x": row("id-x", "demo-x"), "y": row("id-y", "demo-y", state="retired"), "z": "junk"}}))
    both = [sess("demo-x"), sess("demo-y")]
    assert [r and r["id"] for r in S.registered_rows(both, S.load_registry_rows(f), in_pane(*both))] == ["id-x", None]
    f.write_text(json.dumps({"sessions": ["not", "a", "dict"]}))
    assert S.load_registry_rows(f) == []
