"""A tap on a "Reply ready" row sends the session a new turn (POST /api/outbox/<name> with `reply` {text, at, ready}), against the made-up pane of
test_outbox_send: no tmux, no browser.

The session finished the work and wrote no answer ahead; the owner's tap sends a turn (English words for the model, no Hangul; the chat never draws it) and the session answers about the line then. What a wrong
answer costs: a row that leaves the list with no turn read (a cancel, a refused send, a failed one), a row that stays after the session read the
turn (the owner taps again and asks twice), a tap that sends words the session cannot place (no line named), or the old reveal still there. Held here:

- the turn is typed as the page made it (the line named in its header), kept and queued like any message, and the line stays on the list, drawn
  "tapped", while the turn waits; once the transcript shows the session read it the line is gone, and no other line is touched;
- the page asking twice (the same cid, or another tap on the same row while the turn waits) sends one turn;
- a cancel before the session reads it brings the row back as it was, and a failed send never removes the line;
- a refused tap (the text is not the turn naming the line, a `ready` that is no time, a command, another session) queues and removes nothing;
- the turn queues behind a busy session, and an edit of it is not offered by the page (its words are fixed);
- the page words the turn as the server checks it (static/waiting.js readyTapText, under node when it is there);
- the old reveal is gone: no POST /api/chat/released, no released.py, and no `released` or `jump` on a ready row.

All names are invented."""

from __future__ import annotations

import json
import subprocess
import threading
import time

import pytest

from sala_web import app as AP
from sala_web import chatpage as CP
from sala_web import motion as MO
from sala_web import outbox as OB
from test_addresses import NODE, needs_node
from test_chat_motion_done import write_motion
from test_outbox_send import NAME, SID, append, env, iso, transcript, until, user_line  # noqa: F401  (env: a fixture)

LINE = "research on the cache"
READY = 150
ROWS = [{"text": LINE, "at": 100, "ready": READY}, {"text": "another topic", "at": 101, "ready": READY + 1}, {"text": "still working", "at": 102}]
TAP = {"text": LINE, "at": 100, "ready": READY}
HINT = "The owner tapped this ready row. Answer now about this line from live reads, not from memory of what was written earlier: start by naming the line in a few words, and give every time relative to now."
TURN = f"[ready-tap] 09:05 KST ready · {LINE}\n{HINT}"
# the shape an older page sent (a Korean ready word and question, one English sentence): a turn already in flight still names its line
OLD_ASK = "\uc544\uae4c \uadf8\uac74 \uc5b4\ub5bb\uac8c \ub410\uc5b4?"
OLD_HINT = "Answer now from live state, with every time relative to now."
OLD_TURN = f"[ready-tap] 09:05 KST \uc900\ube44\ub428 · {LINE}\n{OLD_ASK}\n{OLD_HINT}"


