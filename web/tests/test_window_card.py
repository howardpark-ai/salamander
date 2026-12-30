"""A window with no numbered options (/auto-mode-setup and its like): which screens are one, the dialog route that
closes it with one Escape, and the messages that wait for it. The pane is a made-up screen; no tmux, no browser."""

from __future__ import annotations

import pytest

from helpers_outbox_send import env, settled, until  # noqa: F401  (fixture)
from helpers_window_screens import AUTO_MODE, AUTO_MODE_PLAIN, AUTO_TITLE, FIX, IDLE, RULE, window
from sala_web import tmuxio as T

FOOT = "  ↑/↓ to navigate · enter to select · esc to close"
MENU = "  ❯ Copy to clipboard\n    Save to file"

WINDOWS = {
    "auto mode, captured": AUTO_MODE,
    "auto mode, plain rule": AUTO_MODE_PLAIN,
    "a footer of one hint": window("Background", "  No tasks currently running", "  esc to close"),
    "go back": window("Settings", "  ❯ Auto-compact   on", "  ↓ to navigate · ↑ to switch tabs · esc to go back"),
    "exit, capitals": window("Export", MENU, "  Enter to select · Esc to exit"),
    "a footer wrapped onto two lines": window(
        "Resume session", "  ❯ a session", "  enter to resume · ctrl+b to only show\n  current branch · esc to close"),
    "a numbered line of the owner's above": window(
        "Export", MENU, FOOT, above="❯ 1. fix this\n  2. and that\n\n● Done."),
    "blank rows under it": window("Export", MENU, FOOT) + "\n\n\n",
}


@pytest.mark.parametrize("screen", WINDOWS.values(), ids=WINDOWS)
def test_a_window_with_no_numbers_is_a_card_with_no_options(screen):
    got = T.card(screen)
    assert got is not None and got["kind"] == "window" and got["options"] == []
    assert T.overlay(screen) and got["title"] and got["title"] not in got["body"]


def test_the_captured_window_reads_as_drawn():
    got = T.card(AUTO_MODE)
    assert got["title"] == AUTO_TITLE
    assert got["text"] == AUTO_TITLE + "\n↑/↓ to navigate · space to toggle · esc to cancel"
    assert got["body"].startswith("Claude Code reads this project") and "Also scan shell history" in got["body"]
    assert "esc to cancel" not in got["body"]


QUOTE = "  the window says:\n\n  ↑/↓ to navigate · esc to cancel"
NOT_WINDOWS = {
    "a footer quoted above the input box": f"● The footer reads\n\n{QUOTE}\n\n{RULE}\n❯ \n{RULE}\n  ? for shortcuts\n",
    "a footer quoted at the end of the screen, no box": f"{RULE}\n● The footer reads\n\n{QUOTE}\n",
    "prose that offers it": window("Notes", "  words", "  You can press esc to cancel at any time."),
    "a footer with no rule over it": "  Theme\n\n ❯ Dark\n\n  Enter to select · Esc to cancel\n",
    "a footer not set apart": window("Export", MENU, FOOT).replace("\n\n  ↑", "\n  ↑"),
    "a running turn": f"● Working\n\n{RULE}\n  Running\n\n  thinking\n\n  esc to interrupt\n",
    "a running turn under a window footer": window("Working", "  thinking (esc to interrupt)", "  esc to cancel"),
    "the input box": IDLE,
    "the captured input box": (FIX / "capture-empty.txt").read_text(),
    "folder trust": window("Trust this folder?", "  ❯ No, exit\n    Yes, I trust this folder",
                           "  enter to confirm · esc to cancel", rule=RULE),
    "a new API key": window("Detected a custom API key in your environment", "    Yes\n  ❯ No (recommended)",
                            "  enter to confirm · esc to cancel", rule=RULE),
    "signing in": window("Login", "  Paste code here if prompted >", "  esc to cancel"),
    "a permission question": window("Bash command", "  Do you want to proceed?\n  ❯ Yes\n    No",
                                    "  esc to cancel"),
    "the history search": (FIX / "capture-overlay-history-search.txt").read_text(),
    "the detailed transcript": (FIX / "capture-overlay-transcript.txt").read_text(),
}


@pytest.mark.parametrize("screen", NOT_WINDOWS.values(), ids=NOT_WINDOWS)
def test_a_screen_that_only_looks_like_one_is_none(screen):
    assert T.window_card(screen) is None


@pytest.mark.parametrize("name", ["capture-dialog.txt", "capture-overlay-model-picker.txt", "capture-ask-multi.txt",
                                  "synthetic-ask-preview.txt", "capture-dialog-shell-script-rm.txt"])
