import asyncio
from pathlib import Path

import pytest

from sala_web import tmuxio
from sala_web.config import Settings

FIX = Path(__file__).parent / "fixtures"
RULE = "\x1b[38;5;244m" + "─" * 60 + "\x1b[39m"


def test_probe_empty_box_with_dim_placeholder():
    state, shown = tmuxio.input_box((FIX / "capture-empty.txt").read_text())
    assert state == "empty"
    assert "Try" in shown  # the placeholder is visible but dim


def test_probe_box_with_image_chips_and_text():
    cap = (FIX / "capture-content.txt").read_text()
    assert tmuxio.input_box(cap) == ("text", "[Image #4] [Image #5] typed")
    assert tmuxio.count_chips(cap) == 2


def test_fleet_busy_pane_empty_box_below_spinner_and_above_agent_list():
    assert tmuxio.input_box((FIX / "capture-fleet-busy.txt").read_text())[0] == "empty"


def test_no_box_when_a_dialog_is_open():
    cap = "\n".join([RULE, " Do you want to proceed?", " ❯ 1. Yes", "   2. No", ""])
    assert tmuxio.input_box(cap)[0] == "missing"


def test_multiline_input_counts_as_text():
    cap = "\n".join(["old output", RULE, "\x1b[39m❯ first", "  second", RULE, "  footer"])
    assert tmuxio.input_box(cap) == ("text", "first\n  second")


def test_last_box_wins_over_earlier_prompt_lines():
    cap = "\n".join([RULE, "❯ earlier prompt", RULE, "answer", RULE, "❯ ", RULE])
    assert tmuxio.input_box(cap)[0] == "empty"


def test_rule_with_label_is_still_a_rule():
    assert tmuxio._is_rule("─" * 40 + " sala-web " + "─" * 4)


def test_extended_colour_params_do_not_toggle_dim():
    # 38;5;2 is a colour, not "dim" (2)
    runs = tmuxio._visible_runs("\x1b[38;5;2mx\x1b[2my\x1b[22mz")
    assert runs == [("x", False), ("y", True), ("z", False)]


def test_dialog_options_from_a_permission_prompt():
    # the numbered list in Claude's reply above the rule is not the dialog
    options, text = tmuxio.dialog((FIX / "capture-dialog.txt").read_text())
    assert options == ["1", "2", "3", "4"]
    assert text.startswith("Read outside the working directories") and "First, the service file" not in text


def test_dialog_options_from_a_menu_with_the_focus_below_option_1():
    # captured from Claude Code 2.1.296's /model menu: "❯ 2." focused, wrapped description lines between options
    assert tmuxio.dialog((FIX / "capture-menu.txt").read_text())[0] == ["1", "2", "3", "4", "5"]


def test_no_dialog_where_an_input_box_or_a_plain_list_shows():
    for name in ("capture-empty.txt", "capture-content.txt", "capture-fleet-busy.txt"):
        assert tmuxio.dialog((FIX / name).read_text()) == ([], "")
    # a numbered list without a focused "❯ N." line is Claude's output, not a dialog
    assert tmuxio.dialog("\n".join([RULE, " 1. Yes", " 2. No", ""])) == ([], "")
    # a focused line whose numbering does not count up from 1 is not one either
    assert tmuxio.dialog("\n".join([RULE, " ❯ 2. Yes", "   3. No"])) == ([], "")


def test_dialog_inside_a_box_and_its_text_tells_two_dialogs_apart():
    a = "\n".join(["╭" + "─" * 40 + "╮", "│ Read /etc/a?          │", "│ ❯ 1. Yes               │",
                   "│   2. No                │", "╰" + "─" * 40 + "╯"])
    b = a.replace("/etc/a", "/etc/b")
    assert tmuxio.dialog(a)[0] == ["1", "2"]
    assert tmuxio.dialog(a)[1] != tmuxio.dialog(b)[1]
    # the focus moving does not make it another dialog
    assert tmuxio.dialog(a)[1] == tmuxio.dialog(a.replace("❯ 1.", "  1.").replace("  2. No", "❯ 2. No"))[1]