@pytest.fixture(autouse=True)
def lines(tmp_path, monkeypatch):
    """The chat session is the fake pane's, its motion file is ROWS under a state folder of the test's own; returns a reader of the file."""
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(tmp_path / "sala"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    folder = tmp_path / "sala" / "motion"
    write_motion(folder, NAME, ROWS)
    return lambda: json.loads((folder / f"{NAME}.json").read_text())["lines"]


def without_tapped() -> list[dict]:
    return [r for r in ROWS if r["text"] != LINE]


def rows(env) -> dict:
    return {r["text"]: r for r in env.client.get("/api/chat").json()["motion"]}


def test_a_tap_types_the_turn_as_the_page_made_it_and_the_line_leaves_once_the_session_read_it(env, lines):
    r = env.post(TURN, reply=TAP, cid="c1")
    assert r.status_code == 200, r.text
    m = r.json()["message"]
    assert (m["state"], m["text"], m["own"], m["reply"]) == ("queued", TURN, TURN, TAP), "no 'In reply to' head: the turn names the line itself"
    assert env.pane.submitted == [TURN]
    assert lines() == ROWS, "the line stays on the list until the session has read the turn"
    assert rows(env)[LINE]["tapped"] is True and "tapped" not in rows(env)["another topic"], "drawn 'Waiting', and no other row"
    append(transcript(env), [user_line(TURN, m["sentAt"] + 400, "00000000-0000-4000-8000-000000000001")])
    assert until(lambda: env.states() == [(TURN, "delivered", None)]), env.states()
    assert until(lambda: lines() == without_tapped()), lines()
    assert LINE not in rows(env) and set(rows(env)) == {"another topic", "still working"}


def test_a_turn_of_the_older_shape_still_names_its_line_is_typed_in_the_current_shape_and_the_line_leaves_once_it_is_read(env, lines):
    r = env.post(OLD_TURN, reply=TAP, cid="c1")
    assert r.status_code == 200, r.text
    m = r.json()["message"]
    assert (m["state"], m["text"], m["reply"]) == ("queued", TURN, TAP) and env.pane.submitted == [TURN], "the session gets the current turn, never the old Korean question"
    assert rows(env)[LINE]["tapped"] is True
    append(transcript(env), [user_line(TURN, m["sentAt"] + 400, "00000000-0000-4000-8000-000000000003")])
    assert until(lambda: env.states() == [(TURN, "delivered", None)]), env.states()
    assert until(lambda: lines() == without_tapped()), lines()


def test_the_page_asking_twice_or_a_second_tap_while_the_turn_waits_sends_one_turn(env, lines):
    first = env.post(TURN, reply=TAP, cid="c1").json()["message"]
    again = env.post(TURN, reply=TAP, cid="c1").json()["message"]
    second_tap = env.post(TURN, reply=TAP, cid="c2").json()["message"]       # another tab, another cid, the same row
    assert again["id"] == first["id"] == second_tap["id"] and env.pane.submitted == [TURN] and len(env.msgs()) == 1
    assert lines() == ROWS


def test_a_busy_session_queues_the_turn_and_a_cancel_brings_the_row_back_as_it_was(env, lines):
    env.pane.busy = True
    env.register("busy")
    m = env.post(TURN, reply=TAP).json()["message"]
    assert m["state"] == "queued" and rows(env)[LINE]["tapped"] is True and lines() == ROWS
    out = env.client.post(f"/api/outbox/{NAME}/{m['id']}/cancel", json={})
    assert out.status_code == 200 and out.json()["message"]["state"] == "withdrawn", out.text
    assert "tapped" not in rows(env)[LINE] and rows(env)[LINE]["ready"] == READY and lines() == ROWS
    again = env.post(TURN, reply=TAP).json()["message"]
    assert again["id"] != m["id"] and again["state"] == "queued" and rows(env)[LINE]["tapped"] is True, "a new tap after a cancel sends a new turn"


def test_a_held_turn_keeps_its_row_tapped_and_goes_in_with_the_dialog_gone(env, lines):
    env.pane.mode = "dialog"
    m = env.post(TURN, reply=TAP).json()["message"]
    assert (m["state"], m["reason"]) == ("held", "dialog") and env.pane.keys == [] and env.pane.submitted == []
    assert lines() == ROWS and rows(env)[LINE]["tapped"] is True
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == [TURN]), env.pane.submitted
    assert lines() == ROWS, "typed is not read: the line waits for the session's own transcript"


def test_a_turn_that_fails_never_removes_the_line_and_leaves_the_row_plain(env, lines):
    async def box_goes_away(_s, _pane, key):
        env.pane.mode = "blank"

    real = AP.T.send_edit_key
    env.monkeypatch.setattr(AP.T, "send_edit_key", box_goes_away)
    env.pane.draft = "half a thought"
    r = env.post(TURN, reply=TAP)
    assert r.status_code == 200 and r.json()["message"]["state"] == "failed", r.text
    assert lines() == ROWS and env.pane.submitted == [] and "tapped" not in rows(env)[LINE]
    env.monkeypatch.setattr(AP.T, "send_edit_key", real)
    env.pane.mode, env.pane.draft = "idle", ""
    assert env.post(TURN, reply=TAP).json()["message"]["state"] == "queued" and rows(env)[LINE]["tapped"] is True


