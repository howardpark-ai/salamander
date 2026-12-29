"""The outbox's routes and its sender, first part: a message to a pane that can take it, held ones, cleared text, cancel and edit of a held message.

The pane is a made-up screen (see helpers_outbox_send.py); no tmux, no browser.
"""
from __future__ import annotations
import json
import stat
import time
import pytest
from sala_web import outbox as OB
from sala_web import tmuxio as T
from helpers_outbox_send import NAME, cleared, env, until


def test_a_message_to_a_pane_that_can_take_it_is_typed_once_at_once_and_is_queued(env):
    r = env.post("hello there")
    assert r.status_code == 200, r.text
    m = r.json()["message"]
    assert m["state"] == "queued" and m["text"] == "hello there" and m["sentAt"] and m["attempts"] == 1
    assert env.pane.submitted == ["hello there"]
    time.sleep(0.5)
    assert env.pane.submitted == ["hello there"]                  # once, however many ticks went by
    assert [x["state"] for x in env.msgs()] == ["queued"]


def test_it_is_typed_while_a_turn_runs(env):
    env.register(status="busy")
    r = env.post("while you work")
    assert r.json()["message"]["state"] == "queued" and env.pane.submitted == ["while you work"]   # the CLI queues it: sending while busy stays allowed


def test_the_folder_is_private_and_the_file_whole(env):
    env.post("kept")
    d = env.settings.outbox_dir
    assert stat.S_IMODE(d.stat().st_mode) == 0o700
    (f,) = [p for p in d.iterdir()]
    assert f.name == f"{NAME}.json" and stat.S_IMODE(f.stat().st_mode) == 0o600
    assert json.loads(f.read_text())["messages"][0]["text"] == "kept"


def test_a_dialog_holds_the_message_and_it_goes_in_when_the_dialog_is_gone_in_order(env):
    env.pane.mode = "dialog"
    a = env.post("first thing").json()["message"]
    b = env.post("second thing").json()["message"]
    assert (a["state"], a["reason"]) == ("held", "dialog") and (b["state"], b["reason"]) == ("held", "ahead")
    time.sleep(0.6)
    assert env.pane.submitted == [] and env.pane.keys == []                          # nothing typed, nothing pressed
    env.pane.mode = "idle"
    assert until(lambda: len(env.pane.submitted) == 2)
    assert env.pane.submitted == ["first thing", "second thing"]
    assert until(lambda: [m["state"] for m in env.msgs()] == ["queued", "queued"])


def test_text_in_the_terminal_line_is_cleared_and_kept_in_the_log_and_the_message_goes_in(env):
    env.pane.draft = "half a thought"                                                   # never the owner's: he does not write in the terminal
    m = env.post("my message").json()["message"]
    assert m["state"] == "queued" and m["reason"] is None
    assert env.pane.submitted == ["my message"]                                          # not "half a thoughtmy message"
    assert env.pane.edits == ["C-u"] and env.pane.draft == ""
    (rec,) = cleared(env)
    assert rec["text"] == "half a thought" and rec["session"] == NAME and isinstance(rec["t"], int)
    f = env.settings.state_dir / OB.CLEARED_FILE
    assert stat.S_IMODE(f.stat().st_mode) == 0o600


def test_a_line_that_cannot_be_cleared_holds_the_message_and_types_nothing_into_it(env):
    env.pane.draft = "stuck text"
    env.pane.stuck = True
    m = env.post("after it").json()["message"]
    assert (m["state"], m["reason"], m["detail"]) == ("held", "draft", "stuck text")
    assert env.pane.submitted == [] and env.pane.draft == "stuck text"                   # nothing was typed into the line
    env.pane.stuck = False
    assert until(lambda: env.pane.submitted == ["after it"])


def test_the_dim_suggestion_in_the_empty_line_is_not_text_and_nothing_is_cleared(env):
    env.pane.mode = "suggest"                                                            # Claude Code's grey placeholder after the prompt
    m = env.post("plain send").json()["message"]
    assert m["state"] == "queued" and env.pane.edits == [] and cleared(env) == []
    assert env.pane.submitted == ["plain send"]


def test_two_messages_over_a_draft_clear_it_once_and_go_in_in_order(env):
    env.pane.draft = "leftover"
    env.post("one")
    env.post("two")
    assert env.pane.submitted == ["one", "two"] and [r["text"] for r in cleared(env)] == ["leftover"]


def pasted_entry(env, text):
    """A message whose paste landed in the pane and whose Enter did not (the state the sender leaves after a half-done send)."""
    env.pane.mode = "dialog"                       # nothing is sent while the entry is made
    e, _ = env.app.state.outbox.add(NAME, text, [])
    env.app.state.outbox.update(NAME, e["id"], pasted=True)
    return e


def test_a_pasted_message_the_enter_did_not_take_is_submitted_as_it_stands_and_never_pasted_again(env):
    pasted_entry(env, "pasted one")
    env.pane.draft = "pasted one"
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["pasted one"])       # not "pasted onepasted one"
    assert env.pane.edits == [] and cleared(env) == []                 # the box held exactly it: nothing was cleared
    assert until(lambda: env.states() == [("pasted one", "queued", None)])


