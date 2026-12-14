"""`sala chat delivered` (lib/chatdelivered.py, run by lib/chatlog.py): per hand-off message id, whether the reply that carried the peer's answer was drawn, and when.

Held here, on small made-up transcripts and registries written under pytest's tmp_path (removed by pytest; no process is started but the one that proves the
command loads with the standard library alone):
  - each state: unknown (no such sent message), waiting (sent, no reply), answered (the peer's reply landed; the digesting turn has no reply with words, or
    its reply is not in the drawn log), drawn (that reply is in the drawn log: `reply` and `drawn_at`, in the owner's zone);
  - held (the owner's reply-hold hook keeps the reply back): an unshown hold row of this conversation that matches the reply in time and text; a shown row, a row far in
    time, a row with other text, an absent, empty or malformed file, and the file of another conversation leave `answered`; a drawn reply is `drawn` whatever the file says;
  - the pairing is the strip's: a reply written before the peer's answer is no answer, a void reply (the stub) is skipped for the next one with words, a launch of
    two messages is answered only once both replied, either log file counts, a reply drawn is found whichever session's line it is;
  - the text form, the JSON form, an id asked twice, the order of the ids;
  - the shapes real transcripts have (a Portal result with a literal backslash-n before `message id`, a peer line whose header is its third line), an id sent twice, and a
    send older than the read window (unknown, with a note on stderr);
  - wrong calls (exit 2): an id of another shape, none, more than 50, no session, an unknown session, an ambiguous one, an unknown option; a known session with no
    transcript on this box answers `unknown` and exits 0;
  - it writes nothing: the state folder, the registry, the transcript and the code folders are the same before and after, and the command loads under
    `python3 -I -S` (no third-party package)."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_strip_facts import CODE, T0, assistant, peer, say, sent, use, user, write

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("chatlog_cli", ROOT / "lib" / "chatlog.py")
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

TID = "11111111-2222-4333-8444-555555555555"
A, B, C = "m-0a1b2c3d", "m-1a2b3c4d", "m-2a3b4c5d"
STAMP = "2026-12-09T21:50:03+09:00"


def conversation(*after_ask, mids=(A,)):
    """A turn that sends a stackshot message, then `after_ask`."""
    return [user("h", 0, "ask the peer"), assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
            sent("toolu_M", 2, *mids), assistant("a2", 3, say("asked")), *after_ask]


def answered(mid=A, reply="a3", text="they looked"):
    return [peer("p", 5, f" · id m-99887766 · re {mid}"), assistant(reply, 6, say(text))]


class Box:
    def __init__(self, tmp_path):
        self.root = tmp_path / "state"
        self.root.mkdir()
        self.projects = tmp_path / "projects"
        (self.projects / "-proj").mkdir(parents=True)
        self.registry = tmp_path / "sessions.json"
        self.xdg = tmp_path / "xdg"
        self.hold = self.xdg / "cos-held-replies"
        self.hold.mkdir(parents=True)
        self.rows = {"s1": {"id": "s1", "name": "chat-a", "state": "live", "transcripts": [{"id": TID}]}}
        self.save()

    def save(self):
        self.registry.write_text(json.dumps({"schema": 1, "sessions": self.rows}))

    def transcript(self, lines):
        write(self.projects / "-proj" / f"{TID}.jsonl", lines)

    def drawn(self, *entries, name="chat-rendered.log"):
        with (self.root / name).open("a", encoding="utf-8") as f:
            for uuid, stamp in entries:
                f.write("\t".join((stamp, "chat-a", uuid, "assistant", "0" * 12, "text")) + "\n")

    def held(self, *rows, conv=TID, raw=None):
        """The reply-hold hook's file for conversation `conv`: one JSON row each, or the text `raw`."""
        (self.hold / f"{conv}.jsonl").write_text(raw if raw is not None else "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def run(self, *argv, tz="Asia/Dubai"):
        out, err = io.StringIO(), io.StringIO()
        old, old_xdg = os.environ.get("SALA_TZ"), os.environ.get("XDG_STATE_HOME")
        os.environ["SALA_TZ"] = tz
        os.environ["XDG_STATE_HOME"] = str(self.xdg)
        os.environ["SALA_SESSIONS_FILE"], os.environ["SALA_PROJECTS"] = str(self.registry), str(self.projects)
        try:
            rc = CLI.main(["delivered", *argv], str(self.root), out, err)
        finally:
            os.environ.pop("SALA_SESSIONS_FILE", None)
            os.environ.pop("SALA_PROJECTS", None)
            if old_xdg is None:
                os.environ.pop("XDG_STATE_HOME", None)
            else:
                os.environ["XDG_STATE_HOME"] = old_xdg
            if old is None:
                os.environ.pop("SALA_TZ", None)
            else:
                os.environ["SALA_TZ"] = old
        return rc, out.getvalue(), err.getvalue()

    def states(self, *ids, session="chat-a"):
        rc, out, err = self.run("--session", session, "--json", *ids)
        assert (rc, err) == (0, "")
        return json.loads(out)


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def test_unknown_when_the_transcript_holds_no_such_sent_message(box):
    box.transcript(conversation())
    assert box.states("m-ffffffff") == {"m-ffffffff": {"state": "unknown", "reply": None, "drawn_at": None}}


def test_waiting_when_sent_and_no_reply_has_landed(box):
    box.transcript(conversation())
    assert box.states(A) == {A: {"state": "waiting", "reply": None, "drawn_at": None}}


def test_waiting_when_the_peer_answered_another_message(box):
    box.transcript(conversation(*answered("m-99999999")))
    assert box.states(A)[A]["state"] == "waiting"


def test_answered_when_the_peer_replied_and_the_turn_has_not_written_its_reply(box):
    box.transcript(conversation(peer("p", 5, f" · id m-99887766 · re {A}")))
    assert box.states(A) == {A: {"state": "answered", "reply": None, "drawn_at": None}}


def test_answered_when_the_reply_is_written_and_not_drawn(box):
    box.transcript(conversation(*answered()))
    box.drawn(("someone-else", STAMP))
    assert box.states(A) == {A: {"state": "answered", "reply": "a3", "drawn_at": None}}


def test_drawn_says_the_reply_and_when_in_the_owners_zone(box):
    box.transcript(conversation(*answered()))
    box.drawn(("a3", STAMP))
    assert box.states(A) == {A: {"state": "drawn", "reply": "a3", "drawn_at": "2026-12-09T16:50:03+04:00"}}


def native_answer(sec=5, who="p"):
    return user("n", sec, f'<cross-session-message from-name="{who}">\nlooked, no re header\n</cross-session-message>', origin="peer", isMeta=True)


def test_a_later_native_message_from_the_same_peer_answers_and_its_drawn_reply_is_drawn(box):
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))))
    box.drawn(("a3", STAMP))
    assert box.states(A) == {A: {"state": "drawn", "reply": "a3", "drawn_at": "2026-12-09T16:50:03+04:00"}}