def test_a_line_that_cannot_be_written_still_gets_the_turn_typed_and_the_row_leaves_the_list_all_the_same(env, lines, monkeypatch):
    def full(*_a):
        raise OSError("no space")

    monkeypatch.setattr(MO, "confirm", full)
    m = env.post(TURN, reply=TAP).json()["message"]
    append(transcript(env), [user_line(TURN, m["sentAt"] + 400, "00000000-0000-4000-8000-000000000002")])
    assert until(lambda: env.states() == [(TURN, "delivered", None)]), env.states()
    assert lines() == ROWS, "the file could not be written"
    assert LINE not in rows(env), "the page still leaves the row out: the session read the turn"


BAD = [
    ("a plain text", TAP),
    (TURN.replace(LINE, "another topic"), TAP),                                   # names a different line than the reference
    (TURN.replace(" ready · ", " finished · "), TAP),
    (TURN.replace(HINT, "how is it?"), TAP),
    ("[ready-tap] ready · " + LINE + "\n" + HINT, TAP),                              # no time
    (OLD_TURN.replace(OLD_ASK, "how is it?"), TAP), (OLD_TURN.rsplit("\n", 1)[0], TAP),   # an old turn with a wrong or missing tail
    (TURN + "\nextra line", TAP),
    (TURN, {**TAP, "ready": "150"}), (TURN, {**TAP, "ready": True}), (TURN, {**TAP, "ready": 0}), (TURN, {**TAP, "ready": -5}),
    (TURN, {**TAP, "ready": 10**12}), (TURN, {"text": LINE, "ready": READY}), (TURN, {**TAP, "text": "two  spaces"}),
    ("/status", TAP), ("!ls", TAP),
]


@pytest.mark.parametrize("text, reply", BAD)
def test_a_refused_tap_queues_nothing_and_removes_nothing(env, lines, text, reply):
    r = env.post(text, reply=reply)
    assert r.status_code == 400 and r.json()["ok"] is False, r.text
    assert lines() == ROWS and env.msgs() == [] and env.pane.submitted == [] and env.pane.keys == []


def _refused_as_not_a_ready_row(env, lines, line, reply, status=409):
    text = TURN.replace(LINE, line)
    r = env.post(text, reply=reply)
    assert r.status_code == status and r.json()["ok"] is False, r.text
    assert lines() == ROWS and env.msgs() == [] and env.pane.submitted == [] and env.pane.keys == [], "nothing typed, nothing removed"


def test_a_tap_on_a_line_that_is_not_on_the_list_types_nothing(env, lines):
    _refused_as_not_a_ready_row(env, lines, "made up line", {"text": "made up line", "at": 100, "ready": READY})
    _refused_as_not_a_ready_row(env, lines, LINE, {**TAP, "at": 999})                       # the line, but not set at that time


def test_a_tap_on_a_line_that_is_still_working_not_ready_types_nothing(env, lines):
    _refused_as_not_a_ready_row(env, lines, "still working", {"text": "still working", "at": 102, "ready": READY})


def test_a_tap_on_a_ready_value_that_does_not_match_types_nothing(env, lines):
    _refused_as_not_a_ready_row(env, lines, LINE, {**TAP, "ready": READY + 5})


def test_a_tap_on_a_line_already_done_or_removed_types_nothing(env, lines):
    folder = env.settings.state_dir.parent / "sala" / "motion"
    write_motion(folder, NAME, [{"text": LINE, "at": 100, "ready": READY, "done": 160}, *ROWS[1:]])
    done = lines()
    assert env.post(TURN, reply=TAP).status_code == 409
    write_motion(folder, NAME, ROWS[1:])
    assert env.post(TURN, reply=TAP).status_code == 409
    assert env.msgs() == [] and env.pane.submitted == [] and env.pane.keys == [] and done[0].get("done") == 160


def test_a_tap_on_a_derived_ready_row_that_is_no_longer_ready_types_nothing(env, lines):
    # a derived row has no stored line: with no final reply of the session to derive one from, nothing is a ready row but the stored ones
    _refused_as_not_a_ready_row(env, lines, "the session's last reply", {"text": "the session's last reply", "at": 120, "ready": READY})


