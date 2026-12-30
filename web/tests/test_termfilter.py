"""What another machine's terminal bytes may draw on this page (termfilter.py), and when a clipboard write passes. Pure:
no tmux, no socket; all values are invented."""

from __future__ import annotations

import base64

import pytest

from sala_web import termfilter as TF


def osc52(text: str) -> bytes:
    return b"\x1b]52;;" + base64.b64encode(text.encode()) + b"\a"


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def fed(screen: TF.Screen, data: bytes, size: int) -> bytes:
    return b"".join(screen.feed(data[i:i + size]) for i in range(0, len(data), size))


REFUSED = {
    "clipboard": osc52("taken"),
    "clipboard-query": b"\x1b]52;c;?\a",
    "resize": b"\x1b[8;50;200t",
    "window-report": b"\x1b[14t",
    "title": b"\x1b]0;a title\a",
    "title-st": b"\x1b]2;a title\x1b\\",
    "color-query": b"\x1b]10;?\x1b\\",
    "device": b"\x1b[c\x1b[>c\x1b[>q\x1b[6n\x1bZ\x05",
    "mode-query": b"\x1b[?2004$p",
    "keyboard": b"\x1b[>4;2m\x1b[>1u\x1b[?9001h\x1b[?3h",
    "dcs": b"\x1bP$qm\x1b\\",
    "dcs-passthrough": b"\x1bPtmux;\x1b\x1b]52;;dGFrZW4=\a\x1b\\",
    "sixel": b"\x1bPq#0;2;0;0;0#0~~\x1b\\",
    "apc": b"\x1b_Gf=100;AAAA\x1b\\",
    "pm": b"\x1b^private\x1b\\",
    "sos": b"\x1bXstring\x1b\\",
    "unknown-osc": b"\x1b]1337;File=name=eA==:eA==\a\x1b]777;notify;a;b\a",
    "c1": "\x9b8;50;200t".encode(),
    "reset": b"\x1bc",
}


@pytest.mark.parametrize("size", [1, 3, 4096], ids=["byte-by-byte", "split", "whole"])
@pytest.mark.parametrize("name", REFUSED)
def test_what_is_not_drawing_is_dropped_however_it_is_split(name, size):
    got = fed(TF.Screen(), b"before" + REFUSED[name] + b"after", size)
    if name == "c1":       # the C1 character goes, and what follows it is only text
        assert got == b"before8;50;200tafter"
    else:
        assert got == b"beforeafter"


@pytest.mark.parametrize("size", [1, 5, 4096])
def test_drawing_passes_as_it_was(size):
    drawing = ("\x1b[?1049h\x1b(B\x1b[m\x1b[H\x1b[2J\x1b[?25l\x1b[1;24r\x1b[3;7Htext \xe9 \u4e2d\r\n"
               "\x1b[38;2;1;2;3m\x1b[38:5:9mcolor\x1b[0m\x1b[K\x1b[2 q\x1b7\x1b8\x1b[?2004h\x1b[?1000h\x1b[?1006h"
               "\x1b]12;#ff8800\a\x1b]112\a").encode()
    assert fed(TF.Screen(), drawing, size) == drawing


def test_only_known_modes_and_bounded_counts_pass():
    screen = TF.Screen()
    assert screen.feed(b"\x1b[?1006;1005;2031h") == b"\x1b[?1006h"
    assert screen.feed(b"x\x1b[999999999b") == b"x\x1b[500b"
    assert screen.feed(b"\x1b[" + b"1;" * 200 + b"mok") == b"ok"


def test_repeated_characters_are_bounded_in_one_frame():
    screen = TF.Screen()
    got = screen.feed(b"x" + b"\x1b[9999b" * 1000)
    assert got == b"x" + b"\x1b[500b" * 200
    assert screen.feed(b"\x1b[3b\x1b[b\x1b[1;2b") == b"\x1b[3b\x1b[1b"


@pytest.mark.parametrize("address,kept", [("https://example.test/a", True), ("http://192.0.2.7/", True),
                                          ("javascript:alert(1)", False), ("file:///etc/hosts", False),
                                          ("https://example.test/a b", False)])
def test_a_link_is_only_to_the_web(address, kept):
    got = TF.Screen().feed(f"\x1b]8;id=1;{address}\x1b\\word\x1b]8;;\x1b\\".encode())
    opening = f"\x1b]8;;{address if kept else ''}\x1b\\".encode()
    assert got == opening + b"word\x1b]8;;\x1b\\"


def test_a_clipboard_write_passes_once_just_after_a_copy_and_without_control_characters():
    clock = Clock()
    screen = TF.Screen(clock)
    assert screen.feed(osc52("unasked")) == b""
    screen.copy_asked()
    clock.now += TF.COPY_S - 1
    assert screen.feed(osc52("a\tb\n\x1b[31mc\x07\x9b")) == b"\x1b]52;c;" + base64.b64encode(b"a\tb\n[31mc") + b"\a"
    assert screen.feed(osc52("a second one")) == b""
    screen.copy_asked()
    clock.now += TF.COPY_S + 1
    assert screen.feed(osc52("too late")) == b""
    screen.copy_asked()
    assert screen.feed(osc52("x" * (TF.CLIP_MAX + 1))) == b""
    assert screen.feed(b"\x1b]52;;not base64!\a") == b""


LEFT_DOWN, DRAG, LEFT_UP = b"\x1b[<0;3;4M", b"\x1b[<32;9;4M", b"\x1b[<0;9;4m"


def test_a_drag_and_a_double_click_are_copies_and_a_click_is_not():
    clock = Clock()
    gestures = TF.Gestures(b"\x01", clock)
    assert not gestures.saw(LEFT_DOWN) and not gestures.saw(b"\x1b[<0;3;4m")
    clock.now += 2
    assert not gestures.saw(LEFT_DOWN) and not gestures.saw(DRAG) and gestures.saw(LEFT_UP)
    clock.now += 2
    click = b"\x1b[<0;5;5M\x1b[<0;5;5m"
    assert not gestures.saw(click) and gestures.saw(click)


def test_a_copy_key_counts_only_in_copy_mode_the_user_opened():
    for typed in (b"\r", b"y", b"words", b"\x1b[200~y\r\x1b[201~"):
        assert not TF.Gestures(b"\x01").saw(typed), typed
    gestures = TF.Gestures(b"\x01")
    assert not any(gestures.saw(x) for x in (b"\x01", b"[", b"k", b" ", b"j"))
    assert gestures.saw(b"\r") and not gestures.saw(b"\r")
    wheeled = TF.Gestures(b"\x01")         # the pane's program may have taken the wheel: no copy mode is known
    assert not any(wheeled.saw(x) for x in (b"\x1b[<64;3;4M", b"\r", b"y"))
    other = TF.Gestures(b"\x01")           # another control key is not this machine's prefix
    assert not any(other.saw(x) for x in (b"\x02", b"[", b"y"))
    left = TF.Gestures(b"\x01")            # typed something no copy mode takes: it is not in copy mode
    assert not any(left.saw(x) for x in (b"\x01", b"[", b"z", b"y"))