def test_a_native_message_from_another_peer_leaves_it_waiting(box):
    box.transcript(conversation(native_answer(who="q"), assistant("a3", 6, say("x"))))
    assert box.states(A)[A]["state"] == "waiting"


def test_the_rotated_copy_of_the_log_counts_and_the_first_draw_is_the_time(box):
    box.transcript(conversation(*answered()))
    box.drawn(("a3", "2026-12-09T20:00:00+09:00"), name="chat-rendered.log.1")
    box.drawn(("a3", "2026-12-09T22:00:00+09:00"))
    assert box.states(A)[A]["drawn_at"] == "2026-12-09T15:00:00+04:00"


def test_a_reply_written_before_the_peers_answer_is_no_answer_even_when_drawn(box):
    box.transcript(conversation(*answered()))
    box.drawn(("a2", STAMP))        # the turn's own "asked": it answers the owner, not the peer's reply
    assert box.states(A)[A] == {"state": "answered", "reply": "a3", "drawn_at": None}


def test_a_void_reply_is_skipped_for_the_next_one_with_words(box):
    box.transcript(conversation(peer("p", 5, f" · id m-99887766 · re {A}"), assistant("a3", 6, say("No response requested.")), assistant("a4", 7, say("and the result"))))
    box.drawn(("a3", STAMP))        # the stub is no reply: drawn or not, it is not the answer
    assert box.states(A)[A] == {"state": "answered", "reply": "a4", "drawn_at": None}
    box.drawn(("a4", STAMP))
    assert box.states(A)[A] == {"state": "drawn", "reply": "a4", "drawn_at": "2026-12-09T16:50:03+04:00"}


