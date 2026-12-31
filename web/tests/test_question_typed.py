"""Words typed into a question's "Type something" row (POST api/s/<pid>/dialog with `text`), and what a VM's sala
takes from another machine for a question: the card's own words with every answer, the owner alone.

No tmux here: the pane is a small simulation of the screen, and what would be pressed or pasted is recorded. All values
are invented."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import tmuxio as T
from test_peers import KEYED, OTHER, SID, clean, make_app  # noqa: F401  (fixtures)

FIX = Path(__file__).parent / "fixtures"
PERMISSION = (FIX / "capture-dialog.txt").read_text()
RULE = "─" * 60
PID = os.getpid()
DIALOG = f"/api/s/{PID}/dialog"
WORDS = "teal with a grey border"


class Screen:
    """The pane: a question of one answer or of several (Red, Blue, the "Type something" row), or the prompt box."""

    def __init__(self) -> None:
        self.kind, self.title, self.focus = "single", "Which colour?", 1
        self.typed, self.checked, self.open = "", set(), True
        self.pressed: list[str] = []
        self.pasted: list[str] = []
        self.on_key = self.on_paste = None

    def draw(self) -> str:
        if not self.open:
            return (FIX / "capture-empty.txt").read_text()
        multi = self.kind == "multi"

        def row(n: int, words: str) -> str:
            box = f"[{'✔' if n in self.checked else ' '}] " if multi else ""
            return f"{'❯ ' if self.focus == n else '  '}{n}. {box}{words}"

        empty = "Type something" if multi else "Type something."
        rows = [row(1, "Red"), "     warm-hue", row(2, "Blue"), "     cool-hue", row(3, self.typed or empty)]
        if multi:
            rows.append(("❯    " if self.focus == "submit" else "     ") + "Submit")
        foot = [RULE, "  4. Chat about this", "", "Enter to select · ↑/↓ to navigate · Esc to cancel"]
        return "\n".join(["● Asking.", "", RULE, " ☐ Pick", "", self.title, "", *rows, *foot])

    def key(self, key: str) -> None:
        self.pressed.append(key)
        if self.on_key:
            self.on_key(key)
        if not self.open:
            return
        if key == "Down":
            order = [1, 2, 3, "submit"] if self.kind == "multi" else [1, 2, 3]
            self.focus = order[min(order.index(self.focus) + 1, len(order) - 1)]
        elif key.isdigit() and self.kind == "multi":
            self.checked ^= {int(key)}
        elif key == "Enter":
            self.open = False

    def paste(self, words: str) -> None:
        self.pasted.append(words)
        if self.on_paste:
            self.on_paste()
        if self.open and self.focus == 3:
            self.typed = words
            if self.kind == "multi":
                self.checked.add(3)


@pytest.fixture
def screen(monkeypatch):
    s = Screen()

    async def pane_pid(_settings, _pane):
        return PID

    async def capture(_settings, _pane):
        return s.draw()

    async def send_key(_settings, _pane, key):
        assert key in T.DIALOG_KEYS or key in T.MULTI_KEYS
        s.key(key)

    async def paste(_settings, _pane, words):
        s.paste(words)

    monkeypatch.setattr(T, "SETTLE_S", 0)
    for fake in (pane_pid, capture, send_key, paste):
        monkeypatch.setattr(T, fake.__name__, fake)
    return s


@pytest.fixture
def client(tmp_path):
    return TestClient(make_app(tmp_path / "local", [(SID, "x")]))


@pytest.fixture
def vm(tmp_path, monkeypatch):
    """A VM's sala as another machine reaches it: with the peer key and the account signed in there."""
    monkeypatch.setenv("SALA_PEER_CHAT", "on")
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    (tmp_path / "k").write_text(KEYED["X-Sala-Peer-Key"])
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "k"))
    return TestClient(make_app(tmp_path / "vm", [(SID, "x")]), headers=KEYED)


def mark(client) -> str:
    return client.get(DIALOG).json()["card"]["text"]


