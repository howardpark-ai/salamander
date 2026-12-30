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
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatlinks as LK
from sala_web import chatrendered as RN
from sala_web import chatstore as CS
from sala_web import chatthread as CTH
from sala_web import chatturns as CT
from sala_web import chatunread as CU
from sala_web import chatview as CV
from sala_web import panelstore as PS
from sala_web import promiserows as PR
from sala_web import promises as PM
from sala_web import promisewatch as PW
from sala_web import readyauto as RA
from sala_web import transcript as TR
from test_chat_thread import said, write
from test_chatturns import assistant, human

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
    rows = {n: {"id": n, "name": n, "state": "live", "transcripts": [{"id": s}]}
            for n, s in ((NAME, SID), (OTHER, OTHER_SID))}
    (state / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": rows}))   # hooks write for a row only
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
        assert "[name](url)" in r.stdout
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
    assert json.loads(seen.read_text()) == {"session": NAME, "body": "Fine words.", "kind": "news", "to": "", "interim": False, "soon": False, "reason": "",
                                        "tapped": None,
                                           "replaces": [], "same_topic": [], "other_topic": []}
    assert [r["body"] for r in sent(box)] == ["Fine words."]


@pytest.mark.parametrize("args,body", [(["--kind", "answer"], "   "), (["--kind", "answer"], "Done. <!-- kept: q:r:demo-chat:9 -->"),
                                       (["--kind", "news"], "[for Rowan] urgent: look now\nWords."), (["--kind", "urgent", "--reason", "x y"], "Words."),
                                       (["--kind", "answer"], "x" * 200_000)], ids=["empty", "kept-marker", "urgent-line", "short-reason", "too-long"])
def test_a_refused_message_stores_nothing(box, args, body):
    r = send(box, body, *args)
    assert r.returncode in (1, 2) and not (box[0] / "chat-record").exists()


U = "https://example.org/a/b?q=1"


@pytest.mark.parametrize("body", [
    f"Open `{U}` now.",
    f"Open ``{U}`` now.",
    f"Run `curl {U}` first.",
    "Open `HTTP://example.org/x`.",
    f"Open `{U}`, or [the other page](https://example.org/other).",
    f"Open `{U}`. The shape is `[name]({U})`.",
    f"Open `{U}`.\n\n```\n[name]({U})\n```",
    f"![shot]({U}) is `{U}`",
    f"```\ncode\n```\nThen `{U}`.",
    f"- ```sh\n  make\n  ```\n\nThen `{U}`.",
    f"1. ```\n   make\n   ```\n2. Open `{U}`.",
    f"- ```\n  make\nThen `{U}`.",
    f"> ```\n> make\nThen `{U}`.",
    f"Words\n    ```\n\nThen `{U}`.",
    f"Words.\n\n    ```\n\nThen `{U}`.",
    f"A backslash \\\\`{U}` here.",
    f"`{U}`\n\n[unused]: {U}",
    f'`{U}` <img src="{U}">',
    f"`{U}` <!-- {U} -->",
], ids=["plain", "double-tick", "in-a-command", "upper-scheme", "other-address-linked", "link-in-code", "link-in-fence",
        "image-only", "after-a-fence", "after-a-list-fence", "after-a-numbered-fence", "after-an-unclosed-list-fence",
        "after-an-unclosed-quote-fence", "after-an-indented-tick-line", "after-indented-code", "after-two-backslashes",
        "unused-reference", "image-tag-only", "comment-only"])
def test_a_backticked_address_with_no_link_is_refused(box, body):
    r = send(box, body, "--kind", "answer")
    assert r.returncode == 1 and "nothing stored" in r.stderr and "[name](url)" in r.stderr, r.stderr
    assert not (box[0] / "chat-record").exists()


def test_a_backticked_address_in_the_urgent_reason_is_refused(box):
    r = send(box, "Words.", "--kind", "urgent", "--reason", f"`{U}` is down")
    assert r.returncode == 1 and "[name](url)" in r.stderr and not (box[0] / "chat-record").exists()


@pytest.mark.parametrize("body", [
    f"Open [the page]({U}).",
    f"Open {U} now.",
    f"Open `{U}`, that is [the page]({U}).",
    f"Open [`{U}`]({U}).",
    f"Open `{U}.` or [the page]({U}).",
    f'Open `{U}`: [the page](<{U}> "title").',
    "`https://example.org/A_(b)` is [this](https://example.org/A_(b)).",
    f"Paste this:\n\n```\nsee `{U}`\ncurl {U}\n```",
    f"Paste this:\n~~~~\n`{U}`\n~~~~",
    f"Paste this:\n```sh\n`{U}`",
    "Open `chrome://extensions` and `chrome://settings/?u=https://example.org`.",
    "The `http` and `https://` schemes, and `example.org/a`.",
    f"A stray ` mark, then {U} and nothing closes it.",
    f"One ` mark.\n\n{U}\n\nAnother ` mark.",
    f"`{U}` or {U} now.",
    f"`{U}` or <{U}>.",
    f"`{U}` or **{U}**",
    f"`{U}` or [the page][p].\n\n[p]: {U}",
    f"`{U}` or [the page].\n\n[the page]: <{U}>",
    f'`{U}` or <a href="{U}">the page</a>.',
    f"[![shot](https://example.org/i.png)]({U}) is `{U}`",
    f"> ```\n> curl `{U}`\n> ```",
    f"- Paste:\n\n  ```\n  `{U}`\n  ```",
    f"Paste this:\n\n    curl `{U}`",
    f"- Paste:\n\n      curl `{U}`",
    "`https://example.org/a_(b_(c))` is [this](https://example.org/a_(b_(c))).",
    f"`{U}` is [a [nested [label]]]({U}).",
    f"`{U}` is [this]({U} (a title)).",
    "Give `https://...` or `https://<host>/x`, or `https://\u2026`.",
], ids=["link", "bare", "linked-too", "code-as-link-text", "sentence-dot", "angle-and-title", "parens", "fence",
        "tilde-fence", "open-fence", "chrome", "no-address", "stray-tick", "ticks-in-two-paragraphs",
        "bare-too", "angle-too", "bold-too", "reference", "shortcut-reference", "html-link",
        "linked-image", "quoted-fence", "list-fence", "indented-code", "indented-code-in-list", "nested-parens",
        "nested-label", "paren-title", "placeholder"])
def test_a_message_that_can_be_clicked_or_pasted_is_stored(box, body):
    ok(send(box, body, "--kind", "news"))
    assert [r["body"] for r in sent(box)] == [body.strip()]


def test_a_long_code_span_is_read_at_once():
    began = time.monotonic()
    assert LK.unlinked("`" + "a" * 19900 + "`") is None
    assert time.monotonic() - began < 1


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
    again = ok(send(box, "The  cable.\n", "--kind", "answer"))
    assert first in again.stdout and "stored once" in again.stdout and len(sent(box)) == 1
    hook(box, "prompt", prompt="Say it again?")
    ok(send(box, "The cable.", "--kind", "answer"))
    assert len(sent(box)) == 2


def test_the_same_words_after_a_turn_end_are_stored_again(box):
    """A blocked Stop and a turn that starts with no input line look alike here: a second line shows, and no real send is lost."""
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "The cable.", "--kind", "answer"))
    hook(box, "stop", last_assistant_message="")
    assert "stored once" not in ok(send(box, "The cable.", "--kind", "answer")).stdout and len(sent(box)) == 2