def test_a_launch_of_two_messages_is_answered_only_when_both_replied(box):
    box.transcript(conversation(*answered(A), mids=(A, B)))
    box.drawn(("a3", STAMP))
    got = box.states(A, B)
    assert got[A] == {"state": "answered", "reply": None, "drawn_at": None}       # the launch has not ended: nothing digests yet
    assert got[B]["state"] == "waiting"
    box.transcript(conversation(*answered(A), peer("q", 7, f" · id m-99887755 · re {B}"), assistant("a5", 8, say("both done")), mids=(A, B)))
    box.drawn(("a5", STAMP))
    got = box.states(A, B)
    assert got[A]["state"] == got[B]["state"] == "drawn" and got[A]["reply"] == "a5"


def test_the_text_form_is_one_line_an_id_in_the_order_given_and_an_id_once(box):
    box.transcript(conversation(peer("p", 5, f" · id m-99887766 · re {A}"), peer("q", 6, f" · id m-99887755 · re {B}"), assistant("a3", 7, say("done")), mids=(A, B)))
    box.drawn(("a3", STAMP))
    rc, out, err = box.run("--session", "chat-a", B, "m-ffffffff", A, B)
    assert (rc, err) == (0, "")
    assert out.splitlines() == [f"{B} drawn 2026-12-09T16:50:03+04:00", "m-ffffffff unknown", f"{A} drawn 2026-12-09T16:50:03+04:00"]


def test_the_text_form_of_waiting_and_answered_has_no_time(box):
    box.transcript(conversation(peer("p", 5, f" · id m-99887766 · re {A}"), mids=(A, B)))
    assert box.run("--session", "chat-a", A, B)[1].splitlines() == [f"{A} answered", f"{B} waiting"]


def test_the_session_may_be_given_with_an_equals_sign(box):
    box.transcript(conversation())
    assert box.run("--session=chat-a", A)[1] == f"{A} waiting\n"


def test_a_known_session_with_no_transcript_here_knows_nothing(box):
    assert box.states(A)[A]["state"] == "unknown"
    box.rows["s1"]["transcripts"] = []
    box.save()
    assert box.states(A)[A]["state"] == "unknown"


def test_only_the_current_conversation_is_read(box):
    box.transcript(conversation())
    box.rows["s1"]["transcripts"] = [{"id": "00000000-0000-4000-8000-000000000000"}, {"id": TID}]
    box.save()
    assert box.states(A)[A]["state"] == "waiting"


@pytest.mark.parametrize("args", [
    ["--session", "chat-a", "m-1a2b3c4"],              # too short
    ["--session", "chat-a", "M-1A2B3C4D"],             # upper case
    ["--session", "chat-a", "m-1a2b3c4d5"],            # too long
    ["--session", "chat-a", "x-1a2b3c4d"],
    ["--session", "chat-a", f"{A},{B}"],
    ["--session", "chat-a", "--json"],                 # no id
    [A],                                               # no session
    ["--session", "chat-a", "--bogus", A],
    ["--session"],
    ["--session", "nobody", A],                        # not in the registry
])
def test_a_wrong_call_is_exit_2_with_a_sentence_and_the_usage(box, args):
    box.transcript(conversation())
    rc, out, err = box.run(*args)
    assert rc == 2 and out == ""
    assert err.splitlines()[0].startswith("sala chat delivered: ") and "usage: sala chat delivered" in err


def test_more_than_fifty_ids_is_exit_2_and_fifty_are_fine(box):
    box.transcript(conversation())
    many = ["m-%08x" % i for i in range(51)]
    assert box.run("--session", "chat-a", *many)[0] == 2
    got = box.states(*many[:50])
    assert len(got) == 50 and {v["state"] for v in got.values()} == {"unknown"}


