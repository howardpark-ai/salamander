"""What a page's terminal sends and which tmux commands it becomes (termkeys.py, farterm.Attached.type). Pure: tmux is a
recorder, nothing is started."""

from __future__ import annotations

import asyncio

import pytest

from sala_web import farterm as FT
from sala_web import termkeys as TK

A, B = b"\x01", b"\x02"
BOX = TK.Box(0, 0, 80, 23)


def test_keys_pastes_and_mouse_reports_are_told_apart():
    got = list(TK.tokens(b"a\x1b[A\x1bOB\x1b[1;5C\x1b[3~\x1b[Z\x1bx\x1b[200~p\rq\x1b[201~\x1b[<0;3;4M\x1b"))
    assert got == [TK.Key(b"a"), TK.Key(b"\x1b[A", "Up"), TK.Key(b"\x1bOB", "Down"), TK.Key(b"\x1b[1;5C", "C-Right"),
                   TK.Key(b"\x1b[3~", "DC"), TK.Key(b"\x1b[Z", "BTab"), TK.Key(b"\x1bx"), TK.Paste(b"p\rq"),
                   TK.Mouse(0, 3, 4, True), TK.Key(b"\x1b")]


def test_focus_reports_and_answers_to_queries_are_nobody_s_keys():
    assert list(TK.tokens(b"\x1b[I\x1b[O\x1b[?1;2c\x1b[>0;276;0c\x1b[M !!")) == []


@pytest.mark.parametrize("name,sent", [("C-a", A), ("C-b", B), ("C-Space", None), ("M-a", None), ("`", None),
                                       ("C-a; kill-server", None), ("", None), (7, None), (None, None)])
def test_a_prefix_is_one_control_letter_or_nothing(name, sent):
    assert TK.prefix_byte(name) == sent


def test_the_mouse_reaches_the_client_only_inside_the_pane():
    box = TK.Box(10, 0, 40, 10)
    gate = TK.MouseGate()
    assert gate.report(TK.Mouse(64, 20, 5, True), box) == b"\x1b[<64;20;5M"
    assert gate.report(TK.Mouse(64, 20, 11, True), box) is None          # the status line
    assert gate.report(TK.Mouse(0, 5, 5, True), box) is None             # another pane
    assert gate.report(TK.Mouse(32, 20, 5, True), box) is None           # its drag
    for button in (1, 2, 66, 128, 35):                                   # middle, right, sideways, extra, mere motion
        assert gate.report(TK.Mouse(button, 20, 5, True), box) is None, button
    assert gate.report(TK.Mouse(16, 11, 1, True), box) == b"\x1b[<0;11;1M"       # Ctrl is taken off
    assert gate.report(TK.Mouse(32, 80, 24, True), box) == b"\x1b[<32;50;10M"    # held at the pane's edge
    assert gate.report(TK.Mouse(0, 1, 24, False), box) == b"\x1b[<0;11;10m"
    assert gate.report(TK.Mouse(0, 20, 5, False), box) is None


def typed(monkeypatch, data: list[bytes], prefix: bytes | None, mode: str = "") -> list[tuple]:
    """The tmux commands the inputs `data` become for a pane "%1", and its pastes."""
    ran: list[tuple] = []

    async def run(settings, *args, **kwargs):
        ran.append(args)
        return ""

    async def paste(settings, pane, text):
        ran.append(("paste", pane, text))

    client = FT.Attached(None, "$0", "%1", prefix)

    async def state():
        return FT.State("$0", "%1", mode, BOX, True)

    monkeypatch.setattr(FT.T, "run_tmux", run)
    monkeypatch.setattr(FT.T, "paste", paste)
    monkeypatch.setattr(client, "state", state)

    async def go():
        for one in data:
            assert await client.type(one)

    asyncio.run(go())
    return ran


def sent(*args: str) -> tuple:
    return ("send-keys", "-t", "%1", *args)


@pytest.mark.parametrize("prefix", [A, B], ids=["C-a", "C-b"])
def test_tmux_s_own_keys_become_no_tmux_command(monkeypatch, prefix):
    keys = [b"c", b"n", b"p", b"l", b"0", b"1", b"s", b"w", b"(", b")", b"L", b"&", b"x", b"%", b'"', b":", b"!", b"d"]
    assert typed(monkeypatch, [prefix + key for key in keys], prefix) == []
    assert typed(monkeypatch, [prefix, b"c", prefix, b"\x1b[A"], prefix) == []