def test_a_promise_sent_after_a_turn_end_with_no_input_line_names_no_older_request(box):
    hook(box, "prompt", prompt="Check the backup.")
    hook(box, "stop", last_assistant_message="Done.")
    ok(send(box, "Reading the disk report.", "--kind", "answer", "--interim"))
    (rec,) = PM.all_records(box[0])
    assert "asked" not in rec and [r["text"] for r in PR.compute([rec])] == ["Reading the disk report."]


@pytest.mark.parametrize("kind,final", [("answer", "I sent the answer."), ("urgent", "I sent it."), ("answer", "[sessions only] Sent.")],
                         ids=["answer", "urgent", "sessions-mark"])
def test_a_send_and_the_hidden_final_reply_count_as_one(box, no_age_roll, kind, final):
    hook(box, "prompt", prompt="What now?")
    ok(send(box, "Restart it.", "--kind", kind, *(["--reason", "writes fail"] if kind == "urgent" else [])))
    assert final_to(box, final) == "sessions"
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 1
    assert [r["id"] for r in CU.store_replies(box[0], NAME)] == [sent(box)[0]["id"]]      # what the notice reads too


def test_a_recovered_final_reply_of_a_sent_turn_is_not_counted(box, no_age_roll):
    CS.write_input(box[0], NAME, "What now?", "hook-prompt", ts_ms=at(1))
    CS.write_send(box[0], NAME, "Restart it.", send="answer", owner="Rowan", ts_ms=at(2))
    assert CS.append_recovered(box[0], NAME, "I sent the answer.", at(3))
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 1


def draw(box, *ids):
    RN.record(box[0], NAME, [{"id": i, "kind": "assistant", "text": "shown"} for i in ids])
    PW.reconcile(box[0], NAME, None, box[0] / "no-projects", "Rowan", {}, 1000)


def test_interim_then_final_opens_a_row_and_closes_it_when_the_answer_is_shown(box):
    hook(box, "prompt", prompt="Why did the sync stop?")
    r = ok(send(box, "Looking at the sync.", "--kind", "answer", "--interim"))
    (rec,) = PM.all_records(box[0])
    assert rec["state"] == "open" and rec["asked"]["title"] == "Why did the sync stop?" and f"--to q:{rec['id']}" in r.stdout
    assert sent(box)[0]["label"] == "pre-answer"
    assert final_to(box, "Still looking, more soon.") == "sessions"      # the final reply is a record only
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


def test_a_shown_interim_with_to_closes_the_named_promise_and_leaves_its_own_row(box):
    hook(box, "prompt", prompt="Why did the sync stop?")
    first = CS.write_send(box[0], NAME, "Looking at the sync.", send="answer", interim=True, owner="Rowan")[0]
    ok(send(box, "The token had expired. The fix comes next.", "--kind", "answer", "--to", f"q:{first}", "--interim"))
    second = sent(box)[-1]["id"]
    assert [r["state"] for r in PM.all_records(box[0])] == ["open", "open"]      # stored is not shown
    draw(box, second)
    old, new = PM.all_records(box[0])
    assert (old["state"], old["why"], old["closed_by"]) == ("closed", "shown", second)
    assert [r["id"] for r in PR.compute([new])] == [second]