def test_a_missing_registry_and_an_ambiguous_name_are_exit_2(box):
    box.rows["s2"] = {"id": "s2", "name": "chat-a", "state": "live", "transcripts": []}
    box.save()
    assert box.run("--session", "chat-a", A)[0] == 2
    box.registry.unlink()
    assert box.run("--session", "chat-a", A)[0] == 2


def test_a_retired_session_is_still_asked_when_no_live_one_has_the_name(box):
    box.transcript(conversation())
    box.rows["s1"]["state"] = "retired"
    box.save()
    assert box.states(A)[A]["state"] == "waiting"


def test_the_verb_is_in_the_unknown_verb_sentence_and_help_is_the_usage(box):
    out, err = io.StringIO(), io.StringIO()
    assert CLI.main(["nope"], str(box.root), out, err) == 2 and "delivered" in err.getvalue()
    out = io.StringIO()
    assert CLI.main(["--help"], str(box.root), out, io.StringIO()) == 0 and "sala chat delivered --session NAME [--json] <message-id>..." in out.getvalue()


def _tree(*roots: Path) -> dict:
    seen = {}
    for r in roots:
        for p in [r, *r.rglob("*")]:
            st = p.stat()
            seen[str(p)] = (st.st_size, st.st_mtime_ns, st.st_mode)
    return seen


def test_it_writes_nothing_and_loads_with_the_standard_library_alone(box, tmp_path):
    """Run as the shell runs it (`python3 -I -S`), so a third-party import in the pairing code would fail here, with the state folder, the registry, the transcript
    and the code folders compared before and after (a stray lock file, a log line or a compiled module shows)."""
    box.transcript(conversation(*answered()))
    box.drawn(("a3", STAMP))
    box.held({"ts": T0 + 6, "text": "they looked"}, {"ts": T0 + 6, "text": "x", "shown": True})
    watched = (box.root, box.projects, box.registry, box.xdg, ROOT / "lib", ROOT / "web" / "src")
    before = _tree(*watched)
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "SALA_STATE_DIR": str(box.root), "XDG_STATE_HOME": str(box.xdg), "SALA_TZ": "Asia/Dubai",
           "SALA_SESSIONS_FILE": str(box.registry), "SALA_PROJECTS": str(box.projects)}
    done = subprocess.run([sys.executable, "-I", "-S", str(ROOT / "lib" / "chatlog.py"), "delivered", "--session", "chat-a", "--json", A, B],
                          capture_output=True, text=True, env=env, timeout=60)
    assert (done.returncode, done.stderr) == (0, "")
    assert json.loads(done.stdout) == {A: {"state": "drawn", "reply": "a3", "drawn_at": "2026-12-09T16:50:03+04:00"}, B: {"state": "unknown", "reply": None, "drawn_at": None}}
    assert _tree(*watched) == before


# ---------- held: the owner's reply-hold hook keeps the reply back until the owner's next turn ----------

HELD = {"state": "held", "reply": "a3", "drawn_at": None}
ANSWERED = {"state": "answered", "reply": "a3", "drawn_at": None}


def held_box(box, *rows, text="they looked", **kw):
    box.transcript(conversation(*answered(text=text)))
    box.held(*rows, **kw)
    return box.states(A)[A]


def test_held_for_an_unshown_row_that_matches_the_reply(box):
    assert held_box(box, {"ts": T0 + 40, "text": "they looked"}) == HELD


LONG = "they looked at it twice and found nothing wrong"


def test_held_matches_whitespace_and_a_short_label_before_the_text(box):
    assert held_box(box, {"ts": T0 + 6, "text": "they   looked\n at it twice and found nothing wrong"}, text=LONG) == HELD
    assert held_box(box, {"ts": T0 + 6, "text": "[note] " + LONG}, text=LONG) == HELD
    assert held_box(box, {"ts": T0 + 6, "text": LONG + " and then some more words after it"}, text=LONG) == HELD


