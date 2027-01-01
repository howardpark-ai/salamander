"""A new answer and the unread ones before it: `sala chat send` asks, for each, whether the new one takes its place or
stands beside it.

Held here: a send that leaves an unread answer unnamed is refused and stores nothing; what counts as unread; a message
the chat has shown is never altered and the one that replaces it opens with a line saying which it corrects; one not
shown yet is a draft the new one takes in (not counted, not listed, not drawn); a declaration counts only while the
declaring send is not withdrawn; the promises a draft kept go to the new one; one panel row per topic. Also what an
earlier version stored. The command runs as a child process on a temporary state folder; names and words are invented
and every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import re

import pytest

from sala_web import chatpage as CP
from sala_web import chatstore as CS
from sala_web import chatsuperseded as SUP
from sala_web import chatunread as CU
from sala_web import chatview as CV
from sala_web import deliveryqueue as DQ
from test_chat_send import NAME, SESS, _rm_tmp, at, box, lines, no_age_roll, ok, projects, send, sent      # noqa: F401 - fixtures
from test_chat_send_queue import LIVE, held_rows
from test_chat_thread import said
from test_chatturns import human

ASKED = [human("What happened?", 1)]


@pytest.fixture(autouse=True)
def _from_the_store(monkeypatch):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.delenv("SALA_WEB_STATE_DIR", raising=False)      # the read marker is the one under the test's own XDG_STATE_HOME


def marker(tmp_path, ms: int) -> None:
    """The owner has read the chat up to `ms`."""
    d = tmp_path / "xdg" / "sala-web"
    d.mkdir(parents=True, exist_ok=True)
    (d / "read-state.json").write_text(json.dumps({"sessions": {NAME: {"read": ms, "seen": 0}}}))


def answer(box, body, *args):
    return send(box, body, "--kind", "answer", *args)


def write(box, body, minute, kind="answer", **kw) -> str:
    return CS.write_send(box[0], NAME, body, send=kind, reason="writes fail" if kind == "urgent" else "", owner="Rowan", ts_ms=at(minute), **kw)[0]


def asked(box) -> None:
    CS.write_input(box[0], NAME, "What happened?", "hook-prompt", ts_ms=at(1))


def line(box, rid) -> dict:
    return next(r for r in lines(box) if r["id"] == rid)


def no(box, rid) -> int:
    return line(box, rid)["seq"]


def states(box) -> dict:
    return CS.send_states(CS.lines(box[0], NAME), SUP.released_at(box[0]))


def page(box, tmp_path) -> dict:
    return CV.answer(name=NAME, sess=SESS, projects_dir=projects(tmp_path, ASKED), owner="Rowan", n=100, before=None, after=None, host="", cache={},
                     state_dir=box[0])


def words(doc) -> list[str]:
    return [text for _, text in said(doc["messages"])]


def panel(box, tmp_path) -> list[dict]:
    return CP.panel(box[0], NAME, LIVE, projects(tmp_path, ASKED), "Rowan", at(30), {})


# ── the command ────────────────────────────────────────────────────────────────
def test_a_send_that_leaves_a_waiting_answer_unnamed_is_refused_and_stores_nothing(box):
    ok(answer(box, "First answer."))
    ok(answer(box, "Second answer."))      # it waits behind the first
    r = answer(box, "Third answer.")
    n = sent(box)[1]["seq"]
    assert r.returncode == 1 and r.stdout == ""
    assert "refused, nothing stored: 1 unread message is not named" in r.stderr and "--replaces" in r.stderr
    assert f"\n{n}  " in r.stderr and "waiting\n  | Second answer." in r.stderr and "First answer." not in r.stderr
    assert [x["body"] for x in sent(box)] == ["First answer.", "Second answer."]
    ok(answer(box, "Third answer.", "--other-topic", str(n)))
    third = sent(box)[2]
    assert not {"replaces", "same_topic", "merged", "corrects"} & third.keys()


def test_a_shown_answer_is_unread_until_the_read_marker_passes_it(box, tmp_path):
    ok(answer(box, "First answer."))
    marker(tmp_path, 1)
    r = answer(box, "Second answer.")
    assert r.returncode == 1 and "shown\n  | First answer." in r.stderr and len(sent(box)) == 1
    marker(tmp_path, sent(box)[0]["ts"])
    ok(answer(box, "Second answer."))


@pytest.mark.parametrize("args,why", [
    (["--replaces"], "needs a value"),
    (["--replaces", "x"], "takes message numbers"),
    (["--same-topic=4,"], "takes message numbers"),
    (["--replaces", "400"], "no sent message of this session has the number 400"),
    (["--replaces", "1", "--same-topic", "1"], "goes in one of"),
    (["--interim", "--replaces", "1"], "replaces nothing"),
])
def test_a_wrong_declaration_stores_nothing(box, args, why):
    r = answer(box, "Words.", *args)
    assert r.returncode == 2 and why in r.stderr and "usage: sala chat send" in r.stderr, r.stderr
    assert lines(box) == []


def test_the_refusal_shows_the_same_items_unread_answer_whole_and_lists_the_read_ones_on_it(box, tmp_path):
    ok(answer(box, "demo#12 was looked at yesterday."))
    marker(tmp_path, sent(box)[0]["ts"])
    ok(answer(box, "About demo#12. " + "word " * 100 + "END-OF-ITEM"))
    ok(answer(box, "About demo#34. " + "thing " * 100 + "END-OF-OTHER", "--other-topic", str(sent(box)[1]["seq"])))
    r = answer(box, "New word on demo#12.")
    assert r.returncode == 1 and "2 unread messages are not named" in r.stderr
    assert "END-OF-ITEM" in r.stderr and "END-OF-OTHER" not in r.stderr and "[cut]" in r.stderr
    assert r.stderr.index("About demo#12.") < r.stderr.index("About demo#34.")
    assert "Already read, on demo#12" in r.stderr and "demo#12 was looked at yesterday." in r.stderr


def test_an_answer_that_came_since_the_last_try_is_said_so(box):
    ok(answer(box, "First answer."))
    ok(answer(box, "Second answer."))
    second = str(sent(box)[1]["seq"])
    assert "new since your last try" not in answer(box, "My words.").stderr
    ok(answer(box, "Another answer.", "--same-topic", second))      # stored between the refusal and the second try
    r = answer(box, "My words.", "--replaces", second)
    assert r.returncode == 1 and "new since your last try, waiting\n  | Another answer." in r.stderr, r.stderr


def test_a_read_number_named_beside_is_left_out_and_the_send_goes_out(box, tmp_path):
    ok(answer(box, "First answer."))
    marker(tmp_path, sent(box)[0]["ts"])
    ok(answer(box, "Second answer.", "--soon"))      # drawn at once, so the marker can cover it
    marker(tmp_path, sent(box)[1]["ts"])
    ok(answer(box, "Third answer."))      # unread
    a, b, c = (str(r["seq"]) for r in sent(box))
    r = answer(box, "Fourth answer.", "--same-topic", f"{a},{c}", "--other-topic", b)
    ok(r)
    assert r.stdout.startswith("sent ")
    assert r.stderr == "sala chat send: 2 already read: leave them out\n", r.stderr
    assert sent(box)[3]["same_topic"] == [sent(box)[2]["id"]]


@pytest.mark.parametrize("read", [False, True], ids=["unread", "read"])
def test_replacing_a_shown_message_sends_a_new_one_that_says_what_it_corrects(box, tmp_path, read):
    ok(answer(box, "First answer.\nMore of it."))
    first = dict(sent(box)[0])
    if read:
        marker(tmp_path, first["ts"])
    r = answer(box, "Second answer.", "--replaces", str(first["seq"]))
    ok(r)
    new = sent(box)[1]
    line_, rest = new["body"].split("\n\n", 1)
    assert re.fullmatch("Correction to the answer of \\d\\d/\\d\\d \\d\\d:\\d\\d \u201cFirst answer\\.\u201d:",
                        line_), line_
    assert rest == "Second answer." and new["corrects"] == [first["id"]]
    assert "merged" not in new and "replaces" not in new
    assert sent(box)[0] == first and states(box)[first["id"]] == DQ.SHOWN


def test_a_refusal_asks_for_its_unread_numbers_only_and_a_read_one_is_no_earlier_try(
        box, tmp_path):
    ok(answer(box, "First answer."))
    marker(tmp_path, sent(box)[0]["ts"])
    ok(answer(box, "Second answer."))
    r = answer(box, "Third answer.", "--other-topic", str(sent(box)[0]["seq"]))
    assert r.returncode == 1, r.stderr
    assert "Name only the unread numbers listed here" in r.stderr and "no list is carried" in r.stderr, r.stderr
    assert "new since your last try" not in r.stderr and "already read: leave them out" not in r.stderr


# ── what a declaration does ────────────────────────────────────────────────────
def test_a_shown_message_is_drawn_and_counted_as_it_was_sent(box, tmp_path, no_age_roll):
    asked(box)
    a = write(box, "Answer A.", 2)
    before = line(box, a)
    b = write(box, "Answer B.", 3, replaces=(no(box, a),), read_ms=at(0))
    assert line(box, a) == before and states(box) == {a: DQ.SHOWN, b: DQ.WAITING}
    assert CS.merged_sends(CS.lines(box[0], NAME), {}) == {}
    assert words(page(box, tmp_path)) == ["What happened?", "Answer A."] and "changed" not in page(box, tmp_path)
    SUP.add(box[0], [b], at(5), key="released")
    old, new = words(page(box, tmp_path))[1:]
    assert old == "Answer A." and new.startswith("Correction to the answer of ")
    assert new.endswith("\u201cAnswer A.\u201d:\n\nAnswer B.")


def test_a_waiting_draft_is_taken_in_and_never_drawn(box, tmp_path, no_age_roll):
    asked(box)
    a = write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3)
    c = write(box, "Answer C.", 4, replaces=(no(box, b),), read_ms=at(30))
    assert states(box) == {a: DQ.SHOWN, b: DQ.FOLDED, c: DQ.WAITING}
    assert line(box, c)["merged"] == [b] and "corrects" not in line(box, c) and line(box, c)["body"] == "Answer C."
    assert CU.store_count_since(box[0], NAME, 0, owner="Rowan") == 2
    assert [r["answer"] for r in held_rows(box, tmp_path, ASKED)] == [c]
    SUP.add(box[0], [c], at(5), key="released")
    assert words(page(box, tmp_path)) == ["What happened?", "Answer A.", "Answer C."]


def test_a_draft_that_corrected_a_shown_message_hands_that_on(box, no_age_roll):
    asked(box)
    a = write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3, replaces=(no(box, a),), read_ms=at(30))
    c = write(box, "Answer C.", 4, replaces=(no(box, b),), read_ms=at(30))
    assert line(box, c)["merged"] == [b] and line(box, c)["corrects"] == [a]
    said_ = line(box, c)["body"]
    assert said_.count("Correction to") == 1 and "Answer A." in said_ and "Answer B." not in said_
    again = CS.write_send(box[0], NAME, "Answer C.", send="answer", owner="Rowan", ts_ms=at(5),
                          replaces=(no(box, b),), read_ms=at(30))
    assert again == (c, False)


def test_an_urgent_correction_keeps_the_urgent_line_first_and_quotes_the_message_not_the_mark(box, no_age_roll):
    asked(box)
    a = write(box, "Urgent A.", 2, kind="urgent")
    b = write(box, "Urgent B.", 3, kind="urgent", replaces=(no(box, a),), read_ms=at(0))
    first, second = line(box, b)["body"].split("\n")[:2]
    assert first == "[for Rowan] urgent: writes fail" and second.endswith("\u201cUrgent A.\u201d:")


def test_the_correction_line_is_in_the_language_of_the_message(box, no_age_roll):
    asked(box)
    a = write(box, "Answer A.", 2)
    korean = "\ub2f5\uc785\ub2c8\ub2e4."
    b = write(box, korean, 3, replaces=(no(box, a),), read_ms=at(0))
    first = line(box, b)["body"].split("\n")[0]
    assert "\ubc14\ub85c\uc7a1" in first and "Correction" not in first


def test_a_correction_that_would_not_fit_stores_nothing(box, no_age_roll):
    asked(box)
    a = write(box, "Answer A.", 2)
    with pytest.raises(ValueError, match="shorten it"):
        write(box, "x" * CS.CT.TEXT_MAX, 3, replaces=(no(box, a),), read_ms=at(0))
    assert len(sent(box)) == 1


def test_a_withdrawn_send_takes_nothing_in(box, no_age_roll):
    asked(box)
    write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3)
    c = write(box, "Answer C.", 4, replaces=(no(box, b),), read_ms=at(30))
    CS.write_input(box[0], NAME, "Never mind.", "hook-prompt", ts_ms=at(5))
    assert states(box)[b] == DQ.WITHDRAWN and states(box)[c] == DQ.WITHDRAWN


def test_a_chain_of_drafts_leads_to_its_end(box, no_age_roll):
    asked(box)
    write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3)
    c = write(box, "Answer C.", 4, replaces=(no(box, b),), read_ms=at(30))
    d = write(box, "Answer D.", 5, replaces=(no(box, c),), read_ms=at(30))
    got = CS.merged_sends(CS.lines(box[0], NAME), {})
    assert (got[b]["by"], got[c]["by"]) == (d, d)


def test_what_an_earlier_version_marked_shows_its_own_words_again(box, tmp_path, no_age_roll):
    """That version stored "replaces" and "folds": a shown answer in "folds" was folded to a marked line,
    and so was a waiting one once the new one showed."""
    asked(box)
    a = write(box, "Urgent A.", 2, kind="urgent")
    b = write(box, "Answer B.", 3)
    c = CS.append(box[0], NAME, frm=NAME, to="user", body="Answer C.", label="answer", src="send", ts_ms=at(4),
                  extra={"send": "answer", "replaces": [a, b], "folds": [a, b]})
    assert states(box) == {a: DQ.SHOWN, b: DQ.FOLDED, c: DQ.WAITING}
    assert words(page(box, tmp_path))[1:] == ["[for Rowan] urgent: writes fail\nUrgent A."]
    SUP.add(box[0], [c], at(5), key="released")
    doc = page(box, tmp_path)
    assert words(doc)[1:] == ["[for Rowan] urgent: writes fail\nUrgent A.", "Answer B.", "Answer C."]
    assert "changed" not in doc


def test_the_new_answer_takes_over_the_promise_a_folded_one_kept(box, no_age_roll):
    asked(box)
    write(box, "Earlier answer.", 2)
    q = write(box, "On it.", 2, interim=True, other_topic=(no(box, sent(box)[0]["id"]),), read_ms=at(0))
    a = write(box, "Answer A.", 3, to_id=q, other_topic=(1,), read_ms=at(0))
    declared = {"replaces": (no(box, a),), "read_ms": at(0)}
    b = write(box, "Answer B.", 4, **declared)
    assert (line(box, b)["kept"], line(box, b)["inherited"], line(box, b)["merged"]) == ([q], [q], [a])
    assert CS.write_send(box[0], NAME, "Answer B.", send="answer", owner="Rowan", ts_ms=at(5), **declared) == (b, False)      # the same call twice is one line


def test_an_on_it_line_never_has_to_be_named(box, no_age_roll):
    asked(box)
    write(box, "Answer A.", 2)
    write(box, "Still on the other one.", 3, interim=True)
    write(box, "Answer B.", 4, read_ms=at(30))      # no Unread raised
    with pytest.raises(ValueError, match="replaces nothing"):
        write(box, "Looking.", 5, interim=True, replaces=(1,))


# ── the panel ──────────────────────────────────────────────────────────────────
def test_two_waiting_answers_of_one_topic_are_one_row(box, tmp_path, no_age_roll):
    asked(box)
    write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3)
    c = write(box, "Answer C.", 4, same_topic=(no(box, b),))
    [row] = panel(box, tmp_path)
    assert row["topic"] is True and row["n"] == 2 and row["text"] == "Answer C." and row["state"] == "answer-ready"
    assert [(e["answer"], e["text"]) for e in row["reqs"]] == [(c, "Answer C."), (b, "Answer B.")]


def test_answers_of_separate_topics_have_a_row_each(box, tmp_path, no_age_roll):
    asked(box)
    write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3)
    c = write(box, "Answer C.", 4, other_topic=(no(box, b),))
    rows = panel(box, tmp_path)
    assert [r["answer"] for r in rows] == [c, b] and not any("topic" in r for r in rows)


def test_a_shown_answer_and_its_correction_are_one_row(box, tmp_path, no_age_roll):
    asked(box)
    q = write(box, "On it.", 2, interim=True)
    a = write(box, "Answer A.", 3, to_id=q)
    b = write(box, "Answer B.", 4, replaces=(no(box, a),), read_ms=at(0))
    assert states(box)[a] == DQ.SHOWN and states(box)[b] == DQ.WAITING
    [row] = panel(box, tmp_path)
    assert row["topic"] is True and row["n"] == 2


def test_a_waiting_corrections_row_shows_its_new_words(box, tmp_path, no_age_roll):
    asked(box)
    a = write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3, replaces=(no(box, a),), read_ms=at(0))
    assert line(box, b)["body"].startswith("Correction to the answer of ")
    [row] = panel(box, tmp_path)
    assert row["answer"] == b and row["text"] == "Answer B."


def test_a_replaced_answer_has_no_row(box, tmp_path, no_age_roll):
    asked(box)
    write(box, "Answer A.", 2)
    b = write(box, "Answer B.", 3)
    c = write(box, "Answer C.", 4, replaces=(no(box, b),))
    [row] = panel(box, tmp_path)
    assert row["answer"] == c and "n" not in row