def test_an_interim_with_to_and_no_record_of_its_own_closes_nothing(box):
    first = CS.write_send(box[0], NAME, "Looking.", send="answer", interim=True, owner="Rowan")[0]
    second = CS.write_send(box[0], NAME, "Still on it.", send="answer", interim=True, owner="Rowan", to_id=first)[0]
    PM._path(box[0], NAME, int(second.rsplit(":", 1)[1])).unlink()      # its record could not be written
    draw(box, second)
    assert [(r["id"], r["state"]) for r in PM.all_records(box[0])] == [(first, "open")]


def test_a_promise_sent_in_a_turn_another_session_started_names_no_request(box):
    hook(box, "prompt", prompt="Check the backup.")
    hook(box, "stop", last_assistant_message="")
    for note, words in (("the disk report is in", "Reading the disk report."), ("the cert is old", "Renewing the cert.")):
        hook(box, "prompt", prompt=f"Another Claude session sent a message: {note}")
        assert CS.turn_origin(box[0], NAME) == "other"
        ok(send(box, words, "--kind", "answer", "--interim"))
    records = PM.all_records(box[0])
    assert ["asked" in r for r in records] == [False, False]
    assert sorted(r["text"] for r in PR.compute(records)) == ["Reading the disk report.", "Renewing the cert."]      # a row each, in its own words


@pytest.mark.parametrize("first,second", [({}, {"interim": True}), ({}, {"soon": True}), ({}, {"to_id": "r:demo-chat:99"}),
                                          ({"to_id": "r:demo-chat:98"}, {"to_id": "r:demo-chat:99"})], ids=["interim", "soon", "to", "another-to"])
def test_the_same_words_with_another_to_interim_or_soon_are_not_a_repeat(box, first, second):
    say = lambda **kw: CS.write_send(box[0], NAME, "On it.", send="answer", owner="Rowan", **kw)
    one, two = say(**first), say(**second)
    assert two[1] is True and two[0] != one[0] and len(sent(box)) == 2
    assert say(**first) == (one[0], False) and say(**second) == (two[0], False)      # the very same call is still one line


def test_a_second_promise_in_the_same_words_is_closed_by_its_own_id(box):
    q1 = CS.write_send(box[0], NAME, "Looking at the disk.", send="answer", interim=True, owner="Rowan")[0]
    q2 = CS.write_send(box[0], NAME, "Looking at the cert.", send="answer", interim=True, owner="Rowan")[0]
    for q in (q1, q2):
        ok(send(box, "It is fixed.", "--kind", "answer", "--to", f"q:{q}"))
    assert [r.get("kept") for r in sent(box)[2:]] == [[q1], [q2]]


@pytest.mark.parametrize("to", [["--to="], ["--to", ""], ["--to", "q:junk"], ["--to", "q:r:demo-chat:999"]], ids=["empty", "empty-arg", "malformed", "unknown"])
def test_a_to_that_names_no_open_promise_stores_the_message_and_says_so(box, to):
    r = ok(send(box, "Words.", "--kind", "answer", *to))
    assert "warning" in r.stderr and "--to" in r.stderr and [x["body"] for x in sent(box)] == ["Words."]
    assert "warning" in ok(send(box, "Words.", "--kind", "answer", *to)).stderr      # the repeat says so too


def test_a_to_that_names_an_open_promise_says_nothing(box):
    q = CS.write_send(box[0], NAME, "Looking.", send="answer", interim=True, owner="Rowan")[0]
    assert ok(send(box, "Found it.", "--kind", "answer", "--to", f"q:{q}")).stderr == ""


# ── a sent line is never the copy of transcript text ──────────────────────────────────────────────
CWD = "/w/demo"
LONG = "Deploy done. Two checks ran after it and both passed, so nothing else is needed."


def at(minute: int, second: int = 0) -> int:
    return int(datetime(2026, 10, 14, 10, minute, second, tzinfo=timezone.utc).timestamp() * 1000)


def projects(tmp_path, transcript):
    p = tmp_path / "projects" / TR.project_slug(CWD) / f"{SID}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    write(p, transcript)
    return tmp_path / "projects"


SESS = SimpleNamespace(cwd=CWD, session_id=SID, name=NAME, status="idle")


def screen(box, tmp_path, transcript, rest=False):
    page = CV.answer(name=NAME, sess=SESS, projects_dir=projects(tmp_path, transcript), owner="Rowan", n=100, before=None, after=None, host="", cache={},
                     state_dir=box[0], rest=rest)
    return [text for _, text in said(page["messages"])]


@pytest.fixture
def no_age_roll(monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)


