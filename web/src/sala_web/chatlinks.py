"""Which address of a message the chat would show in a form nobody can click: http(s) inside inline backticks, with no markdown link to it (`sala chat send` refuses it)."""

from __future__ import annotations

import re

_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
_SPAN = re.compile(r"(?<![\\`])(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
_ADDRESS = re.compile(r"""[a-z][a-z0-9+.-]*://[^\s<>"'`]+""", re.I)      # any scheme, so that chrome://x?u=https://.. is one chrome address
_LINK = re.compile(r"""(?<![!\\])\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*<?(https?://(?:[^\s()<>]|\([^\s()<>]*\))+)>?(?:\s+(?:"[^"\n]*"|'[^'\n]*'))?\s*\)""", re.I)


def _paragraphs(text: str) -> list[str]:
    """The text outside fenced blocks, cut at blank lines and fences: inline code never runs past either. A fence left open runs to the end."""
    out, lines, fence = [], [], ""
    for line in text.split("\n"):
        m = _FENCE.match(line)
        if fence:
            if m and m[1].startswith(fence) and not m[2].strip():
                fence = ""
        elif m and not (m[1][0] == "`" and "`" in m[2]):
            fence = m[1]
            out.append("\n".join(lines))
            lines = []
        elif line.strip():
            lines.append(line)
        else:
            out.append("\n".join(lines))
            lines = []
    out.append("\n".join(lines))
    return out


def _trimmed(address: str) -> str:
    """`address` without the punctuation of the sentence around it."""
    while True:
        cut = address.rstrip(".,;:!?")
        for close, opening in ((")", "("), ("]", "["), ("}", "{")):
            if cut.endswith(close) and cut.count(close) > cut.count(opening):
                cut = cut[:-1]
        if cut == address:
            return cut
        address = cut


def unlinked(text: str) -> str | None:
    """The first http(s) address inside inline backticks that no markdown link of `text` leads to, None when there is none."""
    coded, linked = [], set()
    for para in _paragraphs(text):
        coded += [_trimmed(a) for m in _SPAN.finditer(para) for a in _ADDRESS.findall(m[2]) if a.lower().startswith(("http://", "https://"))]
        linked.update(_LINK.findall(_SPAN.sub("code", para)))      # a link written inside backticks is no link
    return next((a for a in coded if a not in linked), None)