def test_send_key_sends_only_a_digit_escape_down_enter_or_the_stop_keys_second_key():
    # (Ctrl-C, "C-c", is a key beyond a digit and Escape: the Stop button's second key; see test_bang_live.py. Down and Enter are a multi-select
    # question's: test_question_card.py)
    s = Settings(socket=FIX / "unused.sock", state_dir=FIX, claude_dir=FIX, tmux_socket_name="salaweb-pytest-unused")
    for key in ("Up", "Tab", "0", "10", "C-d", "C-C", "y", "enter"):
        with pytest.raises(tmuxio.TmuxError, match="refusing"):
            asyncio.run(tmuxio.send_key(s, "%1", key))


# --- the narrow pane: the session name in the rule above the box (50 columns) -------------------------------------

NARROW = (FIX / "capture-narrow-name-rule.txt").read_text()


def test_narrow_pane_rule_with_a_23_char_session_name_is_a_rule():
    top = next(ln for ln in NARROW.split("\n") if "demo-builder-side-oak02" in ln)
    s = tmuxio.plain(top)
    assert len(s) == 50 and s.count("─") / len(s) < 0.6  # under the plain rule's 60%: the old test missed it
    assert tmuxio._is_rule(top)


def test_narrow_pane_idle_box_is_found_empty():
    assert tmuxio.input_box(NARROW)[0] == "empty"
    assert tmuxio.input_box(NARROW.replace('\x1b[2mTry "fix lint errors"\x1b[0m', "draft"))[0] == "text"


def test_narrow_pane_dialog_top_rule_with_a_name_bounds_the_dialog():
    cap = "\n".join(["1. an earlier list item", "2. another", NARROW.split("\n")[4], " Do you want to proceed?",
                     " ❯ 1. Yes", "   2. No", ""])
    options, text = tmuxio.dialog(cap)
    assert options == ["1", "2"] and "earlier list" not in text


@pytest.mark.parametrize("line", [
    "── a sentence of ordinary prose that runs on and on ──",      # the label is too long to be a name
    "─" * 15 + " " + "word " * 8 + "w " + "─" * 15,                 # long label, and rules over 40% of the line
    "Summary of results ──────────────",                             # no rule characters at the start
    "────────────────── trailing words and more",                    # none at the end
    "─ ─ ─ ─ ─ ─ ─ ─ ─ ─",                                           # runs under 3 characters
    "┌─ Name ─┬─ Value ─┬─ Notes ─┐",                                # a table border starts with a corner
    "├─ Name ─┼─ Value ─┼─ Notes ─┤",
    "plain text with a ── in the middle ── of it, no rule at all",
    "── note ─",                                                      # too short, and a run of only 2 at the start
    "─── see the notes below, they matter a lot to us ─",            # prose with a few dashes: under 40% rule characters
    "─── a heading that ends in a dash and has words ─",
    "──── a label that is far too long to be a session name ─",      # label over 40 characters
])
def test_ordinary_text_and_table_borders_are_not_rules(line):
    assert not tmuxio._is_rule(line)


def test_text_line_between_prose_does_not_make_a_box():
    cap = "\n".join(["── a sentence of ordinary prose that runs on and on ──", "❯ not a box", "output"])
    assert tmuxio.input_box(cap) == ("missing", "")


# --- shell mode: "!" where "❯" stood ------------------------------------------------------------------------------

SHELL = (FIX / "capture-shell-mode.txt").read_text()
SHELL_EMPTY = (FIX / "capture-shell-mode-empty.txt").read_text()


def test_shell_mode_box_is_found_with_its_text():
    assert tmuxio.input_box(SHELL) == ("text", "ls -la /tmp")
    assert tmuxio.shell_mode(SHELL)


def test_shell_mode_box_with_nothing_typed_is_empty():
    assert tmuxio.input_box(SHELL_EMPTY) == ("empty", "")
    assert tmuxio.shell_mode(SHELL_EMPTY)


def test_prompt_box_is_not_shell_mode():
    assert not tmuxio.shell_mode(NARROW)
    assert not tmuxio.shell_mode((FIX / "capture-empty.txt").read_text())
    assert not tmuxio.shell_mode("no box here")