@pytest.mark.parametrize("words,kw,final", [
    ("Deploy done.", {"send": "answer"}, LONG),
    ("Yes.", {"send": "answer"}, "Yes. It is on."),
    ("Deploy done.", {"send": "news"}, LONG),
    ("Deploy done.", {"send": "answer", "interim": True}, LONG),
], ids=["answer", "short", "news", "interim"])
def test_the_screen_draws_a_sent_line_as_sent(box, tmp_path, no_age_roll, words, kw, final):
    CS.write_input(box[0], NAME, "Is it done?", "hook-prompt", ts_ms=at(1))
    CS.write_send(box[0], NAME, words, owner="Rowan", ts_ms=at(2), **kw)
    CS.write_reply(box[0], NAME, final, ts_ms=at(3, 1))
    assert screen(box, tmp_path, [human("Is it done?", 1), assistant(final, 3)]) == ["Is it done?", words]


def test_narration_that_holds_the_sent_words_does_not_replace_the_sent_line(box, tmp_path, no_age_roll):
    narration = "Deploy done. Now I check the logs."
    CS.write_input(box[0], NAME, "Is it done?", "hook-prompt", ts_ms=at(1))
    CS.write_send(box[0], NAME, "Deploy done.", send="news", owner="Rowan", ts_ms=at(2))
    got = screen(box, tmp_path, [human("Is it done?", 1), assistant(narration, 2, stop="tool_use", tool=True)])
    assert sorted(got[1:]) == sorted(["Deploy done.", narration])


def test_the_panel_takes_no_transcript_reply_for_a_sent_line(box, no_age_roll):
    rid = CS.write_send(box[0], NAME, "Deploy done.", send="news", owner="Rowan", ts_ms=at(2))[0]
    facts = {"replies": [{"uuid": "a1", "ts": at(3) / 1000, "turn": "h1", "text": LONG}], "messages": []}
    for lines in (PS.lines_of(box[0], NAME, {}), PS._Lines.of(CV._lines(CS.lines(box[0], NAME), CT._mark_re("Rowan")))):
        got = PS.apply(facts, lines, at(1) / 1000, {})
        assert [(r["uuid"], r["text"]) for r in got["replies"]] == [("a1", LONG), (rid, "Deploy done.")]


def test_compare_gives_a_sent_line_no_transcript_message(box, tmp_path, no_age_roll):
    CS.write_input(box[0], NAME, "Is it on?", "hook-prompt", ts_ms=at(1))
    CS.write_input(box[0], NAME, "Another Claude session sent a message: status?", "hook-prompt", ts_ms=at(5))
    rid = CS.write_send(box[0], NAME, "Yes.", send="news", owner="Rowan", ts_ms=at(6))[0]      # held: not drawn
    rows = CS.compare(box[0], NAME, sess=SESS, projects_dir=projects(tmp_path, [human("Is it on?", 1), assistant("Yes. It is on.", 2)]), owner="Rowan")
    assert [(r["drawn"], r["why"]) for r in rows if r["id"] == rid] == [(False, "not drawn by the screen path")]
    assert not any(r["flag"] for r in rows if r["id"] != rid)


def test_a_sent_line_is_not_the_stored_copy_of_a_final_reply(box):
    CS.write_send(box[0], NAME, "All green.", send="news", owner="Rowan", ts_ms=at(2))
    assert not CS.has_reply(box[0], NAME, "All green.", at(2))
    assert CS.append_recovered(box[0], NAME, "All green.", at(2))
    assert lines(box)[-1]["to"] == "sessions"      # recorded, and off the chat: the send already said it


def test_news_then_final(box):
    hook(box, "prompt", prompt="Status?")
    ok(send(box, "A release went out.", "--kind", "news"))
    assert final_to(box, "All green.") == "sessions"
    hook(box, "prompt", prompt="And now?")
    ok(send(box, "The build passed.", "--kind", "news"))
    assert final_to(box, "[for Rowan] The build passed.") == "sessions"


@pytest.mark.parametrize("args", [["--kind", "answer"], ["--kind", "urgent", "--reason", "writes fail"]])
def test_the_final_reply_stays_off_the_chat_after_an_answer_or_urgent_send(box, args):
    hook(box, "prompt", prompt="What now?")
    ok(send(box, "Restart it.", *args))
    assert final_to(box, "Done, I sent it.") == "sessions"
    assert final_to(box, "Done, sent.", stop_hook_active=True) == "sessions"      # the Stop after a blocked one is the same turn
    assert sent(box)[0]["status"] == "ok"      # the void of the blocked reply never names a sent line
    assert [r["status"] for r in lines(box) if r["src"] == "hook-stop"] == ["ok", "ok"]      # nothing to take back: neither was in the chat
    hook(box, "prompt", prompt="Thanks, anything else?")
    assert final_to(box, "Nothing else.") == "sessions"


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


# ── a scheduled turn's send shows at once ─────────────────────────────────────────────────────────
def scheduled(label: str) -> str:
    return f"[stackshot message] from scheduled-turn (to demo-chat):\n[scheduled-turn]\nScheduled turn ({label})."


def answered_then(box):
    """The owner asked and got an answer, so the chat is closed: what is sent from here on waits, unless something opens it."""
    hook(box, "prompt", prompt="Is the backup done?")
    ok(send(box, "Yes, it is done.", "--kind", "answer"))
    hook(box, "stop", last_assistant_message="")