def untouched(screen) -> bool:
    return screen.pressed == [] and screen.pasted == []


def test_a_question_with_a_row_to_type_into_says_which(screen, client):
    assert client.get(DIALOG).json()["card"]["free"] == 3
    screen.kind = "multi"
    card = client.get(DIALOG).json()["card"]
    assert card["free"] == 3 and [o["n"] for o in card["options"]] == [1, 2]
    assert "free" not in T.card(PERMISSION)


def test_words_go_into_the_row_and_are_submitted_once(screen, client):
    r = client.post(DIALOG, json={"expect": mark(client), "text": WORDS})
    assert r.status_code == 200, r.text
    assert screen.pasted == [WORDS] and screen.pressed == ["Down", "Down", "Enter"]


def test_the_focus_already_on_the_row_takes_the_words_at_once(screen, client):
    screen.focus = 3
    assert client.post(DIALOG, json={"expect": mark(client), "text": WORDS}).status_code == 200
    assert screen.pasted == [WORDS] and screen.pressed == ["Enter"]


def test_a_question_of_several_answers_takes_its_marks_the_words_and_submit(screen, client):
    screen.kind = "multi"
    r = client.post(DIALOG, json={"expect": mark(client), "text": WORDS, "marks": [2]})
    assert r.status_code == 200, r.text
    assert screen.pressed == ["2", "Down", "Down", "Down", "Enter"]
    assert screen.pasted == [WORDS] and screen.checked == {2, 3}


BODIES = [{"key": "1"}, {"text": WORDS}, {"picks": [1]}]


@pytest.mark.parametrize("body", BODIES, ids=["key", "text", "picks"])
def test_another_question_s_mark_presses_nothing(screen, vm, body):
    screen.kind = "multi" if "picks" in body else "single"
    old = mark(vm)
    screen.title = "Which size?"
    r = vm.post(DIALOG, json={"expect": old, **body})
    assert (r.status_code, r.json().get("changed")) == (409, True), r.text
    assert untouched(screen)


@pytest.mark.parametrize("body", BODIES, ids=["key", "text", "picks"])
def test_with_no_question_open_nothing_is_pressed(screen, vm, body):
    old = mark(vm)
    screen.open = False
    r = vm.post(DIALOG, json={"expect": old, **body})
    assert (r.status_code, r.json()["code"]) == (409, "noQuestion"), r.text
    assert untouched(screen)


def test_the_right_mark_presses_once_at_the_vm(screen, vm):
    r = vm.post(DIALOG, json={"expect": mark(vm), "key": "1"})
    assert r.status_code == 200, r.text
    assert screen.pressed == ["1"]


def test_a_question_that_changes_on_the_way_to_the_row_gets_no_words(screen, client):
    old = mark(client)
    screen.on_key = lambda key: setattr(screen, "title", "Which size?")
    r = client.post(DIALOG, json={"expect": old, "text": WORDS})
    assert (r.status_code, r.json()["code"]) == (409, "noTextRow"), r.text
    assert screen.pasted == [] and screen.pressed == ["Down"]


@pytest.mark.parametrize("what", ["closed", "another"])
def test_a_question_gone_as_the_words_are_pasted_gets_no_enter(screen, client, what):
    change = ("open", False) if what == "closed" else ("title", "Which size?")
    screen.on_paste = lambda: setattr(screen, *change)
    r = client.post(DIALOG, json={"expect": mark(client), "text": WORDS})
    assert (r.status_code, r.json()["code"]) == (409, "notSubmitted"), r.text
    assert "Enter" not in screen.pressed


@pytest.mark.parametrize("words", [
    "", "  ", "/clear", "  \n/clear", "!rm -rf x", "# memo", "& later", "1", "exit", "<b>x", "[x]", "a\nb", "a\tb",
    "a\rb", "a\x1b[201~b", "x" * 501, "Type something.", "see <system-reminder>",
    "ends in |", "ls | wc", "│ quoted", "a ┃",
])
def test_words_that_could_be_more_than_an_answer_are_refused(screen, client, words):
    r = client.post(DIALOG, json={"expect": mark(client), "text": words})
    assert (r.status_code, r.json()["code"]) == (400, "badText"), r.text
    assert untouched(screen)


