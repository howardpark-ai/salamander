"""`sala chat send` (lib/chatsend.py, chatstore.write_send): the chat session stores a message for the owner's chat on purpose.

Held here: each kind and the line it stores; the help and a wrong call; a caller that is not the chat session, a refused check and a failed write store nothing; the
same words twice in one turn are one line; `--to` and `--interim` open and close a promise record; the final reply of a turn that sent stays off the chat; a void
never names a sent line. The command runs as a child process on a temporary state folder and registry, never the live record; names and words are invented and
every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sala_web import chatrendered as RN
from sala_web import chatstore as CS
from sala_web import promises as PM
from sala_web import promisewatch as PW
from sala_web import readyauto as RA

ROOT = Path(__file__).resolve().parents[2]
NAME, OTHER = "demo-chat", "demo-back"
SID, OTHER_SID = "11111111-2222-3333-4444-555555555555", "99999999-2222-3333-4444-555555555555"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def box(tmp_path, monkeypatch):
    home = tmp_path / "home"
    reg = home / ".claude" / "sessions"
    reg.mkdir(parents=True)
    for i, (name, sid) in enumerate(((NAME, SID), (OTHER, OTHER_SID))):
        (reg / f"{i}.json").write_text(json.dumps({"name": name, "sessionId": sid}))
    state = tmp_path / "xdg" / "salamander"
    state.mkdir(parents=True)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", "Rowan")
    monkeypatch.delenv("SALA_CHAT_SEND_CHECK", raising=False)
    monkeypatch.delenv("SALA_CHAT_STORE", raising=False)
    env = {"HOME": str(home), "XDG_STATE_HOME": str(tmp_path / "xdg"), "SALA_STATE_DIR": str(state), "SALA_REG_DIR": str(reg), "SALA_CONFIG": "/nonexistent",
           "CLAUDE_CODE_SESSION_ID": SID}
    return state, env


def send(box, body, *args, via_sala=False, **env):
    cmd = ["bash", str(ROOT / "bin" / "salamander"), "chat", "send"] if via_sala else [sys.executable, "-I", "-S", str(ROOT / "lib" / "chatsend.py")]
    merged = {**os.environ, **box[1], **env}
    return subprocess.run([*cmd, *args], input=body, capture_output=True, text=True, env={k: v for k, v in merged.items() if v is not None}, timeout=60)


def hook(box, verb, **payload):
    r = subprocess.run([sys.executable, "-I", "-S", str(ROOT / "lib" / "chatstore.py"), verb], input=json.dumps({"session_id": SID, **payload}),
                       capture_output=True, text=True, env={**os.environ, **box[1]}, timeout=60)
    assert r.returncode == 0 and not r.stderr, r.stderr


def lines(box):
    return [r for r in CS.lines(box[0], NAME) if r["kind"] == "text"]


def sent(box):
    return [r for r in lines(box) if r["src"] == "send"]


def ok(r):
    assert r.returncode == 0, r.stderr
    return r


def final_to(box, text, **payload):
    """Stop with `text` as the final reply; where it went."""
    hook(box, "stop", last_assistant_message=text, **payload)
    return [r for r in lines(box) if r["src"] == "hook-stop"][-1]["to"]


def test_each_kind_is_stored_with_src_send_through_sala(box):
    ok(send(box, "The answer.", "--kind", "answer", "--soon", via_sala=True))
    ok(send(box, "The disk is full.", "--kind", "urgent", "--reason", "writes fail now", via_sala=True))
    ok(send(box, "[answer] A release went out.", "--kind=news", via_sala=True))
    a, u, n = sent(box)
    assert [(r["send"], r["label"], r["to"], r["from"]) for r in (a, u, n)] == [("answer", "answer", "user", NAME), ("urgent", None, "user", NAME), ("news", None, "user", NAME)]
    assert a["body"] == "The answer." and a["soon"] is True and n["body"] == "A release went out."
    assert u["body"] == "[for Rowan] urgent: writes fail now\nThe disk is full." and RA.urgent_mark(u["body"], "Rowan")
    assert PM.all_records(box[0]) == []


def test_help_and_a_wrong_call_teach_the_command(box):
    for args in (["--help"], ["-h"]):
        r = ok(send(box, "", *args, via_sala=True))
        assert "usage: sala chat send --kind answer|urgent|news" in r.stdout and "--interim" in r.stdout
    r = subprocess.run(["bash", str(ROOT / "bin" / "salamander"), "chat", "--help"], capture_output=True, text=True, env={**os.environ, **box[1]}, timeout=60)
    assert r.returncode == 0 and "sala chat send --kind" in r.stdout
    for args in ([], ["--kind", "gossip"], ["--kind"], ["--kind", "urgent"], ["--kind", "news", "--interim"], ["--kind", "answer", "--to", "r:x:1"], ["--kind", "answer", "words"]):
        r = send(box, "Words.", *args)
        assert r.returncode == 2 and "usage: sala chat send" in r.stderr, args
    assert lines(box) == []


@pytest.mark.parametrize("env", [{"CLAUDE_CODE_SESSION_ID": OTHER_SID}, {"CLAUDE_CODE_SESSION_ID": "00000000-0000-0000-0000-000000000000"},
                                 {"CLAUDE_CODE_SESSION_ID": None}, {"SALA_CHAT_SESSION": ""}])
def test_only_the_chat_session_sends(box, env):
    r = send(box, "Words.", "--kind", "answer", **env)
    assert r.returncode == 1 and "nothing stored" in r.stderr
    assert not (box[0] / "chat-record").exists()


def test_a_refused_check_stores_nothing_and_a_passing_one_sees_the_message(box, tmp_path):
    seen = tmp_path / "seen.json"
    check = tmp_path / "check.sh"
    check.write_text(f'cat > "{seen}"\ngrep -q forbidden "{seen}" && {{ echo "say it another way" >&2; exit 3; }}\nexit 0\n')
    env = {"SALA_CHAT_SEND_CHECK": f"sh {check}"}
    r = send(box, "A forbidden word.", "--kind", "answer", "--interim", **env)
    assert r.returncode == 1 and "say it another way" in r.stderr and not (box[0] / "chat-record").exists()
    r = send(box, "Words.", "--kind", "answer", SALA_CHAT_SEND_CHECK="/nonexistent/check")
    assert r.returncode == 1 and not (box[0] / "chat-record").exists()
    ok(send(box, "Fine words.", "--kind", "news", **env))
    assert json.loads(seen.read_text()) == {"session": NAME, "body": "Fine words.", "kind": "news", "to": "", "interim": False, "soon": False, "reason": ""}
    assert [r["body"] for r in sent(box)] == ["Fine words."]


@pytest.mark.parametrize("args,body", [(["--kind", "answer"], "   "), (["--kind", "answer"], "Done. <!-- kept: q:r:demo-chat:9 -->"),
                                       (["--kind", "news"], "[for Rowan] urgent: look now\nWords."), (["--kind", "urgent", "--reason", "x y"], "Words."),
                                       (["--kind", "answer"], "x" * 200_000)], ids=["empty", "kept-marker", "urgent-line", "short-reason", "too-long"])
def test_a_refused_message_stores_nothing(box, args, body):
    r = send(box, body, *args)
    assert r.returncode in (1, 2) and not (box[0] / "chat-record").exists()


def test_a_failed_write_exits_non_zero_and_stores_nothing(box):
    (box[0] / "chat-record").write_text("in the way")
    r = send(box, "Words.", "--kind", "answer")
    assert r.returncode == 1 and "nothing stored" in r.stderr
    assert (box[0] / "chat-record").read_text() == "in the way"


@pytest.mark.parametrize("broken", ["short line write", "promise record write"])
def test_a_write_that_fails_part_way_leaves_nothing(box, monkeypatch, broken):
    root = box[0]
    CS.write_send(root, NAME, "Before.", send="news", owner="Rowan")
    real = os.write
    if broken == "short line write":
        monkeypatch.setattr(CS.os, "write", lambda fd, data: real(fd, data[:10] if b'"kind":"text"' in data else data))
    else:
        def fail(*a, **k):
            raise OSError("no room")
        monkeypatch.setattr(PM, "_write", fail)
    with pytest.raises(OSError):
        CS.write_send(root, NAME, "Looking.", send="answer", interim=True, owner="Rowan")
    monkeypatch.undo()
    assert [r["body"] for r in CS.lines(root, NAME)] == ["Before."] and PM.all_records(root) == []


def test_the_same_words_twice_in_one_turn_are_stored_once(box):
    hook(box, "prompt", prompt="What happened?")
    first = ok(send(box, "The cable.", "--kind", "answer")).stdout.split()[1]
    hook(box, "stop", last_assistant_message="")      # a blocked Stop writes a turn_end inside the turn
    again = ok(send(box, "The  cable.\n", "--kind", "answer"))
    assert first in again.stdout and "stored once" in again.stdout and len(sent(box)) == 1
    hook(box, "prompt", prompt="Say it again?")
    ok(send(box, "The cable.", "--kind", "answer"))
    assert len(sent(box)) == 2


def draw(box, *ids):
    RN.record(box[0], NAME, [{"id": i, "kind": "assistant", "text": "shown"} for i in ids])
    PW.reconcile(box[0], NAME, None, box[0] / "no-projects", "Rowan", {}, 1000)


def test_interim_then_final_opens_a_row_and_closes_it_when_the_answer_is_shown(box):
    hook(box, "prompt", prompt="Why did the sync stop?")
    r = ok(send(box, "Looking at the sync.", "--kind", "answer", "--interim"))
    (rec,) = PM.all_records(box[0])
    assert rec["state"] == "open" and rec["asked"]["title"] == "Why did the sync stop?" and f"--to q:{rec['id']}" in r.stdout
    assert sent(box)[0]["label"] == "pre-answer"
    assert final_to(box, "Still looking, more soon.") == "user"      # an interim alone does not keep the final reply off
    hook(box, "prompt", prompt="<task-notification>done</task-notification>")
    ok(send(box, "The token had expired.", "--kind", "answer", "--to", f"q:{rec['id']}"))
    answer = sent(box)[-1]
    assert answer["kept"] == [rec["id"]] and "reply_to" not in answer
    assert PM.all_records(box[0])[0]["state"] == "open"      # stored is not shown
    assert final_to(box, "I sent the answer.") == "sessions"
    draw(box, answer["id"])
    closed = PM.all_records(box[0])[0]
    assert (closed["state"], closed["why"], closed["closed_by"]) == ("closed", "shown", answer["id"])
    ok(send(box, "One more thing.", "--kind", "answer", "--to", f"q:{rec['id']}"))
    late = sent(box)[-1]
    assert late["reply_to"] == rec["id"] and "kept" not in late      # no open promise: reply_to


def test_the_promise_of_a_send_reads_the_input_line_not_the_turns_origin(box):
    hook(box, "prompt", prompt="Check the backup.")
    hook(box, "stop", last_assistant_message="")
    hook(box, "prompt", prompt="Another Claude session sent a message: the backup log is in")
    assert CS.turn_origin(box[0], NAME) == "other"
    ok(send(box, "Reading the backup log.", "--kind", "answer", "--interim"))
    assert PM.all_records(box[0])[0]["asked"]["title"] == "Check the backup."


def test_news_then_final(box):
    hook(box, "prompt", prompt="Status?")
    ok(send(box, "A release went out.", "--kind", "news"))
    assert final_to(box, "All green.") == "user"
    hook(box, "prompt", prompt="And now?")
    ok(send(box, "The build passed.", "--kind", "news"))
    assert final_to(box, "[for Rowan] The build passed.") == "sessions"      # the same words


@pytest.mark.parametrize("args", [["--kind", "answer"], ["--kind", "urgent", "--reason", "writes fail"]])
def test_the_final_reply_stays_off_the_chat_after_an_answer_or_urgent_send(box, args):
    hook(box, "prompt", prompt="What now?")
    ok(send(box, "Restart it.", *args))
    assert final_to(box, "Done, I sent it.") == "sessions"
    assert final_to(box, "Done, sent.", stop_hook_active=True) == "sessions"      # the Stop after a blocked one is the same turn
    assert sent(box)[0]["status"] == "ok"      # the void of the blocked reply never names a sent line
    assert [r["status"] for r in lines(box) if r["src"] == "hook-stop"] == ["refused", "ok"]
    hook(box, "prompt", prompt="Thanks, anything else?")
    assert final_to(box, "Nothing else.") == "user"


def test_a_void_with_only_a_sent_line_names_nothing(box):
    ok(send(box, "Words.", "--kind", "news"))
    assert CS.void_last(box[0], NAME) is None


def test_a_recovered_final_reply_follows_the_same_rule(box):
    hook(box, "prompt", prompt="Status?")
    ok(send(box, "All green.", "--kind", "answer"))
    CS.append_recovered(box[0], NAME, "I answered above.", 2 ** 42)
    assert lines(box)[-1]["src"] == "reconcile" and lines(box)[-1]["to"] == "sessions"


@pytest.mark.parametrize("earlier", ["news", "answer"])
def test_an_urgent_send_is_not_swallowed_by_the_same_words_of_another_kind(box, earlier):
    ok(send(box, "The disk is full.", "--kind", earlier))
    urgent = ("--kind", "urgent", "--reason", "writes fail now")
    r = ok(send(box, "The disk is full.", *urgent))
    assert "stored once" not in r.stdout and [r["send"] for r in sent(box)] == [earlier, "urgent"]
    assert "stored once" in ok(send(box, "The  disk is full.", *urgent)).stdout      # the same urgent again
    assert "stored once" in ok(send(box, "The disk is full.", "--kind", earlier)).stdout
    assert len(sent(box)) == 2
    ok(send(box, "The disk is full.", "--kind", "urgent", "--reason", "and now reads fail"))      # a new reason is a new urgent message
    assert len(sent(box)) == 3