def test_numbered_dialogs_keep_their_own_card(name):
    screen = (FIX / name).read_text()
    assert T.window_card(screen) is None and T.card(screen)["kind"] in ("choice", "multi")


class Window:
    """The env's pane with a window open in it: the screen is the window until an Escape closes it."""

    def __init__(self, env, monkeypatch):
        self.pane, self.closes = env.pane, True
        self.screen = AUTO_MODE
        monkeypatch.setattr(T, "capture", self.capture)
        monkeypatch.setattr(T, "send_key", self.send_key)
        monkeypatch.setattr(T, "CLOSE_WAIT_S", 0.3)
        monkeypatch.setattr(T, "SETTLE_S", 0.02)

    async def capture(self, _settings, _pane):
        return self.screen or self.pane.screen()

    async def send_key(self, _settings, _pane, key):
        self.pane.keys.append(key)
        if key == "Escape" and self.closes:
            self.screen = None


@pytest.fixture
def shut(env, monkeypatch):
    env.window = Window(env, monkeypatch)
    env.dialog = lambda **body: env.client.post(f"/api/s/{env.pid}/dialog", json=body)
    env.card = lambda: env.client.get(f"/api/s/{env.pid}/dialog").json()["card"]
    return env


def waiting(env):
    a, b = env.post("first thing").json()["message"], env.post("second thing").json()["message"]
    assert (a["state"], a["reason"], a["detail"]) == ("held", "window", AUTO_TITLE)
    assert (b["state"], b["reason"]) == ("held", "ahead")
    settled(env)
    assert env.pane.submitted == [] and env.pane.keys == []      # nothing typed, nothing pressed


def test_the_button_presses_escape_once_and_the_waiting_messages_go_in_once_in_order(shut):
    waiting(shut)
    r = shut.dialog(expect=shut.card()["text"], key="esc")
    assert r.status_code == 200 and r.json() == {"ok": True, "sent": ["Escape"]}
    assert until(lambda: len(shut.pane.submitted) == 2)
    settled(shut)
    assert shut.pane.submitted == ["first thing", "second thing"] and shut.pane.keys == ["Escape"]
    assert shut.card() is None


@pytest.mark.parametrize("path", ["outbox", "send"])
def test_a_typed_esc_closes_it_and_the_waiting_messages_go_in(shut, path):
    waiting(shut)
    if path == "outbox":
        r = shut.post("esc")
    else:
        r = shut.client.post(f"/api/s/{shut.pid}/send", json={"text": "Esc"})
    assert r.status_code == 200 and r.json()["dialogAnswer"] == "Escape", r.text
    assert until(lambda: len(shut.pane.submitted) == 2)
    settled(shut)
    assert shut.pane.submitted == ["first thing", "second thing"] and shut.pane.keys == ["Escape"]


def test_other_text_is_held_or_refused_by_the_windows_name(shut):
    r = shut.client.post(f"/api/s/{shut.pid}/send", json={"text": "hello"})
    assert r.status_code == 409 and r.json()["why"] == "window" and AUTO_TITLE in r.json()["error"]
    m = shut.post("1").json()["message"]                       # a number is no answer to it
    assert (m["state"], m["reason"]) == ("held", "window")
    assert shut.pane.keys == [] and shut.pane.submitted == []


def test_a_stale_card_presses_nothing(shut):
    old = shut.card()["text"]
    shut.window.screen = window("Export", MENU, FOOT)
    r = shut.dialog(expect=old, key="esc")
    assert r.status_code == 409 and r.json()["changed"] is True and shut.pane.keys == []
    shut.window.screen = IDLE
    r = shut.dialog(expect=old, key="esc")
    assert r.status_code == 409 and r.json()["code"] == "noQuestion" and shut.pane.keys == []


def test_only_escape_is_taken(shut):
    mark = shut.card()["text"]
    for body in ({"key": "1"}, {"key": "Enter"}, {"picks": []}, {"text": "Continue"}):
        r = shut.dialog(expect=mark, **body)
        assert r.status_code == 409 and r.json()["code"] == "windowOnlyClose", body
    assert shut.pane.keys == []


@pytest.mark.parametrize("path", ["button", "outbox", "send"])
def test_a_window_that_stays_is_said_so_and_the_key_is_not_repeated(shut, path):
    shut.window.closes = False
    if path == "button":
        r = shut.dialog(expect=shut.card()["text"], key="esc")
    elif path == "outbox":
        r = shut.post("esc")
    else:
        r = shut.client.post(f"/api/s/{shut.pid}/send", json={"text": "esc"})
    assert r.status_code == 409 and r.json()["code"] == "windowStays", r.text
    settled(shut)
    assert shut.pane.keys == ["Escape"] and shut.pane.submitted == []
    assert [m["text"] for m in shut.msgs()] == []              # the esc is not kept to be typed later