@pytest.mark.parametrize("prefix,other", [(A, B), (B, A)], ids=["C-a", "C-b"])
def test_the_prefix_twice_and_the_other_control_key_reach_the_pane(monkeypatch, prefix, other):
    assert typed(monkeypatch, [prefix, prefix], prefix) == [sent("-H", f"{prefix[0]:02x}")]
    assert typed(monkeypatch, [other], prefix) == [sent("-H", f"{other[0]:02x}")]
    assert typed(monkeypatch, [prefix, b"["], prefix) == [("copy-mode", "-t", "%1")]


def test_with_no_prefix_to_answer_every_key_is_the_pane_s(monkeypatch):
    assert typed(monkeypatch, [A, B], None) == [sent("-H", "01"), sent("-H", "02")]


def test_keys_go_to_the_pane_and_a_paste_is_one_paste(monkeypatch):
    got = typed(monkeypatch, [b"ab\x1b[A\x1b[Zc", b"\x1b[200~one\rtwo\x01c\x1b[201~", b"x" * 2500], A)
    assert got[:5] == [sent("-H", "61", "62"), sent("--", "Up"), sent("--", "BTab"), sent("-H", "63"),
                       ("paste", "%1", "one\rtwo\x01c")]
    assert [len(x) - 4 for x in got[5:]] == [1000, 1000, 500]


def test_in_copy_mode_a_key_is_a_copy_command_or_nothing(monkeypatch):
    for key in (b":", b"/", b"?", b"f", b"F", b"t", b"#", b"*", b"r", b"P", b"D", b"A", b"o", b"\x1b[200~x\x1b[201~"):
        assert typed(monkeypatch, [key], A, "copy-mode") == [], key
    assert typed(monkeypatch, [b"k", b"\x1b[5~", b" ", b"\r"], A, "copy-mode") == [
        sent("-X", "cursor-up"), sent("-X", "page-up"), sent("-X", "begin-selection"),
        sent("-X", "copy-selection-and-cancel")]
    assert typed(monkeypatch, [B], A, "copy-mode") == [sent("-X", "page-up")]
    assert typed(monkeypatch, [A, b"c", A, b":"], A, "copy-mode") == []


@pytest.mark.parametrize("state", [("$1", "%1", ""), ("$0", "%2", ""), ("$0", "%1", "tree-mode")],
                         ids=["another-session", "another-pane", "a-chooser"])
def test_nothing_is_typed_once_the_client_shows_something_else(monkeypatch, state):
    ran: list = []

    async def run(settings, *args, **kwargs):
        ran.append(args)
        return ""

    client = FT.Attached(None, "$0", "%1", A)

    async def now():
        return FT.State(*state, BOX, True)

    monkeypatch.setattr(FT.T, "run_tmux", run)
    monkeypatch.setattr(client, "state", now)
    assert asyncio.run(client.type(b"words\r")) is False and ran == []


def test_a_list_clients_line_is_read_with_the_status_line_on_top():
    got = FT.read_state("77|$0|%1|copy-mode|40|0|40|22|||2|top|80|24|80|22")
    assert got == FT.State("$0", "%1", "copy-mode", TK.Box(40, 2, 40, 22), True)
    assert FT.read_state("77|$0|%1||0|0|80|23|||on|bottom|80|24|120|40").fits is False


@pytest.mark.parametrize("status,position,box,outside", [
    ("on", "bottom", TK.Box(0, 0, 80, 23), [24]),
    ("on", "top", TK.Box(0, 1, 80, 23), [1]),
    ("2", "bottom", TK.Box(0, 0, 80, 22), [23, 24]),
    ("2", "top", TK.Box(0, 2, 80, 22), [1, 2]),
    ("off", "bottom", TK.Box(0, 0, 80, 24), [25]),
], ids=["bottom", "top", "two-bottom", "two-top", "off"])
def test_a_window_larger_than_the_client_leaves_the_status_lines_outside_the_pane(status, position, box, outside):
    state = FT.read_state(f"77|$0|%1||0|0|120|40|0|5|{status}|{position}|80|24|120|40")
    assert state.box == box
    for row in outside:
        for button in (0, 64, 65):
            assert TK.MouseGate().report(TK.Mouse(button, 5, row, True), state.box) is None, (button, row)


def test_a_pane_wholly_out_of_view_gets_no_mouse_report():
    box = FT.read_state("77|$0|%1||0|30|80|10|0|0|on|top|80|24|80|40").box
    assert box.height == 0
    gate = TK.MouseGate()
    gate.held = True
    assert gate.report(TK.Mouse(32, 5, 1, True), box) is None
    assert gate.report(TK.Mouse(0, 5, 1, False), box) is None
