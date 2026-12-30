"""What a page's terminal sends, read into keys, pastes and mouse reports (farterm.py acts on them on the session's
machine; termfilter.py watches them on this one). Pure: bytes in, values out.

A tmux client is never given a key. Keys go to the session's pane (send-keys), and in copy mode to the few copy
commands of COPY, so no tmux binding, prompt or command can be reached by typing. The mouse is the one thing the
client gets, and only as MouseGate lets it through."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

PASTE_START, PASTE_END = b"\x1b[200~", b"\x1b[201~"
COLS, ROWS = (2, 500), (2, 200)


class Key(NamedTuple):
    raw: bytes
    name: str = ""      # tmux's name of a cursor or function key, which tmux encodes for the pane's own mode


class Paste(NamedTuple):
    text: bytes


class Mouse(NamedTuple):
    button: int
    x: int              # 1-based cell of the page's terminal
    y: int
    down: bool


class Box(NamedTuple):
    """The part of the pane the client's screen shows, status lines left out: 0-based cells. Empty when none."""
    left: int
    top: int
    width: int
    height: int


_MOUSE = re.compile(rb"\x1b\[<([0-9]{1,3});([0-9]{1,4});([0-9]{1,4})([Mm])")
# focus reports and a terminal's answers to queries: the page's terminal says them by itself, and no key is meant
_UNSAID = re.compile(rb"\x1b\[(?:[IO]|[?>=][0-9;]*[ -/]*[@-~])")
_LETTER = re.compile(rb"\x1b(?:\[(?:1;([2-8]))?|O)([ABCDHFPQRS])")
_TILDE = re.compile(rb"\x1b\[([0-9]{1,2})(?:;([2-8]))?~")
_CSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
_LETTERS = {b"A": "Up", b"B": "Down", b"C": "Right", b"D": "Left", b"H": "Home", b"F": "End",
            b"P": "F1", b"Q": "F2", b"R": "F3", b"S": "F4"}
_TILDES = {1: "Home", 2: "IC", 3: "DC", 4: "End", 5: "PPage", 6: "NPage", 7: "Home", 8: "End", 11: "F1", 12: "F2",
           13: "F3", 14: "F4", 15: "F5", 17: "F6", 18: "F7", 19: "F8", 20: "F9", 21: "F10", 23: "F11", 24: "F12"}

# the copy-mode commands a key runs there, by its name or its bytes. None of them prompts, searches or runs a command;
# vi's and emacs's usual keys both, whatever mode-keys says
COPY: dict[str | bytes, str] = {
    "Up": "cursor-up", "Down": "cursor-down", "Left": "cursor-left", "Right": "cursor-right", "PPage": "page-up",
    "NPage": "page-down", "Home": "start-of-line", "End": "end-of-line", "C-Left": "previous-word",
    "C-Right": "next-word-end",
    b"k": "cursor-up", b"j": "cursor-down", b"h": "cursor-left", b"l": "cursor-right", b"g": "history-top",
    b"G": "history-bottom", b"0": "start-of-line", b"^": "back-to-indentation", b"$": "end-of-line", b"w": "next-word",
    b"b": "previous-word", b"e": "next-word-end", b"v": "begin-selection", b" ": "begin-selection",
    b"\x00": "begin-selection", b"V": "select-line", b"y": "copy-selection-and-cancel",
    b"\r": "copy-selection-and-cancel", b"\x1bw": "copy-selection-and-cancel", b"\x17": "copy-selection-and-cancel",
    b"q": "cancel", b"\x1b": "cancel", b"\x03": "cancel", b"\x07": "clear-selection", b"\x15": "halfpage-up",
    b"\x04": "halfpage-down", b"\x02": "page-up", b"\x06": "page-down", b"\x10": "cursor-up", b"\x0e": "cursor-down",
    b"\x01": "start-of-line", b"\x05": "end-of-line",
}


def size_of(value: object) -> tuple[int, int] | None:
    """[columns, rows] as a terminal's size, held to what a screen can be; None for anything else."""
    if not (isinstance(value, list) and len(value) == 2 and all(type(v) is int for v in value)):
        return None
    return min(max(value[0], COLS[0]), COLS[1]), min(max(value[1], ROWS[0]), ROWS[1])