def test_a_tap_of_another_session_than_the_chat_session_is_refused(env, lines, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "another-chat")
    r = env.post(TURN, reply=TAP)
    assert r.status_code == 400 and lines() == ROWS and env.msgs() == []


def test_a_turn_of_this_shape_without_the_reference_is_a_plain_message_and_removes_nothing(env, lines):
    m = env.post(TURN).json()["message"]
    assert "reply" not in m and m["text"] == TURN and lines() == ROWS and "tapped" not in rows(env)[LINE]
    append(transcript(env), [user_line(TURN, m["sentAt"] + 400, "00000000-0000-4000-8000-000000000003")])
    assert until(lambda: env.states() == [(TURN, "delivered", None)]) and lines() == ROWS and LINE in rows(env)


def test_a_done_lines_reply_is_unchanged_next_to_a_tap(env, lines):
    write_motion(env.settings.state_dir.parent / "sala" / "motion", NAME, [*ROWS, {"text": "finished", "at": 90, "done": 95}])
    r = env.post("thanks", reply={"text": "finished", "at": 90})
    assert r.status_code == 200 and r.json()["message"]["text"] == OB.reply_text("finished", "thanks")
    assert [x["text"] for x in lines()] == [x["text"] for x in ROWS], "only the done line left; the ready rows stay"
    assert "tapped" not in rows(env)[LINE]


def test_the_ready_row_carries_no_jump_and_no_released_time(env):
    row = rows(env)[LINE]
    assert row["ready"] == READY and "jump" not in row and "released" not in row


def test_the_old_reveal_is_gone(env):
    import importlib.util

    assert importlib.util.find_spec("sala_web.released") is None
    r = env.client.post("/api/chat/released", json={"session": NAME, "uuid": "u-1", "undo": False})
    assert r.status_code in (404, 405), r.text


@needs_node
def test_the_page_words_the_turn_as_the_server_checks_it():
    import subprocess

    from test_addresses import NODE as node

    script = f"""global.window = {{}}; global.document = {{ addEventListener() {{}} }};
      require({json.dumps(str(AP.STATIC / "waiting.js"))});
      const W = window.SalaWaiting;
      console.log(JSON.stringify([W.readyTapText({json.dumps(LINE)}, "09:05 KST"), W.readyTapText("a & <b> \\"c\\"", "Thu, Oct 22, 09:05 KST"),
        W.isReadyTap({{ reply: {{ ready: 5 }} }}), W.isReadyTap({{ reply: {{}} }}), W.isReadyTap({{}})]));"""
    r = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    first, second, tap, plain, none = json.loads(r.stdout)
    assert first == TURN and OB.ready_tap_line(first) == LINE
    assert OB.ready_tap_line(second) == 'a & <b> "c"'
    assert (tap, plain, none) == (True, False, False)


def test_the_server_reads_its_own_turn_back_and_nothing_else():
    assert OB.ready_tap_line(TURN) == LINE
    assert OB.ready_tap_line(f"[ready-tap] Sun, Nov 22, 15:10 KST ready · {LINE}\n{HINT}") == LINE, "a time with its date"
    assert OB.ready_tap_line(OLD_TURN) == LINE, "the older shape still names its line"
    for bad in ("", LINE, TURN + "\n", "x" + TURN, TURN.replace("[ready-tap]", "[ready tap]"), f"[ready-tap] {'x' * 41} ready · {LINE}\n{HINT}",
                TURN.rsplit("\n", 1)[0], TURN.replace(HINT, "Do something else."), TURN.replace("09:05 KST", "whenever"), TURN.replace("09:05 KST", "a · b 09:05 KST")):
        assert OB.ready_tap_line(bad) is None, bad


# ── a derived ready row (a reply no line marks) ────────────────────────────────────────────────────────────