def test_a_short_reply_matches_only_a_row_with_the_same_text(box):
    assert held_box(box, {"ts": T0 + 6, "text": "booking is done and so on"}, text="ok") == ANSWERED
    assert held_box(box, {"ts": T0 + 6, "text": "ok"}, text="ok") == HELD


def test_the_same_text_only_late_in_the_row_does_not_match(box):
    assert held_box(box, {"ts": T0 + 6, "text": "x" * 100 + " " + LONG}, text=LONG) == ANSWERED


def test_a_row_with_a_huge_or_non_finite_time_is_not_held_and_the_call_exits_0(box):
    rows = [{"ts": 10 ** 400, "text": "ok"}, {"ts": 1e300, "text": "ok"}]
    raw = "".join(json.dumps(r) + "\n" for r in rows) + '{"ts": NaN, "text": "ok"}\n{"ts": Infinity, "text": "ok"}\n'
    assert held_box(box, raw=raw, text="ok") == ANSWERED
    assert box.run("--session", "chat-a", A)[0] == 0


def test_a_deeply_nested_line_is_skipped_and_a_later_good_row_still_holds(box):
    assert held_box(box, raw="[" * 100000 + "\n" + json.dumps({"ts": T0 + 6, "text": "they looked"}) + "\n") == HELD


def test_a_shown_row_stays_answered(box):
    assert held_box(box, {"ts": T0 + 6, "text": "they looked", "shown": True, "shown_at": T0 + 9}) == ANSWERED


def test_drawn_wins_over_a_matching_row(box):
    box.drawn(("a3", STAMP))
    assert held_box(box, {"ts": T0 + 6, "text": "they looked"})["state"] == "drawn"


def test_a_row_far_in_time_stays_answered(box):
    assert held_box(box, {"ts": T0 + 6 + 301, "text": "they looked"}) == ANSWERED
    assert held_box(box, {"ts": T0 + 6 - 301, "text": "they looked"}) == ANSWERED


def test_a_row_with_other_text_stays_answered(box):
    assert held_box(box, {"ts": T0 + 6, "text": "something else entirely"}) == ANSWERED


def test_an_absent_empty_or_malformed_hold_file_is_nothing_held(box):
    assert held_box(box, raw="") == ANSWERED
    assert held_box(box, raw='not json\n[1]\n{"ts": "x", "text": "they looked"}\n{"text": "they looked"}\n') == ANSWERED
    (box.hold / f"{TID}.jsonl").unlink()
    assert box.states(A)[A] == ANSWERED


def test_a_good_row_after_a_malformed_line_still_holds(box):
    assert held_box(box, raw="garbage\n" + json.dumps({"ts": T0 + 6, "text": "they looked"}) + "\n") == HELD


def test_a_hold_file_of_another_conversation_is_ignored(box):
    assert held_box(box, {"ts": T0 + 6, "text": "they looked"}, conv="99999999-2222-4333-8444-555555555555") == ANSWERED


def test_the_text_form_prints_held(box):
    box.transcript(conversation(*answered()))
    box.held({"ts": T0 + 6, "text": "they looked"})
    assert box.run("--session", "chat-a", A) == (0, f"{A} held\n", "")


# ---------- the shapes real transcripts have (made-up names and ids; the structure is copied from a real session) ----------