def _named(modifier: bytes | None, name: str) -> str:
    bits = int(modifier) - 1 if modifier else 0
    return ("C-" if bits & 4 else "") + ("M-" if bits & 2 else "") + ("S-" if bits & 1 else "") + name


def _char_length(lead: int) -> int:
    return 2 if 0xC0 <= lead < 0xE0 else 3 if 0xE0 <= lead < 0xF0 else 4 if 0xF0 <= lead < 0xF8 else 1


def tokens(data: bytes) -> Iterator[Key | Paste | Mouse]:
    """One whole input of the page's terminal, in order."""
    i, n = 0, len(data)
    while i < n:
        if data.startswith(PASTE_START, i):
            end = data.find(PASTE_END, i + len(PASTE_START))
            yield Paste(data[i + len(PASTE_START):n if end < 0 else end])
            i = n if end < 0 else end + len(PASTE_END)
        elif data[i] != 0x1b:
            size = _char_length(data[i])
            yield Key(data[i:i + size])
            i += size
        elif m := _MOUSE.match(data, i):
            yield Mouse(int(m[1]), int(m[2]), int(m[3]), m[4] == b"M")
            i = m.end()
        elif data.startswith(b"\x1b[M", i):     # the old mouse report, never asked for: dropped
            i += 6
        elif m := _UNSAID.match(data, i):
            i = m.end()
        elif m := _LETTER.match(data, i):
            yield Key(m[0], _named(m[1], _LETTERS[m[2]]))
            i = m.end()
        elif (m := _TILDE.match(data, i)) and int(m[1]) in _TILDES:
            yield Key(m[0], _named(m[2], _TILDES[int(m[1])]))
            i = m.end()
        elif data.startswith(b"\x1b[Z", i):
            yield Key(b"\x1b[Z", "BTab")
            i += 3
        elif m := _CSI.match(data, i):
            yield Key(m[0])
            i = m.end()
        elif i + 1 < n and data[i + 1] != 0x1b:      # Alt and a key
            size = 1 + _char_length(data[i + 1])
            yield Key(data[i:i + size])
            i += size
        else:
            yield Key(b"\x1b")
            i += 1


def prefix_byte(name: object) -> bytes | None:
    """What a terminal sends for a tmux prefix written "C-<letter>"; None for anything else, which is not answered."""
    if isinstance(name, str) and (m := re.fullmatch(r"C-([a-z])", name)):
        return bytes([ord(m[1]) & 0x1f])
    return None


def _report(button: int, x: int, y: int, down: bool) -> bytes:
    return b"\x1b[<%d;%d;%d%s" % (button, x, y, b"M" if down else b"m")


class MouseGate:
    """The mouse reports a tmux client may get: the wheel and the left button, inside the pane, with no modifier. A drag
    that began inside and leaves the pane is held at its edge, so no status line, border or other pane is pressed."""

    def __init__(self):
        self.held = False

    def report(self, mouse: Mouse, box: Box) -> bytes | None:
        if box.width <= 0 or box.height <= 0:       # none of the pane shows: there is no edge to hold a drag at
            return None
        button = mouse.button & ~(4 | 8 | 16)       # Shift, Alt and Ctrl
        inside = box.left < mouse.x <= box.left + box.width and box.top < mouse.y <= box.top + box.height
        if button in (64, 65):                      # the wheel
            return _report(button, mouse.x, mouse.y, True) if inside and mouse.down else None
        if button == 0 and mouse.down:
            self.held = inside
            return _report(0, mouse.x, mouse.y, True) if inside else None
        if not self.held:
            return None
        x = min(max(mouse.x, box.left + 1), box.left + box.width)
        y = min(max(mouse.y, box.top + 1), box.top + box.height)
        if button == 32 and mouse.down:             # moving with the left button down
            return _report(32, x, y, True)
        if not mouse.down and button in (0, 3):
            self.held = False
            return _report(0, x, y, False)
        return None