def state_of_last_send(box) -> str:
    rows = CS.lines(box[0], NAME)
    return CS.send_states(rows, {})[sent(box)[-1]["id"]]


def test_a_send_of_another_session_s_turn_after_an_answer_waits(box):
    answered_then(box)
    hook(box, "prompt", prompt="Another Claude session sent a message: the report is in")
    ok(send(box, "The report came in.", "--kind", "news"))
    assert state_of_last_send(box) == "waiting"


@pytest.mark.parametrize("label", ["morning", "evening"])
@pytest.mark.parametrize("kind", ["news", "answer"])
def test_a_scheduled_turns_send_shows_at_once(box, label, kind):
    answered_then(box)
    hook(box, "prompt", prompt=scheduled(label))
    ok(send(box, "Two things need a look today.", "--kind", kind))
    assert state_of_last_send(box) == "shown"


@pytest.mark.parametrize("between", ["another-message", "blocked-stop"])
def test_a_scheduled_turns_send_still_shows_after_a_message_or_a_blocked_stop_in_the_turn(box, between):
    answered_then(box)
    hook(box, "prompt", prompt=scheduled("morning"))
    if between == "another-message":
        hook(box, "prompt", prompt="Another Claude session sent a message: the report is in")
    else:
        hook(box, "stop", last_assistant_message="")
    ok(send(box, "Two things need a look today.", "--kind", "news"))
    assert state_of_last_send(box) == "shown"


def test_the_turn_after_a_scheduled_one_waits_again(box):
    answered_then(box)
    hook(box, "prompt", prompt=scheduled("morning"))
    ok(send(box, "Two things need a look today.", "--kind", "answer"))
    hook(box, "stop", last_assistant_message="")
    hook(box, "prompt", prompt="Another Claude session sent a message: the report is in")
    ok(send(box, "The report came in.", "--kind", "news"))
    assert state_of_last_send(box) == "waiting"


# ── when the send-only rule applies, and when it stops ───────────────────────────────────────────
def thread_read(box, tmp_path, transcript, rest=False):
    """The transcript read (SALA_CHAT_FROM=transcript, and a result opened with `?entry=`)."""
    projects(tmp_path, transcript)
    page = CTH.answer(name=NAME, sess=SESS, projects_dir=tmp_path / "projects", owner="Rowan", n=100, before=None, around=None, after=None, host="", cache={},
                      state_dir=box[0], rest=rest)
    return [text for _, text in said(page["messages"])]


def turn(box, ask, final, minute):
    CS.write_input(box[0], NAME, ask, "hook-prompt", ts_ms=at(minute))
    CS.write_reply(box[0], NAME, final, ts_ms=at(minute, 30))
    return [human(ask, minute), assistant(final, minute)]


def test_with_the_store_off_the_chat_is_as_before_the_rule(box, tmp_path, no_age_roll, monkeypatch):
    tr = turn(box, "Is it done?", "It is done.", 1)
    monkeypatch.setenv("SALA_CHAT_STORE", "off")
    tr += [human("And now?", 2), assistant("Still done.", 2)]
    assert CS.sends_only_since(box[0], NAME) is None
    for read in (screen, thread_read):
        assert read(box, tmp_path, tr) == ["Is it done?", "It is done.", "And now?", "Still done."], read.__name__
    facts = {"replies": [{"uuid": "a1", "ts": at(1, 30) / 1000, "turn": "h1", "text": "It is done."}], "messages": []}
    assert PS.apply(facts, PS.lines_of(box[0], NAME, {}), at(1) / 1000, {})["replies"] == facts["replies"]


def live_turn(box, prompt: str, *words: str) -> list[dict]:
    """One turn through the real hooks at the clock's own time: its transcript lines, `words` being what it wrote on the way to a tool call and then its final."""
    def now() -> str:
        time.sleep(0.01)
        return datetime.now(timezone.utc).isoformat()
    hook(box, "prompt", prompt=prompt)
    out = [human(prompt, timestamp=now())]
    out += [assistant(w, stop="tool_use", tool=True) | {"timestamp": now()} for w in words[:-1]]
    out.append(assistant(words[-1]) | {"timestamp": now()})
    time.sleep(0.01)
    hook(box, "stop", last_assistant_message=words[-1])
    out.append({"type": "system", "subtype": "stop_hook_summary", "timestamp": now(), "isSidechain": False, "hookErrors": []})      # without it a read holds the reply
    return out


@pytest.mark.parametrize("old_way", ["off switch", "reverted writer"])
def test_the_store_back_on_keeps_what_the_reader_saw_while_it_was_off(box, tmp_path, no_age_roll, monkeypatch, old_way):
    tr = live_turn(box, "First?", "First done.")
    # the old way: the switch stops the hooks' writes; reverted code writes the final reply as any session's
    name, value = ("SALA_CHAT_STORE", "off") if old_way == "off switch" else ("SALA_CHAT_SESSION", "")
    was = os.environ.get(name)
    monkeypatch.setenv(name, value)
    tr += live_turn(box, "Second?", "Reading the log.", "Second done.")
    monkeypatch.delenv(name) if was is None else monkeypatch.setenv(name, was)
    seen = ["Second?", "Reading the log.", "Second done."]
    for read in (screen, thread_read):      # before a new turn, and after one
        assert read(box, tmp_path, tr) == ["First?", *seen], read.__name__
    tr += live_turn(box, "Third?", "Looking.", "Third done.")
    for read in (screen, thread_read):
        assert read(box, tmp_path, tr) == ["First?", *seen, "Third?"], read.__name__