def real_sent(ident, sec, *mids, uuid="rr"):
    """The Portal's result as the CLI writes it: a list with one text block holding JSON whose string carries a literal backslash and `n` (not a newline) right before `message id`."""
    body = "".join(f"delivered to 'p'\\\\nmessage id {m} (a reply to it passes reply_to)" for m in mids)
    text = '{\n  "a": "{\\"result\\":\\"' + body + '\\"}"\n}'
    return {"type": "user", "uuid": uuid, "timestamp": sent("x", sec)["timestamp"], "isSidechain": False,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": ident, "content": [{"type": "text", "text": text}]}]}}


def real_sent_str(ident, sec, mid, uuid="rs"):
    """The same result as a plain string with a real newline (a result of the plain message tool)."""
    d = real_sent(ident, sec, mid, uuid=uuid)
    d["message"]["content"][0]["content"] = f"delivered to 'p'\nmessage id {mid} (a reply to it passes reply_to)"
    return d


def real_peer(uuid, sec, header_tail, body="looked"):
    """A peer line as the CLI writes it: a lead line, a `from:` line, then the `[stackshot message]` header."""
    return user(uuid, sec, f"Another Claude session sent a message:\nfrom: p\n[stackshot message] from p · 2026-12-07 10:00 KST{header_tail}\n{body}", origin="peer", isMeta=True)


def real_conversation(*after_ask, mids=(A,), sender=real_sent):
    return [user("h", 0, "ask the peer"), assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
            sender("toolu_M", 2, *mids), assistant("a2", 3, say("asked")), *after_ask]


def test_real_shapes_reach_drawn(box):
    box.transcript(real_conversation(real_peer("p", 5, f" · id m-99887766 · re {A}"), assistant("a3", 6, say("they looked"))))
    assert box.states(A, B)[A]["state"] == "answered"
    box.drawn(("a3", STAMP))
    assert box.states(A, B) == {A: {"state": "drawn", "reply": "a3", "drawn_at": "2026-12-09T16:50:03+04:00"}, B: {"state": "unknown", "reply": None, "drawn_at": None}}


def test_real_result_and_old_peer_header_waiting_then_answered(box):
    box.transcript(real_conversation())
    assert box.states(A)[A]["state"] == "waiting"
    box.transcript(real_conversation(peer("p", 5, f" · id m-99887766 · re {A}")))
    assert box.states(A)[A]["state"] == "answered"


def test_a_string_result_with_a_real_newline_still_pairs(box):
    box.transcript(real_conversation(real_peer("p", 5, f" · id m-99887766 · re {A}"), assistant("a3", 6, say("done")), sender=lambda i, s, m, **k: real_sent_str(i, s, m)))
    box.drawn(("a3", STAMP))
    assert box.states(A)[A]["state"] == "drawn"


def test_a_body_line_that_says_re_is_no_reply_header(box):
    box.transcript(real_conversation(user("p", 5, f"Another Claude session sent a message:\nfrom: p\n[stackshot message] from p · id m-99887766\nsee x · re {A}", origin="peer", isMeta=True)))
    assert box.states(A)[A]["state"] == "waiting"


def test_an_id_sent_twice_pairs_with_the_first_send_and_the_first_reply(box):
    box.transcript([user("h", 0, "ask"), assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"), real_sent("toolu_M", 2, A),
                    assistant("a2", 3, use("toolu_N", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"), real_sent("toolu_N", 4, A, uuid="rr2"),
                    real_peer("p", 5, f" · id m-99887766 · re {A}"), assistant("a3", 6, say("first")), real_peer("q", 8, f" · id m-99887755 · re {A}"), assistant("a4", 9, say("second"))])
    box.drawn(("a3", STAMP))
    assert box.states(A)[A] == {"state": "drawn", "reply": "a3", "drawn_at": "2026-12-09T16:50:03+04:00"}


def test_a_send_older_than_the_window_reads_unknown_and_says_how_far_the_read_went(box, monkeypatch):
    from sala_web import chatturns as CT
    filler = [assistant(f"f{i}", 10 + i, say("x" * 200)) for i in range(60)]
    box.transcript(real_conversation(*filler))
    monkeypatch.setattr(CT, "WINDOW_FIRST", 4000)
    monkeypatch.setattr(CT, "WINDOW_CAP", 4000)
    rc, out, err = box.run("--session", "chat-a", A)
    assert rc == 0 and out == f"{A} unknown\n"
    assert err.startswith("sala chat delivered: only the last part of the transcript is read (back to 2026-") and "reads unknown" in err
    monkeypatch.undo()
    rc, out, err = box.run("--session", "chat-a", A)
    assert (out, err) == (f"{A} waiting\n", "")


# ── the request ledger: a reply drawn in the owner's chat passes with no `re` header and no line in the drawn log ──────────────────────────────

NOW_MS = int((T0 + 600) * 1000)


@pytest.fixture
def clock(monkeypatch):
    import time
    monkeypatch.setattr(time, "time", lambda: NOW_MS / 1000)


def ledger(box, *evs):
    from sala_web import chatledger as LG
    LG.append(box.root, [LG.event(k, i, int(ts * 1000), **extra) for k, i, ts, extra in evs])


def opened(at=T0, ident="p:h"):
    return ("open", ident, at, {"src": "terminal", "session": "chat-a"})


def test_a_native_reply_the_ledger_closed_as_rendered_passes_without_an_re_header(box, clock):
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))))
    ledger(box, opened(), ("close", "p:h", T0 + 8, {"why": "rendered", "by": "d:a3"}))
    assert box.states(A) == {A: {"state": "drawn", "reply": "a3", "drawn_at": "2026-12-07T05:00:08+04:00"}}


