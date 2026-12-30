"""A window with no numbered options (/auto-mode-setup and its like): which screens are one, the dialog route that
closes it with one Escape, and the messages that wait for it. The pane is a made-up screen; no tmux, no browser."""

from __future__ import annotations

import pytest

from helpers_outbox_send import env, settled, until  # noqa: F401  (fixture)
from helpers_window_screens import AUTO_MODE, AUTO_MODE_PLAIN, AUTO_TITLE, FIX, IDLE, RULE, window
from sala_web import modbox as MB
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
    keys = "↑/↓ to navigate · space to toggle · esc to cancel"
    assert got["text"] == "\n".join((AUTO_TITLE, got["body"], keys)) and got["same"] == AUTO_TITLE + "\n" + keys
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



FIELD = "  ╭────────────────────────────╮\n  │ ⌕ type to search           │\n  ╰────────────────────────────╯"
SEPARATOR = "─" * 40
INSIDE = {
    "a boxed search field": window("Permissions", f"  Allowed tools\n{FIELD}\n\n  ❯ Add a new rule", FOOT),
    "a rule of its own": window("Permissions", f"  Allowed tools\n{SEPARATOR}\n  ❯ Add a new rule", FOOT),
}


@pytest.mark.parametrize("screen", INSIDE.values(), ids=INSIDE)
def test_a_box_or_rule_inside_a_window_is_not_its_top(screen):
    got = T.card(screen)
    assert got["kind"] == "window" and got["title"] == "Permissions" and "Allowed tools" in got["body"]


ASKS = ["Do you trust this folder?", "Sign in to go on", "Log in to go on", "Use this API key?",
        "Do you want to go on?", "enter to confirm"]


@pytest.mark.parametrize("words", ASKS)
@pytest.mark.parametrize("inner", [FIELD, SEPARATOR], ids=["field", "rule"])
def test_consent_words_above_a_box_or_rule_inside_the_window_refuse_it(words, inner):
    assert T.window_card(window("Setup", f"  {words}\n{inner}\n\n  ❯ Next", FOOT)) is None


def test_two_plain_rules_leave_the_top_uncertain():
    assert T.window_card(window("Export", f"  words\n{SEPARATOR}\n  more", FOOT, rule=RULE)) is None


@pytest.mark.parametrize("screen", [
    window(FIELD.strip(), "  ❯ Add a new rule", FOOT),                       # the first line is a box
    window("Export", MENU, FOOT, above="", rule=RULE),                       # a plain rule, no conversation above it
], ids=["a box first", "a plain rule alone"])
def test_a_title_that_can_not_be_told_is_not_guessed(screen):
    got = T.card(screen)
    assert got["kind"] == "window" and got["title"] == "" and got["body"]


def test_a_card_drawn_before_the_window_changed_presses_nothing(shut):
    shut.window.screen = window("Export", MENU, FOOT)
    old = shut.card()
    shut.window.screen = window("Export", "  ❯ Delete everything\n    Keep it", FOOT)
    r = shut.dialog(expect=old["text"], key="esc")
    assert r.status_code == 409 and r.json()["changed"] is True and shut.pane.keys == []
    assert "Delete everything" in shut.card()["body"]


def after_escape(shut, monkeypatch, screen):
    async def send_key(_settings, _pane, key):
        shut.pane.keys.append(key)
        shut.window.screen = screen

    monkeypatch.setattr(T, "send_key", send_key)


@pytest.mark.parametrize("then", [window("Export", MENU, FOOT), (FIX / "capture-dialog.txt").read_text()],
                         ids=["another window", "a numbered dialog"])
@pytest.mark.parametrize("path", ["button", "send"])
def test_what_opens_after_the_escape_is_not_called_closed(shut, monkeypatch, path, then):
    mark = shut.card()["text"]
    after_escape(shut, monkeypatch, then)
    if path == "button":
        r = shut.dialog(expect=mark, key="esc")
        assert r.json() == {"ok": True, "sent": ["Escape"], "other": True}, r.text
    else:
        r = shut.client.post(f"/api/s/{shut.pid}/send", json={"text": "esc"})
        assert r.json()["dialogAnswer"] == "Escape" and r.json()["otherWindow"] is True, r.text
    assert shut.pane.keys == ["Escape"] and shut.card() is not None


def test_a_window_whose_body_alone_changes_after_the_escape_has_stayed(shut, monkeypatch):
    shut.window.screen = window("Export", MENU, FOOT)
    mark = shut.card()["text"]
    after_escape(shut, monkeypatch, window("Export", "  ❯ Saving", FOOT))
    r = shut.dialog(expect=mark, key="esc")
    assert r.status_code == 409 and r.json()["code"] == "windowStays", r.text


@pytest.mark.parametrize("screen", ["Press Enter to continue…\n", window("Notes", "  words", "  Escape to dismiss")],
                         ids=["no rule", "an unknown hint"])
def test_a_window_the_rule_does_not_know_is_said_to_be_perhaps_open(shut, screen):
    shut.window.screen = screen
    r = shut.client.post(f"/api/s/{shut.pid}/send", json={"text": "hello"})
    assert r.status_code == 409 and "a window may be open" in r.json()["error"] and "Terminal tab" in r.json()["error"]


# ---- each guard on its own: the test fails when the guard is taken out ----------------------------------------------

def test_a_readable_input_box_means_no_window():
    assert T.window_card(window("Export", MENU, FOOT, above=IDLE)) is None


def test_a_numbered_option_in_the_window_means_no_window_card():
    assert T.window_card(window("Pick", "  1. Alpha\n  2. Beta", FOOT)) is None


def test_a_numbered_dialog_over_a_plain_rule_keeps_the_screen():
    above = "● Ask\n  ❯ 1. Yes\n    2. No"
    assert T.window_card(window("Chat about this", "  words", FOOT, above=above, rule=RULE)) is None


def test_the_same_esc_sent_twice_presses_one_key(shut):
    url = f"/api/s/{shut.pid}/send"
    assert shut.client.post(url, json={"text": "esc"}).status_code == 200
    shut.window.screen = AUTO_MODE      # the same window is read again, before the pane has drawn what the key did
    r = shut.client.post(url, json={"text": "esc"})
    assert r.status_code == 409 and r.json()["duplicate"] is True, r.text
    assert shut.pane.keys == ["Escape"]


def test_the_mods_text_presses_no_enter_into_a_window(shut, monkeypatch):
    async def draft(_settings, _pid):
        return "hello"

    monkeypatch.setattr(MB, "draft", draft)
    r = shut.client.post(f"/api/s/{shut.pid}/send", json={"text": "hello", "retry": True})
    assert r.status_code == 409 and r.json()["why"] == "window", r.text
    assert shut.pane.enters == 0 and shut.pane.keys == []