def _derived_reply(env, reply: str) -> dict:
    """The session was asked, a background task finished, and the session answered: the strip shows a derived ready row for that reply."""
    now = int(time.time() * 1000)
    asst = lambda text, ms, uuid: {"type": "assistant", "uuid": uuid, "timestamp": iso(ms), "sessionId": SID,
                                   "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}
    note = {"type": "user", "uuid": "n-1", "timestamp": iso(now - 20000), "sessionId": SID, "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification>build finished</task-notification>"}}
    append(transcript(env), [{**user_line("Build it", now - 60000, "m-1"), "origin": {"kind": "human"}, "promptSource": "typed"},
                             asst("On it.", now - 50000, "r-1"), note, asst(reply, now - 10000, "r-2")])
    env.register("idle")
    row = next((m for m in env.client.get("/api/chat").json()["motion"] if m.get("derived") == "ready"), None)
    assert row is not None, "the fixture should make a derived ready row"
    return row


def _derived_tap(row: dict) -> tuple[str, dict]:
    return TURN.replace(LINE, row["text"]), {"text": row["text"], "at": row["at"], "ready": row["ready"]}


def test_a_tap_on_a_derived_ready_row_is_accepted_and_typed_once(env, lines):
    row = _derived_reply(env, "The build passed.")
    text, ref = _derived_tap(row)
    first = env.post(text, reply=ref, cid="c1")
    second = env.post(text, reply=ref, cid="c2")
    assert first.status_code == second.status_code == 200, (first.text, second.text)
    assert env.pane.submitted == [text] and len(env.msgs()) == 1 and first.json()["message"]["id"] == second.json()["message"]["id"]
    assert next(m for m in env.client.get("/api/chat").json()["motion"] if m.get("derived") == "ready")["tapped"] is True


def test_a_reply_with_control_characters_is_a_derived_row_that_can_be_tapped(env, lines):
    row = _derived_reply(env, "The build \x1b[31mpassed\x07 \x7f ok.")
    assert not any(ord(c) < 32 or 127 <= ord(c) < 160 for c in row["text"]), row["text"]
    text, ref = _derived_tap(row)
    r = env.post(text, reply=ref)
    assert r.status_code == 200, r.text
    assert env.pane.submitted == [text]


def test_two_taps_at_once_with_different_ids_on_one_row_send_one_turn(env, lines, monkeypatch):
    real = CP.assemble

    def slow(**kw):
        time.sleep(0.4)      # both requests are inside the row check together
        return real(**kw)

    monkeypatch.setattr(CP, "assemble", slow)
    out = []
    run = lambda cid: out.append(env.post(TURN, reply=TAP, cid=cid))
    ts = [threading.Thread(target=run, args=(c,)) for c in ("c1", "c2")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert [r.status_code for r in out] == [200, 200], [r.text for r in out]
    assert len(env.msgs()) == 1 and env.pane.submitted == [TURN] and out[0].json()["message"]["id"] == out[1].json()["message"]["id"]


def test_a_tap_turn_is_not_edited_whatever_its_state(env, lines):
    env.pane.mode = "dialog"
    m = env.post(TURN, reply=TAP).json()["message"]
    assert m["state"] == "held"
    write_motion(env.settings.state_dir.parent / "sala" / "motion", NAME, [{**ROWS[0], "done": 160}, *ROWS[1:]])
    edited = TURN.replace("09:05", "09:06")
    r = env.client.post(f"/api/outbox/{NAME}/{m['id']}/edit", json={"text": edited})
    assert r.status_code == 409 and r.json()["ok"] is False, r.text
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == [TURN]), env.pane.submitted
    assert edited not in env.pane.submitted and len(env.msgs()) == 1 and env.msgs()[0]["state"] != "withdrawn"


# ── the turn names its item with its board ─────────────────────────────────────────────────────────────────
HOME_TURN = TURN.replace(f"ready · {LINE}", f"ready · demo#2386 · {LINE}")
DEV_TURN = TURN.replace(f"ready · {LINE}", f"ready · demo-dev#s441 · {LINE}")
DEV_TURN_PLAIN = TURN.replace(f"ready · {LINE}", f"ready · demo-dev#71 · {LINE}")      # the dev board's number with no letter: the same digits as a home item