def test_a_request_only_superseded_is_not_delivered(box, clock):
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))))
    ledger(box, opened(), ("close", "p:h", T0 + 8, {"why": "superseded_by_later_turn", "by": "d:a3"}))
    assert box.states(A) == {A: {"state": "answered", "reply": "a3", "drawn_at": None}}


def test_an_open_row_and_a_row_closed_by_a_click_are_not_delivered(box, clock):
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))))
    ledger(box, opened())
    assert box.states(A)[A]["state"] == "answered"
    ledger(box, ("close", "p:h", T0 + 8, {"why": "click"}))
    assert box.states(A)[A]["state"] == "answered"


def test_a_draw_before_the_peers_answer_is_not_the_answer(box, clock):
    box.transcript(conversation(native_answer(sec=20), assistant("a3", 21, say("they looked"))))
    ledger(box, opened(), ("close", "p:h", T0 + 4, {"why": "rendered", "by": "d:a2"}))
    assert box.states(A)[A]["state"] == "answered"


def test_a_reply_with_the_re_header_still_passes(box, clock):
    box.transcript(conversation(*answered()))
    box.drawn(("a3", STAMP))
    assert box.states(A)[A]["state"] == "drawn"
    ledger(box, opened(), ("close", "p:h", T0 + 8, {"why": "rendered", "by": "d:a3"}))
    assert box.states(A)[A]["state"] == "drawn"


def test_an_unknown_id_and_an_unanswered_one_do_not_pass_whatever_the_ledger_holds(box, clock):
    box.transcript(conversation())
    ledger(box, opened(), ("close", "p:h", T0 + 8, {"why": "rendered", "by": "d:a2"}))
    assert box.states("m-ffffffff", A) == {"m-ffffffff": {"state": "unknown", "reply": None, "drawn_at": None}, A: {"state": "waiting", "reply": None, "drawn_at": None}}


def test_the_row_a_web_message_took_over_counts_by_its_alias(box, clock):
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))))
    ledger(box, ("open", "o:web1", T0 - 5, {"src": "web", "session": "chat-a"}), ("open", "p:h", T0, {"session": "chat-a", "alias": "o:web1"}),
           ("close", "o:web1", T0 + 8, {"why": "rendered", "by": "d:a3"}))
    assert box.states(A)[A]["state"] == "drawn"


def test_a_later_unrelated_reply_closing_the_request_is_not_the_digest_reply(box, clock):
    """The owner's request can stay open across turns: a reply of a later turn that closes it `rendered` says nothing about the digest reply."""
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))) + [user("h2", 20, "something else"), assistant("a9", 21, say("unrelated"))])
    ledger(box, opened(), ("close", "p:h", T0 + 25, {"why": "rendered", "by": "d:a9"}))
    assert box.states(A) == {A: {"state": "answered", "reply": "a3", "drawn_at": None}}


def test_a_rendered_close_with_no_delivery_named_is_not_delivered(box, clock):
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))))
    ledger(box, opened(), ("close", "p:h", T0 + 8, {"why": "rendered"}))
    assert box.states(A)[A] == {"state": "answered", "reply": "a3", "drawn_at": None}


def test_a_missing_ledger_leaves_the_old_answer(box, clock):
    box.transcript(conversation(native_answer(), assistant("a3", 6, say("they looked"))))
    assert not (box.root / "chat-record").exists()
    assert box.states(A)[A] == {"state": "answered", "reply": "a3", "drawn_at": None}
    assert not (box.root / "chat-record").exists()
