"""A reply the panel lists as written and not drawn, but that lies behind the thread's newest page (`chatthread._pins`, `stripsource.owed`, `chatcausal.drawable`,
POST /api/chat/press), on made-up transcripts under tmp_path.

The case: the owner's turn launched an agent; its notice started a turn the owner did not start; the reply of that turn opens with the owner's mark, so the chat
draws it at once (rule 2), whatever the gate; it was written while no page was open, and the transcript went on for more turns than the newest page holds. Nothing
ever reported it drawn, so the panel kept an answer-ready row, and the press said "not held" (a reply the mark draws is never in the held queue).

Such a reply is delivered only while it waits. Once the owner has typed after it AND a newer reply was drawn, the conversation has passed it: no row, never
appended at the bottom, a press is a 404, and it stays in its own place in history.

Held here:
  - the row is answer-ready for that reply, the held queue does not hold it, the chat draws it by the rule (`drawable`), and the newest page does not reach it;
  - the newest page puts it at the bottom, once, as the reply's own words (mark and label off), flagged `pinned`, and an older page read by its cursor does not hold it;
  - the page reports it drawn: the row is gone at once and the page is no longer sent the reply (the panel's own rule, here for a reply outside the page);
  - a press on that row is a 200 and not "not held", at the oldest row; a uuid that is neither held nor drawable is still a truthful 404;
  - a reply the page holds in place is not pinned, a pressed one is moved to the bottom, one younger than PIN_AGE is left to its Stop-hook wait, and a reply the
    chat does not draw (a digest still held, a reply no row names) is never pinned;
  - nothing is added to the transcript, and the reply kept for a session does not leak to another.

All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import CWD, NAME, SID as SERVED_SID
from sala_web import chatcausal as CC
from sala_web import chatthread as CTH
from sala_web import stripsource as SSRC
from sala_web import transcript as TR
from test_chat_causal import ASK, OTHER, OWNER, World, task
from test_chat_press import call, shifted
from test_strip_facts import T0, assistant, say, use, user, write

BODY = "The slow test is test_cache; I fixed its fixture."
MARKED = f"[for {OWNER}] urgent: the nightly build is fixed again\n[pre-answer] {BODY}"


def far_reply(marked: str = MARKED, asked: bool = False):
    """His ask launches an agent; the agent's notice starts a turn whose reply opens with his mark; then three more turns, each with a reply the mark draws.
    He types none of them, unless `asked`: then each is a question of his and its answer."""
    first = [user("h1", 0, ASK),
             assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
             assistant("a2", 2, say("I handed that to an agent.")),
             task("n1", 10), assistant("r1", 11, say(marked))]
    if asked:
        return first + [user("h2", 20, OTHER), assistant("a3", 21, say("Lima.")),
                        user("h3", 30, "and Chile?"), assistant("a4", 31, say("Santiago.")),
                        user("h4", 40, "and Peru's neighbour to the north?"), assistant("a5", 41, say("Ecuador."))]
    news = f"[for {OWNER}] urgent: a job ended\n"
    return first + [task("n2", 20, "toolu_X"), assistant("a3", 21, say(news + "The backup ran.")),
                    task("n3", 30, "toolu_Y"), assistant("a4", 31, say(news + "The export ran.")),
                    task("n4", 40, "toolu_Z"), assistant("a5", 41, say(news + "The mirror ran."))]


class P(World):
    """The chat's world, read as the route reads it: a newest page of `n` messages, with the state directory."""

    def page(self, n=2, cache=None):
        return CTH.answer(name=NAME, sess=self.sess, projects_dir=self.projects, owner=OWNER, n=n, before=None, around=None, after=None, host="h",
                          cache={} if cache is None else cache, state_dir=self.state)

    def uuids(self, n=2):
        return [m["uuid"] for m in self.page(n)["messages"]]


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setattr(CTH, "_now", lambda: T0 + 3000)      # the made-up transcript is old: every reply has passed its Stop-hook wait
    for c in (CC._MEMO, CC._FACTS, CC._PRESSED, CTH._PINNED, CTH._MISSED):
        c.clear()
    yield P(tmp_path)
    for c in (CC._MEMO, CC._FACTS, CC._PRESSED, CTH._PINNED, CTH._MISSED):
        c.clear()


def far(w):
    w.lines(*far_reply())
    w.draw("a5", 50)         # a newer reply is drawn, so the gate is closed; he has typed nothing since r1, so r1 is still waiting
    return w


# ---------- the cause ----------

def test_the_panel_lists_a_marked_reply_as_ready_that_the_held_queue_does_not_hold(w):
    far(w)
    [row] = w.rows(60)
    assert (row["state"], row["answer"]) == ("answer-ready", "r1") and row["reply_head"].startswith(f"[for {OWNER}] urgent:")
    assert CC.held(w.path, OWNER, w.state) == []                       # the mark draws it at once: no gate holds it, so a press found nothing to press
    assert "r1" in CC.drawable(w.path, OWNER, w.state)
    assert SSRC.owed(w.sess, w.projects, w.state, T0 + 60, {}) == {"r1"}
    assert BODY in w.texts()                                           # a read of the whole thread draws it, in its place
    msgs = CTH.read_tail_page(w.path, w.sess.session_id, OWNER, 2, True, CC.draw(w.path, OWNER, now=T0 + 3000))[0]
    assert [m["uuid"] for m in msgs] == ["a4", "a5"]                    # the newest page of two messages does not reach it (nothing pins it in this read)