@pytest.mark.parametrize("turn, ref", [(HOME_TURN, "demo#2386"), (DEV_TURN, "demo-dev#s441"), (DEV_TURN_PLAIN, "demo-dev#71"), (TURN, None), (OLD_TURN, None)])
def test_the_server_reads_the_item_reference_and_the_line_of_every_shape(turn, ref):
    assert OB.ready_tap_line(turn) == LINE and OB.ready_tap_ref(turn) == ref
    assert OB.ready_tap_names(turn, LINE)


@pytest.mark.parametrize("turn", [HOME_TURN, DEV_TURN, DEV_TURN_PLAIN])
def test_a_tap_with_the_board_qualified_reference_is_typed_as_it_came_and_the_line_leaves(env, lines, turn):
    r = env.post(turn, reply=TAP, cid="c1")
    assert r.status_code == 200, r.text
    m = r.json()["message"]
    assert (m["state"], m["text"], m["reply"]) == ("queued", turn, TAP) and env.pane.submitted == [turn]
    append(transcript(env), [user_line(turn, m["sentAt"] + 400, "00000000-0000-4000-8000-000000000004")])
    assert until(lambda: env.states() == [(turn, "delivered", None)]), env.states()
    assert until(lambda: lines() == without_tapped()), lines()


@pytest.mark.parametrize("stored, named", [("demo-dev#s77", "demo-dev#s77"), ("s77", "s77"), ("demo-dev#77", "demo-dev#77"), ("77", "board" + "#77")])
def test_the_turn_of_a_row_names_the_board_of_its_item_whose_number_another_board_shares(stored, named):
    # the page names `item.ref || item.id` (app.js): a dev line's turn carries the dev reference, a bare number the home board's older `board` form
    item = CP.with_item({"text": LINE, "at": 1, "item": stored}, {}, "https://home.example.test/harbor")["item"]
    turn = TURN.replace(f"ready · {LINE}", f"ready · {item.get('ref') or item['id']} · {LINE}")
    assert OB.ready_tap_ref(turn) == named and OB.ready_tap_line(turn) == LINE


LOOKALIKES = [
    TURN.replace(f"ready · {LINE}", f"ready · 2386 · {LINE}"),                    # a bare number is no reference
    TURN.replace(f"ready · {LINE}", f"ready · demo# · {LINE}"),
    TURN.replace(f"ready · {LINE}", f"ready · demo#2386 {LINE}"),             # no separator
    TURN.replace(f"ready · {LINE}", f"ready · de mo#2386 · {LINE}"),
    HOME_TURN.replace(" ready ", " finished "), HOME_TURN + "\nextra line", HOME_TURN.replace(HINT, "how is it?"),
    HOME_TURN.replace("demo#2386", "demo#2386 · demo#2387"),            # two references
]


@pytest.mark.parametrize("turn", LOOKALIKES)
def test_a_lookalike_of_the_reference_turn_is_refused_and_nothing_is_typed(env, lines, turn):
    assert not OB.ready_tap_names(turn, LINE)      # a bare number or a doubled reference reads as part of the line, or none: never the row's line
    r = env.post(turn, reply=TAP)
    assert r.status_code == 400 and r.json()["ok"] is False, r.text
    assert lines() == ROWS and env.msgs() == [] and env.pane.submitted == [] and env.pane.keys == []


@needs_node
def test_the_page_words_the_turn_with_the_reference_as_the_server_reads_it():
    prog = f"""global.window = {{}}; global.document = {{ addEventListener() {{}} }};
      require({json.dumps(str(AP.STATIC / 'waiting.js'))});
      const W = window.SalaWaiting;
      console.log(JSON.stringify([W.readyTapText({json.dumps(LINE)}, "09:05 KST", "demo#2386"), W.readyTapText({json.dumps(LINE)}, "09:05 KST", "demo-dev#s441"), W.readyTapText({json.dumps(LINE)}, "09:05 KST", ""), W.readyTapText({json.dumps(LINE)}, "09:05 KST", "demo-dev#71")]));"""
    out = json.loads(subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert out == [HOME_TURN, DEV_TURN, TURN, DEV_TURN_PLAIN]
    assert [OB.ready_tap_ref(t) for t in out] == ["demo#2386", "demo-dev#s441", None, "demo-dev#71"]
