"""Which address of a message the chat would show in a form nobody can click: http(s) inside inline
backticks, with no clickable link to it (`sala chat send` refuses it).

A small reading of markdown as the chat's `marked` draws it, stdlib only (the send runs as `python3 -I -S`):
code blocks are copy boxes and are skipped, and every address left in the text outside inline code is clickable
(a link's destination, a bare or <> address, an <a href>), except inside an image or another tag."""

from __future__ import annotations

import re

_QUOTE = re.compile(r" {0,3}> ?")
_ITEM = re.compile(r" {0,3}(?:[-*+]|\d{1,9}[.)])(?: {1,4}(?! )| |$)")       # a list item's marker
_FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})(.*)")
_DEF = re.compile(r" {0,3}\[([^\[\]]+)\]: *<?([^\s>]+)")                    # [label]: address
_SPAN = re.compile(r"(?<![\\`])((?:\\\\)*)(`+)(?!`)(.+?)(?<!`)\2(?!`)", re.S)
# Any scheme, so that chrome://x?u=https://.. is one chrome address. The look-behind keeps a long word linear.
_ADDRESS = re.compile(r"""(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*://[^\s<>"'`]+""", re.I)
_HTTP = re.compile(r"https?://[^/?#]*\w", re.I)                             # with a host: `https://...` is no address
# What holds an address nobody can click: an image, a comment, a tag other than <a>.
_HIDDEN = re.compile(r"!\[(?:[^\[\]]|\[[^\[\]]*\])*\](?:\((?:[^()]|\([^()]*\))*\)|\[[^\[\]]*\])?"
                     r"|<!--.*?-->|<(?!a[\s>])[a-z][a-z0-9-]*(?=[\s/>])[^<>]*>", re.I | re.S)


def _blocks(text: str) -> tuple[list[str], dict[str, str]]:
    """The paragraphs and list items outside code blocks (inline code never runs past one), and the reference
    definitions as label -> address. A code block is fenced or indented, in a list item or a quote too."""
    paragraphs: list[str] = []
    lines: list[str] = []
    definitions: dict[str, str] = {}
    items: list[int] = []                   # the content column of each open list item
    fence, quoted, column = "", 0, 0

    def cut() -> None:
        if lines:
            paragraphs.append("\n".join(lines))
            lines.clear()

    for line in text.expandtabs(4).split("\n"):
        depth = 0
        while (not fence or depth < quoted) and (m := _QUOTE.match(line)):
            line, depth = line[m.end():], depth + 1
        indent = len(line) - len(line.lstrip(" "))
        blank = not line.strip()
        if fence:
            if depth >= quoted and (blank or indent >= column):
                m = _FENCE.match(line[column:])
                if m and m[1].startswith(fence) and not m[2].strip():
                    fence = ""
                continue
            fence = ""                      # its quote or list item ended
        if blank:
            cut()
            continue
        if depth > quoted:
            cut()
            items.clear()
        quoted = depth
        while items and indent < items[-1]:
            items.pop()
        column = items[-1] if items else 0
        rest = line[column:]
        while m := _ITEM.match(rest):
            cut()
            column += m.end()
            items.append(column)
            rest = rest[m.end():]
        if not lines and rest.startswith("    "):
            continue                        # an indented code block
        if m := _FENCE.match(rest):
            cut()
            fence = m[1]
        elif not lines and (m := _DEF.match(rest)):
            definitions[m[1].lower()] = m[2]
        else:
            lines.append(rest)
    cut()
    return paragraphs, definitions


def _trimmed(address: str) -> str:
    """`address` without the punctuation of the sentence around it."""
    while True:
        cut = address.rstrip(".,;:!?*_~")
        for close, opening in ((")", "("), ("]", "["), ("}", "{")):
            if cut.endswith(close) and cut.count(close) > cut.count(opening):
                cut = cut[:-1]
        if cut == address:
            return cut
        address = cut


def _addresses(text: str) -> list[str]:
    """The http(s) addresses of `text`."""
    return [a for a in map(_trimmed, _ADDRESS.findall(text)) if _HTTP.match(a)]


def unlinked(text: str) -> str | None:
    """The first http(s) address inside inline backticks that nothing clickable in `text` leads to,
    None when there is none."""
    paragraphs, definitions = _blocks(text)
    coded: list[str] = []
    prose: list[str] = []
    for paragraph in paragraphs:
        coded += [a for m in _SPAN.finditer(paragraph) for a in _addresses(m[3])]
        prose.append(_HIDDEN.sub(" ", _SPAN.sub(r"\1code", paragraph)))
    shown = "\n".join(prose)
    linked = set(_addresses(shown.replace("](", "] ")))                     # a link's label and destination apart
    linked.update(a for label, url in definitions.items() if f"[{label}]" in shown.lower() for a in _addresses(url))
    return next((a for a in coded if a not in linked), None)