def test_the_store_off_after_an_interrupted_turn_draws_none_of_that_turns_words(box, tmp_path, no_age_roll, monkeypatch):
    tr = live_turn(box, "First?", "First done.")
    hook(box, "prompt", prompt="Second?")      # interrupted under the rule: words mid-turn, no Stop
    time.sleep(0.01)
    now = lambda: datetime.now(timezone.utc).isoformat()
    tr += [human("Second?", timestamp=now()), assistant("Withheld words.", stop="tool_use", tool=True) | {"timestamp": now()}]
    time.sleep(0.01)
    monkeypatch.setenv("SALA_CHAT_STORE", "off")
    tr += live_turn(box, "Third?", "Third done.")
    monkeypatch.delenv("SALA_CHAT_STORE")
    for read in (screen, thread_read):
        assert read(box, tmp_path, tr) == ["First?", "Second?", "Third?", "Third done."], read.__name__


def test_bad_bytes_in_the_span_file_spoil_their_own_line_alone(box, no_age_roll):
    CS.write_reply(box[0], NAME, "Under the rule.", ts_ms=at(2))
    mark = next((box[0] / "chat-record" / "store").glob("*.sends-only"))
    mark.with_name(mark.name + ".shown").write_bytes(b"\xff\xfe torn\n" + f"{at(3)} {at(4)}\n".encode())
    cut = CS.sends_only_since(box[0], NAME)
    assert CS.withheld(cut, at(2, 30)) and not CS.withheld(cut, at(3, 30))