# ---------- a reply later turns have passed is settled ----------

def settled(w):
    return (w.rows(60), SSRC.owed(w.sess, w.projects, w.state, T0 + 60, {}))


@pytest.mark.parametrize("marked", [MARKED, "The slow test is test_cache."], ids=["marked", "released"])
def test_a_reply_he_has_typed_past_with_newer_replies_drawn_is_never_appended_at_the_bottom(w, marked):
    w.lines(*far_reply(marked, asked=True))
    w.draw("a5", 50)         # he asked three more things after it, and the screen drew a newer answer
    assert settled(w) == ([], frozenset())
    assert w.uuids(2) == ["h4", "a5"]
    assert w.uuids(50) == ["h1", "a2", "r1", "h2", "a3", "h3", "a4", "h4", "a5"]       # it stays in its own place in history


def test_a_reply_he_typed_past_with_nothing_newer_drawn_is_still_delivered(w):
    w.lines(*far_reply("The slow test is test_cache.", asked=True))    # a digest the gate held, released by h2
    w.draw("a2", 3)                                                     # the screen has drawn nothing written after it
    assert SSRC.owed(w.sess, w.projects, w.state, T0 + 60, {}) == {"r1"}
    assert CC.held(w.path, OWNER, w.state) == [] and w.uuids(2) == ["h4", "a5", "r1"]


# ---------- what the newest page does ----------

def test_the_newest_page_puts_the_undrawn_reply_at_the_bottom_once(w):
    far(w)
    msgs = w.page(2)["messages"]
    assert [m["uuid"] for m in msgs] == ["a4", "a5", "r1"]
    pin = msgs[-1]
    assert pin["pinned"] is True and pin["role"] == "assistant" and pin["ts"].startswith("2026-12-07T01:00:11")
    assert [b["text"] for b in pin["blocks"]] == [BODY]               # the mark, its urgent line and the label are never drawn
    assert not any(m.get("pinned") for m in msgs[:-1])
    assert [m["uuid"] for m in w.page(50)["messages"]].count("r1") == 1      # a page that holds it in place does not draw it twice


def test_an_older_page_does_not_hold_the_pin_and_the_transcript_is_not_touched(w):
    far(w)
    before = w.path.read_bytes()
    doc = w.page(2)
    older = CTH.answer(name=NAME, sess=w.sess, projects_dir=w.projects, owner=OWNER, n=2, before=doc["before"], around=None, after=None, host="h", cache={}, state_dir=w.state)
    assert not any(m.get("pinned") for m in older["messages"])
    assert w.path.read_bytes() == before


def test_the_page_reports_it_drawn_the_row_is_gone_at_once_and_the_pin_ends(w):
    far(w)
    assert [r["state"] for r in w.rows(60)] == ["answer-ready"]
    w.draw("r1", 61)
    assert w.rows(62) == []                                            # not at the day's aging: the report ends the row
    assert w.uuids(2) == ["a4", "a5"]                                  # and the page is no longer sent the reply


def test_a_reply_the_page_holds_in_place_is_not_moved_but_a_pressed_one_is(w):
    far(w)
    assert w.uuids(50) == ["h1", "a2", "r1", "a3", "a4", "a5"]
    CC.press(w.state, ["r1"])
    assert w.uuids(50) == ["h1", "a2", "a3", "a4", "a5", "r1"]       # the press said: at the bottom
    assert w.page(50)["messages"][-1]["pinned"] is True


def test_a_reply_younger_than_the_hook_wait_is_left_alone(w, monkeypatch):
    far(w)
    monkeypatch.setattr(CTH, "_now", lambda: T0 + 11 + CTH.PIN_AGE - 1)
    assert w.uuids(2) == ["a4", "a5"]
    monkeypatch.setattr(CTH, "_now", lambda: T0 + 11 + CTH.PIN_AGE + 1)
    assert w.uuids(2) == ["a4", "a5", "r1"]


def test_a_held_digest_and_a_reply_no_row_names_are_never_pinned(w):
    w.lines(*far_reply("The slow test is test_cache.", asked=True), user("h5", 45, "one more"), assistant("a6", 46, say("Quito.")))
    w.draw("a2", 3)
    CC._MEMO.clear()
    assert w.uuids(2) == ["h5", "a6", "r1"]                           # released by h2: drawable, so pinned
    # a transcript whose reply is held (written after his last message, the last drawn one an answer) is not drawable until his next message
    w.lines(*far_reply("The slow test is test_cache.", asked=True)[:-2], assistant("a5", 41, say("Ecuador.")), task("n2", 45, "toolu_Z"), assistant("rz", 46, say("Nobody launched that.")))
    w.draw("a5", 50)
    CC._MEMO.clear()
    CC._FACTS.clear()
    CTH._PINNED.clear()
    CTH._MISSED.clear()
    assert "rz" not in w.uuids(2)


