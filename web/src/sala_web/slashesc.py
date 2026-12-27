"""The chat page's message that begins with "/" reaches the chat session as words.

Claude Code takes a prompt whose first non-blank character is "/" as a command (leading whitespace does not stop that) and drops one it does not know
with only a warning line. The chat session's messages are typed with a blank braille character (U+2800) in front: it is drawn blank, and the CLI keeps
it and does not count it as whitespace, so the prompt is plain text (seen on Claude Code 2.1.358, typed idle and queued, pasted and filled through the
pane's mod). Every reader of a transcript or of the pane's input box takes it off again, so it is never shown, stored or compared."""

from __future__ import annotations

import re

MARK = chr(0x2800)
# the mark in front of a "/": at the start of the text, or after whitespace (an upload's path or chip, or an earlier queued message, comes before it)
_MARKED = re.compile(rf"(?<!\S){MARK}(?=\s*/)")


def escape(text: str) -> str:
    """`text` as it is typed into the chat session's pane."""
    return MARK + text if text.lstrip().startswith("/") else text


def unescape(text: str) -> str:
    """`text` as its writer wrote it."""
    return _MARKED.sub("", text) if MARK in text else text


def is_escaped(text: str) -> bool:
    return bool(_MARKED.search(text))