def test_chips_are_counted_in_a_shell_mode_box_too():
    cap = SHELL.replace("ls -la /tmp", "[Image #1] [Image #2]")
    assert tmuxio.count_chips(cap) == 2
    assert tmuxio.count_chips(NARROW) == 0


def test_footer_hint_under_a_prompt_box_is_not_a_shell_mode_box():
    # "! for bash mode" sits under every empty box and starts with "!", but it has no bottom rule below it
    cap = NARROW.replace("(shift+tab to cycle)", "(shift+tab to cycle)\n  ! for bash mode")
    assert tmuxio.input_box(cap)[0] == "empty" and not tmuxio.shell_mode(cap)
    chips = cap.replace('\x1b[2mTry "fix lint errors"\x1b[0m', "[Image #3] hi")
    assert tmuxio.count_chips(chips) == 1


# --- the real 50-column capture of app-main: one trailing rule character after the label ----------------------------

REAL50 = (FIX / "capture-narrow-app-main-50col.txt").read_text()


def test_real_50col_rule_with_one_trailing_rule_character_is_a_rule():
    top = next(ln for ln in REAL50.split("\n") if "app-main" in ln and "─" in ln)
    assert tmuxio.plain(top) == "─" * 39 + " app-main ─"
    assert tmuxio._is_rule(top)


def test_real_50col_capture_box_is_found_empty():
    assert tmuxio.input_box(REAL50) == ("empty", "")
    assert not tmuxio.shell_mode(REAL50)
    assert tmuxio.count_chips(REAL50) == 0


def test_real_50col_capture_with_text_typed_is_text():
    typed = REAL50.replace("\x1b[39m❯\xa0\n", "\x1b[39m❯\xa0hello\n")
    assert typed != REAL50
    assert tmuxio.input_box(typed) == ("text", "hello")
    assert tmuxio.count_chips(typed.replace("hello", "[Image #1]")) == 1


@pytest.mark.parametrize("line", [
    "─" * 25 + " name ─",                  # the real shape, a short label: still a rule
    "─" * 12 + " a label ─",
    "─" * 34 + " app-main ──",
])
def test_one_trailing_rule_character_is_enough(line):
    assert tmuxio._is_rule(line)


# --- two labels in the top rule: "↑ N more" and the session name, as Claude Code draws a long message's box ---------

NAMES = ["demo-ui-panel", "demo-builder-multiuser-ab", "n" * 39 + "x", "long-" * 11]  # 13, 25, 40 and 55 characters


