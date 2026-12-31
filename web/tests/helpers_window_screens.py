"""Screens of windows with no numbered options, and of screens that only look like one. The captured one is
fixtures/capture-window-auto-mode-setup.txt (/auto-mode-setup, Claude Code 2.1.358); the rest are invented in its
shape."""

from pathlib import Path

FIX = Path(__file__).parent / "fixtures"
RULE = "─" * 60
BLOCK = "▔" * 60     # what Claude Code 2.1.358 draws over a command's window
ESC = "\u00b7 esc to cancel"

# its ESC bytes are written \x1b in the file, so that a diff of it can be read
AUTO_MODE = (FIX / "capture-window-auto-mode-setup.txt").read_text().replace("\\x1b", "\x1b")
AUTO_TITLE = "Teach auto mode about your environment?"
# the same window at another width, under a plain rule
AUTO_MODE_PLAIN = f"""● Done.

{RULE}
  Teach auto mode about your environment?

  Claude Code reads this project, your recent Claude sessions, and optionally
  your shell history and other repositories. Claude analyzes this data and
  customizes auto mode to make better decisions.

    How you use Claude here     Mixed
  ❯ Also scan shell history     on
    Also scan your other repos  off

    Continue

  ↑/↓ to navigate · space to toggle · esc to cancel
"""
IDLE = f"● Done.\n\n{RULE}\n❯ \n{RULE}\n  ? for shortcuts\n"


def window(title: str, body: str, footer: str, above: str = "● Done.", rule: str = BLOCK) -> str:
    return f"{above}\n\n{rule}\n  {title}\n\n{body}\n\n{footer}\n"