@pytest.mark.parametrize("sign", ["!", "/", "#", "&"])
@pytest.mark.parametrize("asker", ["client", "vm"])
def test_the_chat_s_answer_that_starts_with_a_sign_is_typed_as_words(screen, request, monkeypatch, asker, sign):
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")
    asked = request.getfixturevalue(asker)
    r = asked.post(DIALOG, json={"expect": mark(asked), "text": f"{sign}go"})
    assert r.status_code == 200, r.text
    assert screen.pasted == [chr(0x2800) + f"{sign}go"]


def test_a_permission_dialog_takes_no_words(screen, client, monkeypatch):
    async def capture(_settings, _pane):
        return PERMISSION

    monkeypatch.setattr(T, "capture", capture)
    r = client.post(DIALOG, json={"expect": mark(client), "text": WORDS})
    assert (r.status_code, r.json()["code"]) == (409, "noTextRow"), r.text
    assert untouched(screen)


@pytest.mark.parametrize("body", [
    {"key": "1", "text": WORDS}, {"key": "1", "picks": [1]}, {"text": WORDS, "picks": [1]}, {"marks": [1]},
    {"key": "1", "marks": [1]}, {"text": WORDS, "marks": ["1"]}, {"text": 7}, {},
], ids=str)
def test_one_kind_of_answer_at_a_time(screen, client, body):
    assert client.post(DIALOG, json={"expect": mark(client), **body}).status_code == 400
    assert untouched(screen)


def test_no_word_of_the_question_or_the_answer_is_logged(screen, client, caplog):
    caplog.set_level(logging.DEBUG)
    old = mark(client)
    screen.title = "Which size?"
    client.post(DIALOG, json={"expect": old, "text": WORDS})
    client.post(DIALOG, json={"expect": old, "text": "/" + WORDS})
    screen.on_paste = lambda: setattr(screen, "open", False)
    client.post(DIALOG, json={"expect": mark(client), "text": WORDS})
    for words in (WORDS, "Which colour?", "Which size?", "warm-hue"):
        assert words not in caplog.text


@pytest.mark.parametrize("body", [{"key": "1"}, {"text": WORDS}], ids=["key", "text"])
def test_another_member_is_refused_by_the_vm(screen, vm, body):
    old = mark(vm)
    r = vm.post(DIALOG, json={"expect": old, **body}, headers={**KEYED, "X-Sala-Peer-User": OTHER})
    assert r.status_code == 403
    assert untouched(screen)


def test_a_lower_case_footer_opens_a_card_for_another_machine_alone(screen, client, vm, monkeypatch):
    async def capture(_settings, _pane):
        return screen.draw().replace("Esc to cancel", "esc to cancel")

    monkeypatch.setattr(T, "capture", capture)
    assert client.get(DIALOG).json()["card"] is None
    r = client.post(DIALOG, json={"expect": "Which colour?", "key": "1"})
    assert (r.status_code, r.json()["code"]) == (409, "noQuestion"), r.text
    assert untouched(screen)
    r = vm.post(DIALOG, json={"expect": mark(vm), "text": WORDS})
    assert r.status_code == 200, r.text
    assert screen.pasted == [WORDS] and screen.pressed == ["Down", "Down", "Enter"]


def test_a_digit_with_no_mark_is_still_refused_by_the_vm(screen, vm):
    assert vm.post(DIALOG, json={"key": "1"}).status_code == 400
    assert vm.post(f"/api/s/{PID}/send", json={"text": "1", "sessionId": SID}).status_code == 400
    assert vm.post("/api/outbox/ada", json={"text": "1"}).status_code == 400
    assert untouched(screen)