def _two_labels(width: int, name: str, more: str = "↑ 1 more") -> str | None:
    """The top rule at `width` columns: rule, " ↑ 1 more ", rule, " name ", rule. None when the labels do not fit the
    width (the shortest rule around them is 3 + 2 + 1 characters)."""
    r = width - len(f" {more} ") - len(f" {name} ")
    if r < 6:
        return None
    j, m = max(1, r // 4), max(2, r // 4)
    line = "─" * (r - j - m) + f" {more} " + "─" * m + f" {name} " + "─" * j
    assert len(line) == width
    return line


@pytest.mark.parametrize("width", [60, 80, 100])
@pytest.mark.parametrize("name", NAMES)
def test_top_rule_with_the_more_label_and_a_session_name_is_a_rule(width, name):
    line = _two_labels(width, name)
    if line is None:
        pytest.skip("the labels do not fit this width")
    assert tmuxio._is_rule("\x1b[38;5;244m" + line + "\x1b[39m")


@pytest.mark.parametrize("width", [60, 80, 100])
@pytest.mark.parametrize("name", NAMES)
def test_box_with_a_two_label_top_rule_is_found(width, name):
    # before: "missing", and a send was refused with "no input box in the pane" although the text was pasted
    top = _two_labels(width, name)
    if top is None:
        pytest.skip("the labels do not fit this width")
    cap = "\n".join(["old output", top, "❯ ", "─" * width, "  ? for shortcuts"])
    assert tmuxio.input_box(cap)[0] == "text"  # a box that says "↑ 1 more" holds text, as for any scrolled box
    bottom = _two_labels(width, name, "↓ 1 more")  # the bottom rule of a box with more lines below the view
    cap = "\n".join(["old output", "─" * width, "❯ first", "  second", bottom, "  footer"])
    assert tmuxio.input_box(cap) == ("text", "first\n  second")


@pytest.mark.parametrize("width", [60, 80, 100])
def test_every_name_of_1_to_60_characters_that_fits_the_width_is_found(width):
    # a name of 60 characters does not fit 60 columns beside "↑ 1 more": Claude Code cannot draw it whole, so no line is made
    fitted = 0
    for n in range(1, 61):
        top = _two_labels(width, "a" + "-b" * ((n - 1) // 2) + "c" * ((n - 1) % 2))
        if top is None:
            continue
        fitted += 1
        assert tmuxio._is_rule(top), top
        assert tmuxio.input_box("\n".join([top, "❯ ", "─" * width, "  footer"]))[0] == "text", top
    assert fitted >= 42


def test_two_label_rule_with_a_down_label_and_the_name_is_a_rule():
    assert tmuxio._is_rule("─" * 20 + " ↓ 2 more " + "─" * 20 + " demo-builder " + "─" * 10)


@pytest.mark.parametrize("line", [
    "see ─ the docs ─ for more",                                      # prose that holds a few rule characters
    "see ── the docs ── for more text here",
    "|---|---|---|",                                                  # a markdown table separator
    "| --- | --- |",
    "|:---|:---:|---:|",
    "─── a ──",                                                        # 8 characters
    "─── a ───",                                                       # 9 characters
    "── ↑ 1 more ──── name ──",                                        # a run of only 2 at the start
    "──── ↑ 1 more ──── name",                                         # none at the end
    "──── ↑ 1 more ─ name ──",                                         # a single rule character between the labels
    "──── ↑ 1 more ──── name ──── and ──── then ──── more ─",          # four labels
    "──── see the notes below, they matter a lot to us ──── name ──",  # a long label that is not one word
    "──── ↑ 1 more ──── name with spaces that is far too long to be one ──",
    "──── ↑ 1 more ──── " + "x" * 70 + " ──",                          # one word, but longer than any session name
])
def test_prose_table_separators_and_malformed_rules_are_not_rules(line):
    assert not tmuxio._is_rule(line)


# --- a box scrolled past its glyph line: "↑ N more" in the top rule, no "❯" line in view ---------------------------

def _more(label: str, width: int = 60) -> str:
    """A rule that carries a label, as Claude Code draws "──── ↑ 1 more ────"."""
    side = "─" * ((width - len(label) - 2) // 2)
    return f"\x1b[38;5;244m{side} {label} {side}\x1b[39m"


SCROLLED = "\n".join(["old output", _more("↑ 1 more"), "  second line", "  third line", "  fourth line", RULE,
                      "  ? for shortcuts"])


def test_scrolled_box_reads_as_text_with_the_visible_lines():
    assert tmuxio.input_box(SCROLLED) == ("text", "second line\n  third line\n  fourth line")


def test_scrolled_box_with_the_glyph_line_in_view_and_more_below_is_text():
    cap = "\n".join(["old output", RULE, "❯ first", "  second", _more("↓ 2 more"), "  footer"])
    assert tmuxio.input_box(cap) == ("text", "first\n  second")
    assert tmuxio._is_rule(_more("↓ 2 more"))


def test_scrolled_box_with_a_label_on_both_rules():
    cap = "\n".join(["out", _more("↑ 3 more"), "  middle", _more("↓ 1 more"), "  footer"])
    assert tmuxio.input_box(cap) == ("text", "middle")


def test_scrolled_box_text_is_text_even_when_dim():
    cap = "\n".join([_more("↑ 1 more"), "\x1b[2m  dim continuation\x1b[0m", RULE])
    assert tmuxio.input_box(cap)[0] == "text"


def test_scrolled_box_with_a_short_lead_rule_and_two_digit_count():
    cap = "\n".join(["out", "─── ↑ 12 more " + "─" * 30, "  tail", "─" * 40])
    assert tmuxio.input_box(cap) == ("text", "tail")


def test_last_box_wins_when_the_scrolled_one_is_the_older():
    cap = "\n".join([_more("↑ 1 more"), "  tail", RULE, "answer", RULE, "❯ ", RULE])
    assert tmuxio.input_box(cap)[0] == "empty"
    cap = "\n".join([RULE, "❯ ", RULE, "answer", _more("↑ 1 more"), "  tail", RULE])
    assert tmuxio.input_box(cap) == ("text", "tail")


@pytest.mark.parametrize("label", [
    "trailing words and more",   # the existing rule fixture's kind of label: the word "more" alone is no indicator
    "more",
    "1 more",                    # no arrow
    "↑ more",               # no count
    "see ↑ about more",
    "→ 3 more",             # another arrow
])
def test_an_ordinary_label_over_text_is_not_a_box(label):
    cap = "\n".join(["out", _more(label), "  some text", RULE, "  footer"])
    assert tmuxio.input_box(cap) == ("missing", "")
    assert tmuxio.count_chips(cap) == 0


def test_the_indicator_without_a_bottom_rule_is_not_a_box():
    cap = "\n".join(["out", _more("↑ 1 more"), "  text", "  more text"])
    assert tmuxio.input_box(cap) == ("missing", "")
    assert not tmuxio.shell_mode(cap) and tmuxio.count_chips(cap) == 0


def test_the_indicator_over_two_adjacent_rules_is_not_a_box():
    assert tmuxio.input_box("\n".join([_more("↑ 1 more"), RULE, "footer"]))[0] == "missing"


def test_a_dialog_under_an_indicator_less_rule_is_still_no_box():
    cap = "\n".join(["out", _more("trailing words and more"), " Do you want to proceed?", " ❯ 1. Yes", "   2. No", ""])
    assert tmuxio.input_box(cap)[0] == "missing"


def test_shell_mode_and_chips_are_unchanged_by_the_scrolled_box_rule():
    assert not tmuxio.shell_mode(SCROLLED)  # the glyph line is out of view: nothing says it is shell mode
    assert tmuxio.shell_mode(SHELL) and not tmuxio.shell_mode(NARROW)
    chips = "\n".join(["out", _more("↑ 1 more"), "  [Image #1] and [Image #2]", RULE])
    assert tmuxio.count_chips(chips) == 2
    assert tmuxio.count_chips(SCROLLED) == 0


def test_a_continuation_line_that_starts_with_a_glyph_is_not_the_glyph_line_of_a_scrolled_box():
    cap = "\n".join(["out", _more("↑ 1 more"), "! looks like shell mode", "  more", RULE])
    assert tmuxio.input_box(cap) == ("text", "! looks like shell mode\n  more")
    assert not tmuxio.shell_mode(cap)


MSG = "line one\nline two is a little longer\nline three\nline four\nline five\nline six"
TAIL = "  line two is a little longer\n  line three\n  line four\n  line five\n  line six"
HEAD = "line one\n  line two is a little longer"
MIDDLE = "line two is a little longer\n  line three\n  line four"


def test_retry_matches_the_message_or_a_long_enough_part_of_it():
    assert tmuxio.retry_matches(MSG, MSG)
    assert tmuxio.retry_matches("line one line two is a little longer line three line four line five line six", MSG)
    assert tmuxio.retry_matches(TAIL, MSG, above=True)  # scrolled: its first lines are out of view
    assert tmuxio.retry_matches(HEAD, MSG, below=True)  # cut off below
    assert tmuxio.retry_matches("line one line two is a lit\ntle longer", MSG, below=True)  # wrapped in the middle of a word
    assert tmuxio.retry_matches(MIDDLE, MSG, above=True, below=True)
    assert not tmuxio.retry_matches("line six", MSG, above=True)  # a short tail proves nothing
    assert not tmuxio.retry_matches("line one", MSG, below=True)  # nor a short head
    assert not tmuxio.retry_matches("something the owner typed", MSG)
    assert not tmuxio.retry_matches("something the owner typed", MSG, above=True, below=True)
    assert not tmuxio.retry_matches("", MSG) and not tmuxio.retry_matches(MSG, "")
    assert not tmuxio.retry_matches(MSG + " and more", MSG)


def test_a_fully_visible_box_that_is_part_of_the_message_is_never_the_message():
    # the owner's own text, a head of the retried message, in a box that hides nothing: submitting it would send
    # something that is not the retried message
    assert not tmuxio.retry_matches("deploy to production", "deploy to production after approval")
    assert not tmuxio.retry_matches("production after approval", "deploy to production after approval")
    assert not tmuxio.retry_matches(HEAD, MSG) and not tmuxio.retry_matches(TAIL, MSG)
    assert not tmuxio.retry_matches(MIDDLE, MSG)
    assert not tmuxio.retry_matches("deploy to production", "deploy to production after approval", above=True)
    assert not tmuxio.retry_matches("deploy to production", "deploy to production after approval", below=False)
    # the same text on the side the box says is hidden is a part of a message cut off there
    assert tmuxio.retry_matches("deploy to production", "deploy to production after approval", below=True)
    assert tmuxio.retry_matches("production after approval", "deploy to production after approval", above=True)


def test_a_part_counts_only_on_the_side_the_box_says_is_hidden():
    assert tmuxio.retry_matches(TAIL, MSG, above=True) and not tmuxio.retry_matches(TAIL, MSG, below=True)
    assert tmuxio.retry_matches(HEAD, MSG, below=True) and not tmuxio.retry_matches(HEAD, MSG, above=True)
    assert not tmuxio.retry_matches(TAIL, MSG) and not tmuxio.retry_matches(HEAD, MSG)
    # a middle slice needs both labels; the label of one side does not make it a head or a tail
    assert tmuxio.retry_matches(MIDDLE, MSG, above=True, below=True)
    assert not tmuxio.retry_matches(MIDDLE, MSG, above=True) and not tmuxio.retry_matches(MIDDLE, MSG, below=True)
    # equal text needs no label, with or without them
    assert tmuxio.retry_matches(MSG, MSG, above=True) and tmuxio.retry_matches(MSG, MSG, above=True, below=True)


def test_box_hidden_reads_the_rules_of_the_box_input_box_reads():
    assert tmuxio.box_hidden(SCROLLED) == (True, False)
    assert tmuxio.box_hidden("\n".join(["old output", RULE, "❯ first", "  second", _more("↓ 2 more"), "  footer"])) == (False, True)
    assert tmuxio.box_hidden("\n".join(["out", _more("↑ 3 more"), "  middle", _more("↓ 1 more"), "  footer"])) == (True, True)
    assert tmuxio.box_hidden("\n".join(["out", RULE, "❯ whole", RULE])) == (False, False)
    assert tmuxio.box_hidden("some output\nno box here\n") == (False, False)
    # a label on a rule of another, earlier box in the pane is not the box's own
    cap = "\n".join([_more("↑ 1 more"), "  old tail", RULE, "answer", RULE, "❯ whole", RULE, "  footer"])
    assert tmuxio.box_hidden(cap) == (False, False)
    cap = "\n".join([RULE, "❯ whole", _more("↓ 1 more"), "answer", RULE, "❯ ", RULE])
    assert tmuxio.box_hidden(cap) == (False, False)


PLACEHOLDER = "Once fixed, resend your message"


@pytest.mark.parametrize("box_line", [
    # the capture as tmux writes it: a reverse-video cursor cell, then the dim rest after a combined reset-and-dim
    "\x1b[39m❯ \x1b[7mO\x1b[0;2mnce fixed, resend your message\x1b[0m",
    "\x1b[39m❯ \x1b[7mO\x1b[27m\x1b[2mnce fixed, resend your message\x1b[22m",
    "\x1b[39m❯ \x1b[7mO\x1b[0m\x1b[2mnce fixed, resend your message\x1b[0m",
    "\x1b[39m❯ \x1b[2;7mO\x1b[0;2mnce fixed, resend your message\x1b[0m",
])
def test_the_placeholder_with_a_cursor_cell_counts_as_empty(box_line):
    cap = "\n".join(["old output", RULE, box_line, RULE, "  footer"])
    assert tmuxio.input_box(cap) == ("empty", PLACEHOLDER)


def test_a_cursor_after_or_inside_typed_text_is_still_text():
    after = "\n".join([RULE, "\x1b[39m❯ my note\x1b[7m \x1b[0m", RULE])
    inside = "\n".join([RULE, "\x1b[39m❯ my \x1b[7mn\x1b[0mote", RULE])
    assert tmuxio.input_box(after)[0] == "text"
    assert tmuxio.input_box(inside) == ("text", "my note")


# ---- overlay: what the screen positively shows over the prompt box (captured from Claude Code 2.1.332 in a real pane) ------------------

@pytest.mark.parametrize("name", ["capture-overlay-model-picker.txt", "capture-overlay-history-search.txt",
                                  "capture-overlay-transcript.txt", "capture-dialog.txt", "capture-menu.txt"])
def test_overlay_is_seen_for_a_picker_a_search_a_transcript_a_dialog_and_a_menu(name):
    assert tmuxio.overlay((FIX / name).read_text()) is True


@pytest.mark.parametrize("name", ["capture-empty.txt", "capture-content.txt", "capture-fleet-busy.txt", "capture-shell-mode.txt",
                                  "capture-shell-mode-empty.txt", "capture-narrow-name-rule.txt", "capture-narrow-app-main-50col.txt"])
def test_overlay_is_not_seen_for_any_screen_of_a_prompt_box(name):
    assert tmuxio.overlay((FIX / name).read_text()) is False


def test_overlay_is_not_seen_where_no_box_can_be_found_and_nothing_is_drawn_over_it():
    assert tmuxio.overlay("working on something, no box on this screen\n") is False
    assert tmuxio.overlay("") is False


def test_overlay_ignores_a_numbered_message_above_a_box_and_a_footer_quoted_higher_up():
    quoted = "\n".join(["❯ 1. fix this", "  2. and that", "● done", RULE, "❯ ", RULE, "  auto mode on", ""])
    assert tmuxio.dialog(quoted)[0] == ["1", "2"]          # the dialog reader alone is fooled: the rules below the list tell
    assert tmuxio.overlay(quoted) is False
    higher = "\n".join(["a line that says Esc to cancel", "and Showing detailed transcript", RULE, "❯ ", RULE, "  auto mode on", ""])
    assert tmuxio.overlay(higher) is False


def test_overlay_footer_on_a_narrow_pane_runs_onto_two_lines():
    assert tmuxio.overlay("\n".join(["  Search prompts", "  ctrl+s to change scope · Esc", "  to cancel", ""])) is True


LONG_TITLES = [
    "Invented title: tidy the orchard ledger and recount every basket before the autumn fair opens",
    "\uac00\uc0c1\uc758 \uc81c\ubaa9 \uacfc\uc218\uc6d0 \uc7a5\ubd80\ub97c \uc815\ub9ac\ud558\uace0 "
    "\uac00\uc744 \uc7a5\ud130 \uc804\uc5d0 \ubc14\uad6c\ub2c8\ub97c \ub2e4\uc2dc \uc138\uae30 "
    "\uadf8\ub9ac\uace0 \uacb0\uacfc\ub97c \ubcbd\uc5d0 \ubd99\uc774\uae30 \uae4c\uc9c0",
]


def _titled_box(top: str, bottom: str = "─" * 60, prompt: str = "❯\u00a0") -> str:
    return "\n".join(["● old output", top, prompt, bottom, "  esc to interrupt"])


@pytest.mark.parametrize("title", LONG_TITLES, ids=["english", "korean"])
@pytest.mark.parametrize("lead", [3, 8, 70])
def test_a_box_under_a_long_session_title_is_found_at_any_width(title, lead):
    top = "─" * lead + f" {title} ──"
    assert tmuxio.input_box(_titled_box(top)) == ("empty", "")
    assert tmuxio.input_box(_titled_box(top, prompt="❯ typed")) == ("text", "typed")
    queued = "❯\u00a0\x1b[2mPress up to edit queued messages\x1b[0m"
    assert tmuxio.input_box(_titled_box(top, prompt=queued))[0] == "empty"
    assert tmuxio.shell_mode(_titled_box(top, prompt="! ls"))
    assert tmuxio.count_chips(_titled_box(top, prompt="❯ [Image #1]")) == 1


@pytest.mark.parametrize("cap", [
    "\n".join(["─── " + LONG_TITLES[0] + " ──", "plain output", "─" * 60]),  # no prompt line under it
    # output, not the box's rows
    "\n".join(["─── " + LONG_TITLES[0] + " ──", "❯ an earlier prompt", "● a reply", "─" * 60]),
    "\n".join(["─── " + LONG_TITLES[0] + " ──", "❯ ", "  footer"]),  # nothing closes it
    "\n".join(["  ─── " + LONG_TITLES[0] + " ──", "❯ ", "─" * 60]),  # an indented output line
], ids=["no-prompt", "output-inside", "no-bottom", "indented"])
def test_a_long_labelled_line_anywhere_else_is_not_a_rule(cap):
    assert tmuxio.input_box(cap) == ("missing", "")


@pytest.mark.parametrize("esc", ["Esc to cancel", "esc to cancel"])
def test_a_question_with_a_rule_under_its_options_is_a_card_by_its_footer(esc):
    """The last option of a question stands under a rule, so only the footer says a dialog is open; Claude Code 2.1.358
    writes footers in lower case."""
    rule = "─" * 60
    screen = (f"{rule}\n ☐ Pick\n\nWhich one?\n\n❯ 1. Alpha\n  2. Beta\n  3. Type something.\n{rule}\n"
              f"  4. Chat about this\n\nEnter to select · ↑/↓ to navigate · {esc}\n")
    got = tmuxio.card(screen, vm=True)
    assert got and [o["label"] for o in got["options"]][:2] == ["Alpha", "Beta"], got
    # a session of this machine is read by the capitalised footer alone
    assert (tmuxio.card(screen) is not None) == esc.startswith("E")


@pytest.mark.parametrize("name",["ada", "a session title with many words that leaves a short rule"])
@pytest.mark.parametrize("footer", ["tab to amend · esc to cancel", "Esc to cancel · Tab to amend · ctrl+e to explain"])
def test_a_named_session_s_permission_dialog_is_a_card(name, footer):
    """Claude Code 2.1.358 draws a named session's name in a rule under a permission dialog: no prompt box is there."""
    rule = "─" * 60
    screen = (f"● Removing scratch\n\n{rule}\n Bash command\n\n   rm -r ./scratch\n\n Do you want to proceed?\n"
              f" ❯ 1. Yes\n   2. No\n\n {footer}\n{'─' * 12} {name} ─\n\n")
    got = tmuxio.card(screen, vm=True)
    assert got and [o["label"] for o in got["options"]] == ["Yes", "No"], got


def test_a_titled_rule_under_a_dialog_is_looked_past_for_a_vm_alone():
    screen = f"{'─' * 60}\n Do you want to proceed?\n ❯ 1. Yes\n   2. No\n\n Esc to cancel\n{'─' * 12} ada ─\n"
    assert tmuxio.overlay(screen, vm=True)
    assert not tmuxio.overlay(screen)
    assert tmuxio.card(screen) is None


@pytest.mark.parametrize("top",["─" * 60, "─" * 40 + " ada ──"], ids=["plain-top", "titled-top"])
@pytest.mark.parametrize("bottom", ["─" * 60, "─" * 40 + " ada ──",
                                    "──── a session title with many words that leaves a short rule ─"],
                         ids=["plain-bottom", "named-bottom", "long-title-bottom"])
@pytest.mark.parametrize("draft", ["❯ 1. fix this", "❯ 1. fix this\n  2. then that"], ids=["one-line", "two-lines"])
def test_a_numbered_draft_in_a_prompt_box_with_a_blank_footer_is_no_dialog(top, bottom, draft):
    """A rule that closes the screen is the prompt box's own bottom rule when no dialog footer stands above it: a card
    here would let a tap type a digit into the session."""
    screen = f"● Done.\n\n{top}\n{draft}\n{bottom}\n\n\n"
    assert not tmuxio.overlay(screen, vm=True)
    assert tmuxio.card(screen, vm=True) is None


@pytest.mark.parametrize("footer", ["", "  ? for shortcuts"], ids=["blank", "hint"])
def test_a_draft_that_ends_in_a_footer_s_words_is_no_overlay(footer):
    rule = "─" * 60
    screen = f"● Done.\n\n{rule}\n❯ 1. press esc to cancel\n{'─' * 40} ada ──\n{footer}\n"
    assert not tmuxio.overlay(screen, vm=True)