@pytest.mark.parametrize("box", ["", "somebody else's text"], ids=["box-empty", "other-text"])
def test_a_pasted_message_whose_box_no_longer_holds_it_is_failed_not_sent_again(env, box):
    pasted_entry(env, "pasted one")
    env.pane.draft = box
    env.pane.mode = "idle"
    assert until(lambda: env.states() == [("pasted one", "failed", None)])
    assert env.pane.submitted == [] and env.pane.edits == [] and env.pane.draft == box


def test_no_input_box_holds_it(env):
    env.pane.mode = "blank"
    m = env.post("are you there").json()["message"]
    assert (m["state"], m["reason"]) == ("held", "noInput")
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["are you there"])


def test_an_option_number_or_esc_passes_at_once_while_a_message_is_held_and_is_not_kept(env):
    env.pane.mode = "dialog"
    env.post("a message that waits")
    r = env.post("2")
    assert r.status_code == 200 and r.json()["dialogAnswer"] == "2" and env.pane.keys == ["2"]
    r = env.post("esc")
    assert r.json()["dialogAnswer"] == "Escape" and env.pane.keys == ["2", "Escape"]
    assert [m["text"] for m in env.msgs()] == ["a message that waits"]                   # the answers are not in the list
    assert env.pane.submitted == []
    r = env.post("7")                                                                    # not an option of this dialog: held like any text
    assert r.json()["message"]["state"] == "held" and env.pane.keys == ["2", "Escape"]


def test_a_number_with_no_dialog_open_is_a_message(env):
    r = env.post("1")
    assert r.json()["message"]["state"] == "queued" and env.pane.submitted == ["1"] and env.pane.keys == []


def test_a_bang_command_is_never_held(env):
    env.pane.mode = "dialog"
    r = env.post("! rm -rf scratch")
    assert r.status_code == 400 and r.json()["bang"] is True and env.msgs() == []


def test_cancel_takes_a_held_message_back_and_it_is_not_sent_later(env):
    env.pane.mode = "dialog"
    a = env.post("not this one").json()["message"]
    b = env.post("this one").json()["message"]
    r = env.client.post(f"/api/outbox/{NAME}/{a['id']}/cancel")
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn" and r.json()["message"]["text"] == "not this one"
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["this one"])
    time.sleep(0.4)
    assert env.pane.submitted == ["this one"]
    assert env.states() == [("not this one", "withdrawn", None), ("this one", "queued", None)]
    assert b["id"] in [m["id"] for m in env.msgs()]


def test_cancel_of_a_message_typed_at_an_idle_pane_with_no_transcript_line_is_busy_and_changes_nothing(env):
    m = env.post("already in").json()["message"]
    r = env.client.post(f"/api/outbox/{NAME}/{m['id']}/cancel")
    assert r.status_code == 409 and r.json()["busy"] is True and "transcript" in r.json()["error"] and r.json()["state"] == "queued"
    assert env.states() == [("already in", "queued", None)] and env.pane.submitted == ["already in"] and env.pane.ups == 0
    assert env.client.post(f"/api/outbox/{NAME}/nope/cancel").status_code == 404


def test_edit_withdraws_the_old_message_and_the_new_one_joins_at_the_end(env):
    env.pane.mode = "dialog"
    a = env.post("A original").json()["message"]
    env.post("B")
    r = env.client.post(f"/api/outbox/{NAME}/{a['id']}/edit", json={"text": "A edited"})
    assert r.status_code == 200 and r.json()["withdrawn"] == a["id"] and r.json()["message"]["text"] == "A edited"
    assert env.states() == [("A original", "withdrawn", None), ("B", "held", "dialog"), ("A edited", "held", "ahead")]
    env.pane.mode = "idle"
    assert until(lambda: len(env.pane.submitted) == 2)
    assert env.pane.submitted == ["B", "A edited"]                                       # the edited one went to the end
    typed = env.client.post(f"/api/outbox/{NAME}/{r.json()['message']['id']}/edit", json={"text": "too late now"})
    assert typed.status_code == 409 and typed.json()["busy"] is True and typed.json()["state"] == "queued"
    assert env.pane.submitted == ["B", "A edited"] and env.pane.ups == 0 and "too late now" not in [m["text"] for m in env.msgs()]


def test_a_picture_under_a_long_session_title_is_held_while_no_box_shows_and_then_goes_in(env):
    """The box's top rule carries a long title with spaces: it read as no box, so a send with a file was held for good."""
    env.pane.title = "Invented title: tidy the orchard ledger and recount every basket before the autumn fair opens"
    env.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    name = "0123456789abcdef0123456789abcdef.png"
    (env.settings.uploads_dir / name).write_bytes(b"png")
    typed = T.paste

    async def paste(settings, pane_id, text):   # the pane turns a pasted picture path into a chip
        await typed(settings, pane_id, text.replace(str(env.settings.uploads_dir / name), "[Image #1]"))

    env.monkeypatch.setattr(T, "paste", paste)
    env.pane.mode = "blank"
    m = env.post("see this", uploads=[name]).json()["message"]
    assert (m["state"], m["reason"]) == ("held", "noInput")
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["[Image #1] see this"]), env.states()
