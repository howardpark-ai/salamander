"""The chat page's line that opens with "!", "/", "#" or "&" reaches the chat session as words.

Claude Code takes a prompt whose first non-blank character is "/" as a command (leading whitespace does not stop
that) and drops one it does not know with only a warning line. The chat session's messages are typed with a blank
braille character (U+2800) in front: it is drawn blank, and the CLI keeps it and does not count it as whitespace, so
the prompt is plain text (seen for "/" on Claude Code 2.1.358, typed idle and queued, pasted and filled through the
pane's mod). The other signs are marked the same way, on the reasoning that the prompt then does not begin with them.
Every line that opens with one is marked, since another machine's guard judges each line (peer_guard.typed_refused).
Every reader of a transcript or of the pane's input box takes the mark off again, so it is never shown, stored or
compared."""

from __future__ import annotations

import re
import unicodedata

MARK = chr(0x2800)
SIGNS = ("!", "/", "#", "&")
# the mark in front of a sign: at the start of a line, or after whitespace (an upload's path or chip, or an earlier
# queued message, comes before it)
_MARKED = re.compile(rf"(?<!\S){MARK}(?=\s*[{''.join(SIGNS)}])")
_LINE = re.compile(r"[^\r\n]+")
# control, format, private-use, unassigned and lone surrogate characters (a zero-width space, a byte order mark):
# Claude Code's input box drops them, so a sign behind them is the first thing it reads
_DROPPED = frozenset(("Cc", "Cf", "Co", "Cn", "Cs"))


def _bare(text: str, signs: tuple[str, ...] = SIGNS) -> str:
    """`text`, and where it begins with one of `signs` behind characters the input box drops, without those
    characters."""
    n = next((i for i, c in enumerate(text) if not (c.isspace() or unicodedata.category(c) in _DROPPED)), len(text))
    if not text.startswith(signs, n):
        return text
    return "".join(c for c in text[:n] if c.isspace()) + text[n:]


def is_slash(text: str) -> bool:
    """Whether the CLI would read `text` as a slash command."""
    return _bare(text, ("/",)).lstrip().startswith("/")


def _escape_line(line: str) -> str:
    bare = _bare(line)
    return MARK + bare if bare.lstrip().startswith(SIGNS) else line


def escape(text: str) -> str:
    """`text` as it is typed into the chat session's pane."""
    return _LINE.sub(lambda m: _escape_line(m[0]), text)


def unescape(text: str) -> str:
    """`text` as its writer wrote it, as far as it shows: what the input box drops before a sign is in neither side."""
    return _LINE.sub(lambda m: _bare(m[0]), _MARKED.sub("", text) if MARK in text else text)


def is_escaped(text: str) -> bool:
    return bool(_MARKED.search(text))
