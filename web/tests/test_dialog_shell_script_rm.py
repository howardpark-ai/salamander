"""The card of the permission dialog Claude Code 2.1.337 draws for a `shell -c` script that runs rm and could not be checked.

The CLI cannot auto-allow that script, so a pane in bypassPermissions asks anyway, with a Bash dialog whose words are "This command passes a
shell -c script that runs rm, and Claude Code could not check the script for dangerous removals." and two options (no "don't ask again" row:
the check offers no rule to save). The screen in tests/fixtures/capture-dialog-shell-script-rm.txt follows the CLI's own strings and the
layout of the other Bash dialogs, with the status line and a running background agent drawn under it. Held here:
  - the dialog is a card, with its two real options as buttons, and its words name the dialog;
  - the same dialog is a card when the command is a script of several lines or the message wraps;
  - a screen where the prompt box is drawn under a numbered line is still no card (the owner's own "1. fix this").
"""

from pathlib import Path

from sala_web import tmuxio as T

FIX = Path(__file__).parent / "fixtures"
SHELL_RM = (FIX / "capture-dialog-shell-script-rm.txt").read_text()


def test_the_shell_script_rm_dialog_is_a_card_with_its_two_options():
    card = T.card(SHELL_RM)
    assert card is not None
    assert card["kind"] == "choice"
    assert [(o["n"], o["label"]) for o in card["options"]] == [(1, "Yes"), (2, "No")]
    assert "could not check the script for dangerous removals" in card["text"]
    assert card["focus"] == 1


def test_a_multi_line_script_does_not_break_the_card():
    script = "   set -e\n   R=/tmp/example/a\n   cd $R\n   rm -f one two\n   ls\n"
    screen = SHELL_RM.replace("   R=/tmp/example/scratch/checkout; cd $R && rm -f docs/draft.md && git status --short\n", script)
    card = T.card(screen)
    assert card is not None
    assert [o["label"] for o in card["options"]] == ["Yes", "No"]


def test_a_numbered_line_above_a_prompt_box_is_still_no_card():
    rule = "─" * 100
    screen = f"● Done.\n\n  1. fix this\n  2. then that\n\n{rule}\n❯ \n{rule}\n  ⏵⏵ bypass permissions on\n"
    assert T.card(screen) is None