def test_no_state_directory_pins_nothing(w):
    far(w)
    doc = CTH.answer(name=NAME, sess=w.sess, projects_dir=w.projects, owner=OWNER, n=2, before=None, around=None, after=None, host="h", cache={})
    assert [m["uuid"] for m in doc["messages"]] == ["a4", "a5"]


def test_a_reply_not_found_is_not_looked_for_again_for_a_while_and_never_for_good(w, monkeypatch):
    far(w)
    looks = []
    real = CTH._lines_back
    monkeypatch.setattr(CTH, "_lines_back", lambda *a, **k: (looks.append(1), real(*a, **k))[1])
    assert CTH._reply_message(w.path, "sid", OWNER, "late-reply") is None and len(looks) == 1
    assert CTH._reply_message(w.path, "sid", OWNER, "late-reply") is None and len(looks) == 1       # within PIN_MISS: no second look back
    assert (str(w.path), "late-reply") not in CTH._PINNED                                              # a miss is not kept as a reply
    w.lines(*far_reply(), assistant("late-reply", 45, say(f"[for {OWNER}] urgent: the deploy is back\n[pre-answer] {BODY}")))
    monkeypatch.setattr(CTH, "_now", lambda: T0 + 3000 + CTH.PIN_MISS + 1)
    m = CTH._reply_message(w.path, "sid", OWNER, "late-reply")                                        # it reached the file: found once PIN_MISS has passed
    assert m is not None and m["pinned"] is True and len(looks) == 2
    assert CTH._reply_message(w.path, "sid", OWNER, "late-reply") is m and len(looks) == 2            # a found reply is kept by uuid


# ---------- the press ----------

@pytest.fixture
def live(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    for c in (CC._MEMO, CC._FACTS, CC._PRESSED, CTH._PINNED, CTH._MISSED):
        c.clear()
    path = served["settings"].claude_dir / "projects" / TR.project_slug(CWD) / f"{SERVED_SID}.jsonl"

    def put(lines, drawn=()):
        write(path, shifted(lines, time.time() - 600))
        if drawn:
            call(served["url"] + "/api/chat/rendered", {"items": [{"id": u, "kind": "assistant", "text": "x"} for u in drawn]})
    served["put"], served["path"] = put, path
    yield served
    for c in (CC._MEMO, CC._FACTS, CC._PRESSED, CTH._PINNED, CTH._MISSED):
        c.clear()


def thread(live, n=2):
    return call(live["url"] + f"/api/chat/thread?replies=1&n={n}", method="GET")[1]["messages"]


def motion(live):
    return call(live["url"] + "/api/chat", method="GET")[1]["motion"]


def test_a_press_on_the_row_of_a_reply_the_page_cannot_reach_is_a_200_and_the_reply_is_at_the_bottom(live):
    live["put"](far_reply(), drawn=["a5"])
    assert [(r["state"], r["answer"]) for r in motion(live)] == [("answer-ready", "r1")]
    before = live["path"].read_bytes()
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "r1"})
    assert (code, doc["ok"], doc["pressed"]) == (200, True, "r1")      # it was a 404 "not held" before
    assert [m["uuid"] for m in thread(live)] == ["a4", "a5", "r1"] and thread(live)[-1]["pinned"] is True
    assert live["path"].read_bytes() == before                         # the session was sent nothing
    assert [r["state"] for r in motion(live)] == ["answer-ready"]      # a press is not a delivery
    call(live["url"] + "/api/chat/rendered", {"items": [{"id": "r1", "kind": "assistant", "text": "x"}]})
    assert motion(live) == []                                          # the page drew it and said so: the row is gone at once
    assert [m["uuid"] for m in thread(live)] == ["a4", "a5"]
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "r1"})
    assert code == 200 and doc.get("again") is True


def test_a_uuid_that_is_neither_held_nor_drawable_is_still_a_404(live):
    live["put"](far_reply(), drawn=["a5"])
    for uuid in ("a3", "n1", "no-such-reply", "h1"):
        code, doc = call(live["url"] + "/api/chat/press", {"uuid": uuid})
        assert (code, doc["ok"]) == (404, False), uuid
    assert not (live["settings"].sala_state_dir / CC.PRESS_FILE).exists()


def test_a_press_on_a_reply_he_has_typed_past_is_a_404_and_nothing_moves(live):
    live["put"](far_reply(asked=True), drawn=["a5"])
    assert motion(live) == []
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "r1"})
    assert (code, doc["ok"]) == (404, False)
    assert [m["uuid"] for m in thread(live)] == ["h4", "a5"]


def test_a_digest_still_held_is_not_pressed_by_the_new_path(live):
    from test_chat_press import two_rows_held
    live["put"](two_rows_held(), drawn=["a3"])
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "rB2"})
    assert code == 409 and doc["oldest"] == "rA2"                      # held replies keep their one-at-a-time queue
    assert json.dumps(thread(live, 50)).count("The second ask is finished.") == 0