def test_a_roll_keeps_what_was_written_the_old_way(box, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    CS.write_reply(box[0], NAME, "Under the rule.", ts_ms=at(1))
    CS.write_turn_end(box[0], NAME, ts_ms=at(1, 1))
    monkeypatch.setenv("SALA_CHAT_SESSION", "")
    CS.write_reply(box[0], NAME, "The old way.", ts_ms=at(2))
    CS.write_turn_end(box[0], NAME, ts_ms=at(2, 1))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setattr(CS, "ROLL_BYTES", 1)
    monkeypatch.setattr(CS, "KEEP_BYTES", 1)
    CS.write_turn_end(box[0], NAME, ts_ms=at(3))
    assert [r for r in CS.lines(box[0], NAME) if r["kind"] == "text"] == []
    cut = CS.sends_only_since(box[0], NAME)
    assert not CS.withheld(cut, at(2)) and CS.withheld(cut, at(2, 30))


def test_a_roll_past_the_turn_end_before_an_old_way_reply_draws_nothing_earlier(box, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    CS.write_reply(box[0], NAME, "Under the rule.", ts_ms=at(1))
    CS.write_turn_end(box[0], NAME, ts_ms=at(1, 1))
    monkeypatch.setenv("SALA_CHAT_SESSION", "")
    CS.write_reply(box[0], NAME, "The old way.", ts_ms=at(2))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setattr(CS, "ROLL_BYTES", 1)
    monkeypatch.setattr(CS, "KEEP_BYTES", 1)
    assert CS.roll(box[0], NAME)                       # the old-way reply is all the live file keeps
    cut = CS.sends_only_since(box[0], NAME)
    assert CS.withheld(cut, at(1)) and not CS.withheld(cut, at(2))


def test_with_the_setting_off_an_earlier_turn_of_the_chat_session_is_read_as_any_sessions(box, no_age_roll, monkeypatch):
    turn(box, "Is it done?", "It is done.", 1)
    monkeypatch.setenv("SALA_CHAT_SESSION", "")
    assert CS.sends_only_since(box[0], NAME) is None
    facts = {"replies": [{"uuid": "a1", "ts": at(1, 30) / 1000, "turn": "h1", "text": "It is done."}], "messages": []}
    got = PS.apply(facts, PS.lines_of(box[0], NAME, {}), at(1) / 1000, {})["replies"]
    assert [r["text"] for r in got] == ["It is done."]


def test_the_first_turn_under_the_rule_draws_none_of_its_words_while_it_runs(box, tmp_path, no_age_roll):
    """A reload between the prompt and the Stop, after a send: the hook marked the start of the turn, not its end."""
    hook(box, "prompt", prompt="Is it done?")
    now = datetime.now(timezone.utc)
    CS.write_send(box[0], NAME, "Looking.", send="news", owner="Rowan")
    tr = [human("Is it done?", timestamp=now.isoformat()), assistant("I look at the logs.", stop="tool_use", tool=True) | {"timestamp": now.isoformat()}]
    assert CS.sends_only_since(box[0], NAME) is not None
    for read in (screen, thread_read):
        assert "I look at the logs." not in read(box, tmp_path, tr), read.__name__


def test_a_lost_mark_file_is_read_back_from_the_store(box, tmp_path, no_age_roll):
    tr = turn(box, "Is it done?", "It is done.", 1)
    (CS._dir(box[0]) / f"{CS.write_stem(box[0], NAME)}{CS.SENDS_ONLY_EXT}").unlink()
    assert CS.sends_only_since(box[0], NAME) == at(1)
    tr += turn(box, "And now?", "Still done.", 2)
    assert CS.sends_only_since(box[0], NAME) == at(1)
    for read in (screen, thread_read):
        assert read(box, tmp_path, tr) == ["Is it done?", "And now?"], read.__name__


def test_an_api_error_after_a_send_is_drawn_and_the_words_before_it_are_not(box, tmp_path, no_age_roll):
    turn(box, "Ready?", "Ready.", 1)
    CS.write_input(box[0], NAME, "Run it.", "hook-prompt", ts_ms=at(2))
    CS.write_send(box[0], NAME, "Running.", send="news", owner="Rowan", ts_ms=at(2, 10))
    broke = assistant("API Error: overloaded", 3) | {"isApiErrorMessage": True}
    broke["message"]["model"] = "<synthetic>"
    tr = [human("Run it.", 2), assistant("I run the tool now.", 2, stop="tool_use", tool=True), broke]
    for read in (screen, thread_read):
        got = read(box, tmp_path, tr, rest=True)      # as the chat page asks (`replies=1`)
        assert "I run the tool now." not in got and any("overloaded" in t for t in got), read.__name__


def interim(box, body, *to):
    return CS.write_send(box[0], NAME, body, send="answer", interim=True, owner="Rowan", to_id=",".join(to))[0]


def states(box):
    return [r["state"] for r in PM.all_records(box[0])]


@pytest.mark.parametrize("form", ["commas", "repeated"])
def test_one_send_names_every_promise_it_answers_and_closes_them_all(box, form):
    q1, q2 = interim(box, "Looking at the disk."), interim(box, "Looking at the cert.")
    to = ["--to", f"q:{q1},q:{q2}"] if form == "commas" else ["--to", f"q:{q1}", "--to", f"q:{q2}"]
    r = ok(send(box, "Both are fixed.", "--kind", "answer", *to))
    assert "warning" not in r.stderr and sent(box)[-1]["kept"] == [q1, q2]
    again = ok(send(box, "Both are fixed.", "--kind", "answer", *to))
    assert "already sent" in again.stdout      # the same call is one line
    draw(box, sent(box)[-1]["id"])
    assert states(box) == ["closed", "closed"]


def test_a_to_list_with_one_unknown_id_closes_the_others_and_names_the_unknown(box):
    q1 = interim(box, "Looking at the disk.")
    r = ok(send(box, "Fixed.", "--kind", "answer", "--to", f"q:{q1},q:r:demo-chat:999"))
    assert "warning" in r.stderr and "q:r:demo-chat:999" in r.stderr and q1 not in r.stderr
    assert sent(box)[-1]["kept"] == [q1] and sent(box)[-1]["reply_to"] == "r:demo-chat:999"
    assert "already sent" in ok(send(box, "Fixed.", "--kind", "answer", "--to", f"q:{q1},q:r:demo-chat:999")).stdout


@pytest.mark.parametrize("to", [["--to", "q:r:demo-chat:1,junk"], ["--to", "q:r:demo-chat:1,"]],
                         ids=["no-q", "trailing-comma"])
def test_a_to_list_with_a_part_that_is_no_promise_id_is_a_wrong_call(box, to):
    r = send(box, "Words.", "--kind", "answer", *to)
    assert r.returncode == 2 and sent(box) == []


def chain(box):
    """Three promises, each handing the debt on to the next, none of the later two drawn: (ids oldest first)."""
    hook(box, "prompt", prompt="Why did the sync stop?")
    a = interim(box, "Looking at the sync.")
    hook(box, "stop", last_assistant_message="")
    # the later two name no request of his
    hook(box, "prompt", prompt="Another Claude session sent a message: the log is in")
    b = interim(box, "The token had expired. The fix comes next.", a)
    c = interim(box, "The fix is in. The rollout comes next.", b)
    return a, b, c


def test_a_chain_of_promises_is_one_row_and_its_last_answer_closes_all_of_it(box):
    a, b, c = chain(box)
    (row,) = PR.compute(PM.all_records(box[0]))
    assert row["n"] == 3 and sorted(e["id"] for e in row["reqs"]) == sorted([a, b, c])
    ok(send(box, "It is rolled out.", "--kind", "answer", "--to", f"q:{c}"))
    answer = sent(box)[-1]["id"]
    assert states(box) == ["open"] * 3
    draw(box, answer)
    assert [(r["state"], r["why"], r["closed_by"]) for r in PM.all_records(box[0])] == [("closed", "shown", answer)] * 3


def test_settling_the_last_of_a_chain_settles_it_and_removing_any_removes_the_row(box):
    a, b, c = chain(box)
    ok(send(box, "It is rolled out.", "--kind", "answer", "--no-promise"))      # no mark: what settle is for
    answer = sent(box)[-1]["id"]
    RN.record(box[0], NAME, [{"id": answer, "kind": "assistant", "text": "shown"}])
    assert PM.settle(box[0], c, answer, int(time.time() * 1000)) == ""
    assert [r.get("why") for r in PM.all_records(box[0])] == ["settled"] * 3
    a = interim(box, "Reading the log.")
    interim(box, "Reading the older log.", a)
    assert PM.remove(box[0], a, 1000) == ""
    assert [r.get("why") for r in PM.all_records(box[0])][-2:] == ["purged_on_request"] * 2


def test_naming_only_the_older_promise_leaves_the_newer_one_owed(box):
    a, b, c = chain(box)
    ok(send(box, "The token had expired.", "--kind", "answer", "--to", f"q:{a}"))
    draw(box, sent(box)[-1]["id"])
    assert states(box) == ["closed", "open", "open"]


def test_two_promises_that_hand_nothing_on_stay_two_rows(box):
    interim(box, "Looking at the disk.")
    interim(box, "Looking at the cert.")
    assert len(PR.compute(PM.all_records(box[0]))) == 2


def on_it(box, words):
    ok(send(box, words, "--kind", "answer", "--interim"))
    return f"q:{sent(box)[-1]['id']}"


def naming_unread(box):
    """The flag that names every answer he has not read, so only the promises are left to ask about."""
    numbers = ",".join(str(r["seq"]) for r in sent(box) if r.get("label") != "pre-answer")
    return ["--other-topic", numbers] if numbers else []


def open_ids(box):
    return [f"q:{r['id']}" for _, r in PM.open_of(box[0], NAME)]


def test_an_answer_naming_no_promise_is_refused_while_one_is_open(box):
    q = on_it(box, "Looking at the disk.")
    for args in ([], ["--to", "q:r:demo-chat:999"], ["--soon"]):
        r = send(box, "The disk is full.", "--kind", "answer", *args)
        assert r.returncode == 1 and "NOT sent" in r.stderr and "nothing is stored" in r.stderr, r.stderr
        assert f"{q}  Looking at the disk." in r.stderr and "--no-promise" in r.stderr
    assert [r["body"] for r in sent(box)] == ["Looking at the disk."] and open_ids(box) == [q]
    ok(send(box, "The disk is full.", "--kind", "answer", "--to", q))
    assert sent(box)[-1]["kept"] == [q[2:]]


def test_the_refusal_lists_every_open_promise_and_naming_one_passes(box):
    a, b = on_it(box, "Looking at the disk."), on_it(box, "Checking the cert.")
    r = send(box, "Both are fine.", "--kind", "answer")
    assert r.returncode == 1 and "2 are open" in r.stderr, r.stderr
    assert f"{a}  Looking at the disk." in r.stderr and f"{b}  Checking the cert." in r.stderr
    ok(send(box, "The cert is fine.", "--kind", "answer", "--to", b))
    r = send(box, "Something else.", "--kind", "answer", *naming_unread(box))
    assert r.returncode == 1, r.stderr
    assert f"{b}  Checking the cert.  (an answer to it is stored, not yet shown)" in r.stderr
    ok(send(box, "Something else.", "--kind", "answer", "--no-promise", *naming_unread(box)))
    assert "kept" not in sent(box)[-1] and open_ids(box) == [a, b]


def test_an_answer_needs_no_name_when_no_promise_is_open(box):
    ok(send(box, "The disk is full.", "--kind", "answer"))
    assert [r["body"] for r in sent(box)] == ["The disk is full."]


@pytest.mark.parametrize("args", [["--kind", "answer", "--interim"], ["--kind", "news"],
                                  ["--kind", "urgent", "--reason", "writes fail"]],
                         ids=["interim", "news", "urgent"])
def test_a_send_that_is_no_answer_is_not_asked_about_promises(box, args):
    on_it(box, "Looking at the disk.")
    ok(send(box, "Another matter.", *args))
    assert len(sent(box)) == 2


def test_a_scheduled_turns_answer_is_not_asked_about_promises(box):
    on_it(box, "Looking at the disk.")
    hook(box, "stop", last_assistant_message="Done.")
    hook(box, "prompt", prompt=scheduled("morning"))
    ok(send(box, "All quiet.", "--kind", "answer"))


def test_replacing_the_unread_answer_of_a_promise_keeps_it(box):
    ok(send(box, "An earlier answer.", "--kind", "answer"))
    q = on_it(box, "Looking at the disk.")
    ok(send(box, "The disk is full.", "--kind", "answer", "--to", q, *naming_unread(box)))      # waits
    waiting = sent(box)[-1]["seq"]
    others = [n for n in naming_unread(box)[1].split(",") if int(n) != waiting]
    declared = ["--replaces", str(waiting), "--other-topic", ",".join(others)]
    ok(send(box, "The disk was full, now freed.", "--kind", "answer", *declared))
    assert sent(box)[-1]["kept"] == [q[2:]]


def test_no_promise_goes_with_a_plain_answer_only(box):
    for args in (["--kind", "news"], ["--kind", "answer", "--interim"],
                 ["--kind", "answer", "--to", "q:r:demo-chat:1"]):
        r = send(box, "Words.", *args, "--no-promise")
        assert r.returncode == 2 and "usage: sala chat send" in r.stderr, args
    assert lines(box) == []
