"""The chat session's turns (chatkeep.py draws the thread from this rule, chatpage.py counts the kept-back lines of GET /api/chat from it): what the person
typed to one session, the final reply of each turn they started, and the one-line record of every turn something else started.

WHAT SHOWS. Two kinds of turn, read from the session's transcript (~/.claude/projects/<slug>/<sessionId>.jsonl):

  1. A turn the person started: what they typed (a bubble) and the FINAL reply of the turn (a message). No tool call, no narration, no
     text a reply wrote on its way to a tool call. A reply that opens with the owner's mark, `[for <owner>]`, shows without it (the mark
     is never displayed, in any turn); a reply that is only the mark keeps its text, never dropped. A reply-class label, `[pre-answer]` or `[answer]`
     (split_label, label_of), is read and never displayed either; a reply that is only the label shows nothing (THE REPLY-CLASS LABEL, above reply_of).
  2. A turn something else started (another session, the board, sala, a background task, a plugin) whose final reply opens with the
     owner's mark, `[for <owner>]` (the mark is taken off; the message carries the label "<name>, on his own"). A reply that is only the mark shows nothing and its kept
     line's "did" is empty: the mark never reaches a kept line either. Every other such turn is
     HIDDEN, and each hidden turn is one quiet line under the "kept back" switch (never dropped: the count and the line are the check
     against silence).

TYPED VERSUS DELIVERED. This rule was established from real transcripts (a count over the recent transcripts of one machine, read-only;
the shapes below are what they hold) and is the only thing that decides who started a turn. It reads the line's own record of where the
text came from, never its words (the one exception is sala's own mark, below):

  typed (the person)
    - a `user` line with origin.kind == "human" (not isMeta, not isCompactSummary), whatever its promptSource: "typed" (the composer's paste
      and the pane's keys alike) or "queued" (typed while the session was busy and run later), unless it carries sala's mark (below);
    - an `attachment` line of type queued_command with origin.kind == "human" (typed while the session was busy: its text is the
      attachment's `prompt`; its own timestamp is when it was sent, and the reads put the time Claude read it in its place where the
      transcript says it, transcript.as_delivered. Lines are read in FILE order and never sorted by time);
    - a `user` line with no origin that is a slash command the person typed in the pane (`<command-name>` / `<command-message>` text, not
      isMeta). Its `<local-command-stdout>` / `<local-command-caveat>` lines are the command's output, not a turn start;
    - a `user` line with no origin that is a `!` shell command the person typed in the pane (`<bash-input>` text, not isMeta). Its
      `<bash-stdout>` / `<bash-stderr>` line is the command's output, not a turn start (TURNS says how such a turn ends).
  delivered (something else)
    - a line whose text STARTS with sala's mark, `<!-- sala -->` and a space (leading whitespace aside, after the reminder and paste
      cleanups), whatever its origin or promptSource says. sala types its own lines into a session's pane (a spawn's mandate line, a wake
      line, a wrap-up text), and the CLI records them as origin "human" / promptSource "typed", the same as the person's keys; every line
      sala types carries the mark, and only the mark tells them apart. Its source is "sala". A mark in the middle of a message does not
      count: the person may type that text themselves. The kept-back line's "what it was" is the text after the mark;
    - origin.kind == "peer" (isMeta): text "Another Claude session sent a message:" and then a header: `from: NAME`, `[stackshot message]
      from NAME ...`, `[stackshot] ...`, `[anchor] ...`, `[sala op|note|notice ...] ...`, or a `<cross-session-message ...>` tag. The same
      three forms arrive as a queued_command attachment with origin peer;
    - origin.kind == "task-notification" (`<task-notification>` text), as a user line or a queued_command attachment;
    - origin.kind == "plugin" (a hook's or plugin's message), and the meta lines with no origin at all (skill text, hook feedback, an
      image's source line, `/exit`'s output);
    - a user line with no `origin` key whose promptSource is "sdk" (a prompt a program sent in).
  skipped (neither: no turn, no line anywhere)
    - tool results, sidechain (subagent) lines, compaction summaries (isCompactSummary / isVisibleInTranscriptOnly, whatever their
      turnOrigin says), and every line that is not a user, assistant or queued_command line.
  The person typing into a turn that a sala line started still takes it over, as for any delivered turn (see TURNS).
  A line this rule does not recognize at all (an unknown origin kind) counts as DELIVERED, so it is kept back and counted, never lost.

TURNS. Lines are read in file order. The typed text starts a turn, or joins the open one (the person typing while the session works; a
turn that something else started and that is still open becomes the person's: they spoke into it). A delivered line starts a hidden turn
only when no turn is open, and joins the open one otherwise. A turn closes at a reply: an assistant line with a text block whose
stop_reason is neither "tool_use" (the text was written on the way to a tool call: narration) nor missing while the session works
(unfinished). A hook's follow-up after a closed turn (Stop-hook feedback, a plugin's message) belongs to that turn, so a person's turn that
a hook sends back for one more reply shows both replies. The "final reply" of a hidden turn is its last one.
A `!` command may be answered by nothing at all: one that found no turn open ends its turn at its output line, so the next delivered line
starts a hidden turn of its own, and a line the session's model writes before that takes the person's turn up again (the reply is theirs).

A BACKGROUND TASK'S NOTICE is shown nowhere in the chat session (running a subagent is fine, and the view need not show it): a `<task-notification>`
line (origin task-notification, or a queued_command of that mode) that joins a turn the person started draws no row, and one that starts a turn of its
own leaves no kept line and no count (`Turn.task`, kept_today). The rule above still classifies the line as delivered, and the transcript is
untouched; the other views of the session show the notice as before (chatkeep.py draws the chat session's thread).

SCHEDULED TURNS. A delivered message whose text, past its arrival header, starts with `[scheduled-turn]` (SCHEDULED_MARK; is_scheduled has the header shapes) starts a
scheduled turn: classify_user says "scheduled": True, Turn.scheduled is set, and every reply of the turn reaches the chat (chatkeep.Keeper, chatthread.Selector,
chatunread), where no other reply of a turn the owner did not start does but one that opens with the owner's mark. kept_today skips it. A line the owner types is his
own turn whatever its text says; a line sala typed is told by its own mark (so `<!-- sala --> [scheduled-turn] ...` is scheduled), and a relayed message by its origin.

THE CAUSAL RULE (chatcausal.py). A reply of a turn the person did not start also shows when it digests an open strip row's notice (a background
task's or a peer's reply), within the answer gate. `last_message`, `kept_today`, chatkeep.Keeper, chatthread.Selector and chatunread take the uuids of those replies
as an optional `draw` (empty: the rules above, unchanged).

Not here: the check on turns nobody marked (a later build), and anything that changes how a session is routed. A doubtful line goes to the
kept-back list, never nowhere.
"""

from __future__ import annotations

import functools
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import slashesc
from . import transcript as TR

WINDOW_FIRST = 2 << 20          # the first read from the end of the transcript, doubled until it reaches back far enough or hits the cap
WINDOW_CAP = 24 << 20
TURNS_WANTED = 150              # a read stops growing once it holds this many turns and reaches back to the start of today
TEXT_MAX = 20_000
PHRASE_MAX = 90                 # a kept-back line's "what it was"
DID_MAX = 110                   # and its "what the session did"

# the head of a delivered message, after "Another Claude session sent a message:"
_HEAD_FROM = re.compile(r"from: *([A-Za-z0-9][A-Za-z0-9._-]*)")
_HEAD_MSG = re.compile(r"\[stackshot message\] from ([A-Za-z0-9][A-Za-z0-9._-]*)")
_HEAD_TAG = re.compile(r"^\[([A-Za-z]+)(?: [^\]\n]*)?\]")
_TAG_FROM_NAME = re.compile(r'<cross-session-message\b[^>]*\bfrom-name="([^"\n]*)"')
_TASK_SUMMARY = re.compile(r"<summary>(.*?)</summary>", re.S)
_FOOTER_START = re.compile(r"^(?:Write-up|Board|Page)s?\b\s*[:\[]|^Board\s+(?:board|[a-z]\d)", re.I)
_MD_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\n]*\)")
_CONTINUATION_TEXT = ("Stop hook feedback:",)
_BANG_OUTPUT = ("<bash-stdout>", "<bash-stderr>")
SALA_MARK = "<!-- sala -->"      # lib/common.sh SALA_MSG_MARK, docs/stackshot-contracts.md interface 2: fixed, the start of every line sala types
_SALA_MARK_AT_START = re.compile(r"^\s*" + re.escape(SALA_MARK) + r"(?:\s+|$)")
SCHEDULED_MARK = "[scheduled-turn]"    # a script writes it as the start of a message's text: the turn it starts is a timed one, and shows every reply
CLICK_TAG = "[open-reply"      # the first word of the turn a click on a "Reply ready" row types (chatopen.py): `[open-reply <chatopen.tag>]`
_CLICK_AT_START = re.compile(r"^\s*\[open-reply [A-Za-z0-9._:-]{1,128}\]")


def is_click(text: str) -> bool:
    """Whether `text` (a person's message as the transcript holds it) is the turn a click on a ready row typed. It is the owner's act and no message of his: it
    releases no held reply, does not move his newest message and is not the chat's last message (chatcausal.groups_from), and the strip does not count it
    as a message of his (stripfacts). Its replies draw as any reply of a turn he started. The one place this is decided."""
    return isinstance(text, str) and _CLICK_AT_START.match(text) is not None


_LEADING_TAG = re.compile(r"^\[(?:stackshot|sala|anchor|board)[^\]\n]{0,60}\]\s*", re.I)
_CROSS_TAG = re.compile(r"^<cross-session-message\b[^>]*>\s*")


def _ms(ts: object) -> int | None:
    if not isinstance(ts, str):
        return None
    try:
        return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def _texts(content: object) -> tuple[str, int]:
    """(the text blocks of a message's content joined, how many image blocks it holds)."""
    if isinstance(content, str):
        return content, 0
    if not isinstance(content, list):
        return "", 0
    parts, images = [], 0
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            parts.append(b["text"])
        elif b.get("type") == "image":
            images += 1
    return "\n".join(parts), images


def _clean(text: str) -> str:
    return slashesc.unescape(TR.PASTED_RE.sub("", TR.REMINDER_RE.sub("", text)).strip()).strip()


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")   # what a line of the chat session may not hold


def _clip(s: str, n: int) -> str:
    s = " ".join(_CONTROL.sub(" ", s).split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _is_tool_result(d: dict, content: object) -> bool:
    if "toolUseResult" in d or "sourceToolAssistantUUID" in d:
        return True
    return isinstance(content, list) and bool(content) and isinstance(content[0], dict) and content[0].get("type") == "tool_result"


def bang_output(d: dict) -> bool:
    """Whether a line is the output Claude Code records for a `!` command the person typed in the pane."""
    if d.get("type") != "user" or d.get("isSidechain") or d.get("isMeta") or d.get("origin") is not None:
        return False
    msg = d.get("message")
    return _clean(_texts(msg.get("content") if isinstance(msg, dict) else None)[0]).startswith(_BANG_OUTPUT)


def from_model(d: dict) -> bool:
    """Whether an assistant line is the session's model at work: not a subagent's, and not a line Claude Code wrote itself (model <synthetic>)."""
    msg = d.get("message")
    return not d.get("isSidechain") and isinstance(msg, dict) and msg.get("model") != "<synthetic>"


# Claude Code's own records (the whole text of an interrupt; how the notice ahead of a local command and the command's
# local output begin). Here and not in chatthread.py: the store's writers read them under `python3 -I -S`, where no web
# package is installed.
_INTERRUPT = re.compile(r"\[Request interrupted by user(?: for tool use)?\]")
_CAVEAT = "<local-command-caveat>"
_OUTPUT = ("<local-command-stdout>", "<local-command-stderr>")


def _raw(d: dict) -> str:
    """A user line's own text, cleaned as classify_user cleans it ("" for a tool result: it holds no text block)."""
    msg = d.get("message")
    return _clean(_texts(msg.get("content") if isinstance(msg, dict) else None)[0])


def _from_cli(d: dict) -> str | None:
    """What Claude Code itself recorded about an interrupt or a command it ran locally: "interrupt", "output" (the
    command's local output), "caveat" (the notice it writes ahead of a local command), or None for any other line. Only
    a line with no origin (nobody sent it) is one."""
    if d.get("type") == "system":
        content = d.get("content")
        local = d.get("subtype") == "local_command" and isinstance(content, str)
        local = local and content.lstrip().startswith(_OUTPUT)
        return "output" if local else None
    if d.get("type") != "user" or d.get("isSidechain") or d.get("origin") is not None:
        return None
    text = _raw(d)
    if d.get("isMeta"):
        return "caveat" if text.startswith(_CAVEAT) else None
    if _INTERRUPT.fullmatch(text):
        return "interrupt"
    return "output" if text.startswith(_OUTPUT) else None


def classify_user(d: dict) -> dict | None:
    """One `user` or queued_command line -> {"by": "human" | "other", "text", "images", "src": {...}, "cont": bool, "ts", "uuid"}, or None for a
    line that is no turn start (a tool result, a sidechain, a compaction stub, a command's own output). "src" (delivered lines) says where
    it came from: {"kind": "sala" | "board" | "session" | "other" | "task" | "system", "name": str}. "cont": a hook's follow-up, which belongs
    to the turn before it. "bang" (present on one alone): the person's `!` shell command. This is the rule of the module docstring."""
    t = d.get("type")
    if t == "attachment":
        a = d.get("attachment")
        if not isinstance(a, dict) or a.get("type") != "queued_command":
            return None
        content, origin, meta, uuid = a.get("prompt"), a.get("origin"), bool(a.get("isMeta")), d.get("uuid") or ""
        prompt_source = None
        if origin is None and a.get("commandMode") == "task-notification":
            origin = {"kind": "task-notification"}
    elif t == "user":
        if d.get("isSidechain") or d.get("isCompactSummary") or d.get("isVisibleInTranscriptOnly"):
            return None
        msg = d.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if _is_tool_result(d, content):
            return None
        origin, meta, uuid, prompt_source = d.get("origin"), bool(d.get("isMeta")), d.get("uuid") or "", d.get("promptSource")
    else:
        return None
    if d.get("isSidechain"):
        return None
    text, images = _texts(content)
    text = _clean(text)
    ts = _ms(d.get("timestamp"))
    kind = origin.get("kind") if isinstance(origin, dict) else None
    base = {"text": text, "images": images, "ts": ts, "uuid": uuid}
    marked = _SALA_MARK_AT_START.match(text)
    if marked:
        # sala typed this into the pane: recorded as the person's keys, but delivered (module docstring); the mark never reaches a phrase
        body = text[marked.end():].strip()
        return {**base, "text": body, "by": "other", "src": {"kind": "sala", "name": ""}, "cont": False, "scheduled": is_scheduled(body)}
    if kind == "human" and not meta:
        return {**base, "by": "human"}
    if origin is None and not meta and prompt_source != "sdk":
        stripped = text.lstrip()
        if stripped.startswith("<bash-input>"):
            return {**base, "by": "human", "text": "! " + TR._tag_inner(stripped, "bash-input"), "bang": True}
        if stripped.startswith(("<command-name>", "<command-message>")):
            name = TR._tag_inner(stripped, "command-name") or TR._tag_inner(stripped, "command-message")
            args = TR._tag_inner(stripped, "command-args")
            return {**base, "by": "human", "text": (name + " " + args).strip()}
        if stripped.startswith(("<local-command-stdout>", "<local-command-stderr>", "<local-command-caveat>", *_BANG_OUTPUT)):
            return None   # the output of a command the person ran: part of no turn
        if not text and not images:
            return None
    if not text and not images:
        return None
    src, cont = _source(kind, text, meta)
    return {**base, "by": "other", "src": src, "cont": cont, "scheduled": is_scheduled(text)}


def is_scheduled(text: str) -> bool:
    """Whether a delivered message carries the scheduled-turn mark at its start: its first line past the arrival header starts with SCHEDULED_MARK. The header is
    what the line brings with it, never the sender's words: the peer prefix, a `from: NAME` line, a `[stackshot message] from NAME ...` line, a
    `<cross-session-message ...>` tag (its own line or ahead of the text), a leading `[sala ...]` / `[stackshot]` / `[anchor]` tag; sala's own mark is already off.
    A mark in the middle of the text does not count."""
    text = text.strip()
    if text.startswith(TR.PEER_PREFIX):
        text = text[len(TR.PEER_PREFIX):].strip()
    lines = text.split("\n")
    while lines:
        ln = lines[0].strip()
        if not ln or (_HEAD_FROM.match(ln) and len(ln) < 120) or _HEAD_MSG.match(ln):
            lines.pop(0)
            continue
        ln = _CROSS_TAG.sub("", ln)
        if not ln:
            lines.pop(0)
            continue
        lines[0] = ln
        break
    if not lines:
        return False
    return _LEADING_TAG.sub("", lines[0].strip()).startswith(SCHEDULED_MARK)


def _source(kind: object, text: str, meta: bool) -> tuple[dict, bool]:
    """(where a delivered message came from, whether it is a hook's follow-up to the turn before)."""
    if kind == "task-notification" or text.lstrip().startswith("<task-notification>"):
        return {"kind": "task", "name": ""}, False
    if kind == "peer" or text.startswith(TR.PEER_PREFIX):
        body = text[len(TR.PEER_PREFIX):].strip() if text.startswith(TR.PEER_PREFIX) else text
        head = body.split("\n", 1)[0].strip()
        m = _TAG_FROM_NAME.match(body)
        who = m.group(1).strip() if m else ""
        if not who:
            m = _HEAD_MSG.match(head) or _HEAD_FROM.match(head)
            who = m.group(1) if m else ""
        if who:
            low = who.lower()
            return ({"kind": "board", "name": ""} if low == "stackshot" else {"kind": "sala", "name": ""} if low == "sala"
                    else {"kind": "session", "name": who}), False
        tag = _HEAD_TAG.match(head)
        word = tag.group(1).lower() if tag else ""
        if word in ("stackshot", "board", "anchor"):
            return {"kind": "board", "name": ""}, False
        if word == "sala":
            return {"kind": "sala", "name": ""}, False
        return {"kind": "other", "name": ""}, False
    if kind == "plugin" or kind is None or meta:
        cont = text.startswith(_CONTINUATION_TEXT) or (kind == "plugin" and not text.lstrip().startswith("/") and "<local-command" not in text)
        return {"kind": "system", "name": ""}, cont
    return {"kind": "other", "name": ""}, False


def _phrase(entry: dict) -> str:
    """A short clipped phrase of what a delivered message was: its first line past the header, no markup."""
    text = _SALA_MARK_AT_START.sub("", entry.get("text") or "")
    if text.startswith(TR.PEER_PREFIX):
        text = text[len(TR.PEER_PREFIX):].strip()
    m = _TASK_SUMMARY.search(text)
    if m:
        return _clip(m.group(1), PHRASE_MAX)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    keep = []
    for ln in lines:
        if not keep and ((_HEAD_FROM.match(ln) and len(ln) < 120) or _HEAD_MSG.match(ln)):
            continue          # the `from: NAME` / `[stackshot message] from NAME · time` header line
        if ln.startswith("<cross-session-message"):
            ln = re.sub(r"^<cross-session-message[^>]*>\s*", "", ln)
            if not ln:
                continue
        keep.append(ln)
    first = keep[0] if keep else (lines[0] if lines else "")
    first = re.sub(r"^\[(?:stackshot|sala|anchor|board)[^\]\n]{0,60}\]\s*", "", first, flags=re.I)   # a leading [stackshot] / [sala op 123] tag
    return _clip(_plain(first).lstrip("> "), PHRASE_MAX)


def _plain(line: str) -> str:
    """One line without markdown: a link keeps its text, emphasis and code marks go."""
    line = _MD_LINK.sub(r"\1", line)
    line = re.sub(r"https?://\S+", "a link", line)
    return re.sub(r"[`*_]+", "", line).strip()


def _last_line(text: str) -> str:
    """The last line of a reply that is not a footer note (the Write-up and Board lines and what follows them), shortened."""
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    for i, ln in enumerate(lines):
        if i > 0 and _FOOTER_START.match(_plain(ln)):
            lines = lines[:i]
            break
    return _clip(_plain(lines[-1]).lstrip("-\u2022 "), DID_MAX) if lines else ""


# THE FOOTER SPLIT. The page cuts a reply's footer (the Write-up, Board and Page notes a session ends with) off its body in shared.js splitFooter; this is its twin,
# line for line, so the server can tell a reply with nothing left to read (chatkeep.is_empty_body). test_chat_empty_body holds the two to the same cuts.
_FOOTER_STRONG = re.compile(r"^(Write-up:|Board(:|\s+(\[|[A-Za-z][A-Za-z0-9_-]*#\d|board-tmp|[a-z]\d+\b)))")
_FOOTER_WEAK = re.compile(r"^Page(:|\s+\[?`?[\w.-]+/)", re.ASCII)
_FOOTER_UNDER = re.compile(r"^([-*] |\s)")
_BOLD_LEAD = re.compile(r"^(\*\*|__)(.+?)\1")
FOOTER_TAIL_MAX = 8      # lines in the closing paragraph a footer may have after it (shared.js FOOTER_TAIL_MAX)


def _footer_kind(line: str) -> str:
    if not line.strip():
        return "blank"
    lead = _BOLD_LEAD.sub(r"\2", line, count=1)
    if _FOOTER_STRONG.match(lead):
        return "strong"
    if _FOOTER_WEAK.match(lead):
        return "weak"
    return "under" if _FOOTER_UNDER.match(line) else "prose"


def _footer_run(lines: list[str], end: int) -> tuple[int, bool, int]:
    """(start, has a strong note, count of notes) of the trailing run of note and under lines in lines[:end]; start -1 when there is none."""
    start, strong, count = -1, False, 0
    for i in range(end - 1, -1, -1):
        k = _footer_kind(lines[i])
        if k == "prose":
            break
        if k in ("strong", "weak"):
            start, count, strong = i, count + 1, strong or k == "strong"
    return start, strong, count


def _footer_at_end(lines: list[str]) -> tuple[int, int] | None:
    """(where the footer starts, where its tail starts) for a footer at the very end or before one closing paragraph, else None."""
    end = len(lines)
    while end > 0 and not lines[end - 1].strip():
        end -= 1
    start, strong, count = _footer_run(lines, end)
    tail = end
    if start < 0 or (not strong and count < 2 and start > 0 and lines[start - 1].strip()):
        p = end
        while p > 0 and lines[p - 1].strip():
            p -= 1
        if p == 0 or end - p > FOOTER_TAIL_MAX or _footer_kind(lines[p]) != "prose":
            return None
        fend = p
        while fend > 0 and not lines[fend - 1].strip():
            fend -= 1
        start, strong, count = _footer_run(lines, fend)
        if start < 0 or not strong:
            return None
        tail = p
    return start, tail


def _footer_anywhere(lines: list[str]) -> tuple[int, int] | None:
    """The same for a Write-up and Board run anywhere in the reply (the last such run), outside fenced code."""
    fenced, opened = [], False
    for ln in lines:
        is_fence = re.match(r"^\s*(```|~~~)", ln) is not None
        fenced.append(opened or is_fence)
        if is_fence:
            opened = not opened
    found = None
    i = 0
    while i < len(lines):
        if fenced[i] or _footer_kind(lines[i]) == "prose":
            i += 1
            continue
        j, first, writeup, board = i, -1, False, False
        while j < len(lines) and not fenced[j] and _footer_kind(lines[j]) != "prose":
            if _footer_kind(lines[j]) in ("strong", "weak"):
                if first < 0:
                    first = j
                lead = _BOLD_LEAD.sub(r"\2", lines[j], count=1)
                if lead.startswith("Write-up:"):
                    writeup = True
                elif lead.startswith("Board"):
                    board = True
            j += 1
        end = j
        while end > i and not lines[end - 1].strip():
            end -= 1
        if first >= 0 and writeup and board and end < len(lines) and end < j:
            t = j
            while t < len(lines) and not lines[t].strip():
                t += 1
            found = (first, t)
        i = j + 1
    return found


def split_footer(text: str) -> tuple[str, str]:
    """(body, tail) of a reply as the page's splitFooter cuts it: the text before the footer, and the closing paragraph after it (both "" when empty); the whole
    text and "" when it has no footer. The notes themselves are not returned: a caller asks whether anything is left to read."""
    lines = (text or "").split("\n")
    cut = _footer_at_end(lines) or _footer_anywhere(lines)
    if cut is None:
        return text or "", ""
    start, tail = cut
    return "\n".join(lines[:start]).rstrip(), "\n".join(lines[tail:]).rstrip()


def is_empty_body(text: str) -> bool:
    """Whether a reply has nothing to read once the reply-class label and the footer are off: the label alone, the label and the Write-up / Board / Page notes, the notes
    alone, or nothing (split_footer: the body before the footer and the closing paragraph after it are both empty). A reply with any word outside the footer, a closing
    ask after it included, has a body. Whether that draws is chatkeep.is_void's (it depends on who started the turn)."""
    body, tail = split_footer(unlabeled(text))
    return not body.strip() and not tail.strip()


_MARK_TAIL = r"[ \t]*:?[ \t]*\n?"


def _mark_re(owner: str) -> re.Pattern:
    names = {owner.strip(), "owner", "the owner"}
    alt = "|".join(re.escape(n) for n in sorted((n for n in names if n), key=len, reverse=True))
    return re.compile(r"^\s*\[for (?:%s)\]" % alt + _MARK_TAIL, re.I)


class Drawn(frozenset):
    """The uuids of the replies the causal rule draws (chatcausal.py), in `held` the uuids of the replies it still holds. A held reply is
    drawn by no other rule: not even by the owner's mark (`says`). Compares and hashes as the plain set of the drawn uuids."""
    held: frozenset = frozenset()

    def __new__(cls, drawn=(), held=()):
        obj = super().__new__(cls, drawn)
        obj.held = frozenset(held)
        return obj


def says(mark: re.Pattern, text: str, uuid: object = None, draw: frozenset = frozenset()) -> bool:
    """Whether a reply of a turn the owner did not start draws by the owner's mark: its (label-free) `text` opens with the mark and says something after it, and
    the causal rule does not hold it (`draw.held`). The urgent mark is never held, so it always passes."""
    return bool(mark.match(text) and mark.sub("", text, count=1).strip()) and uuid not in getattr(draw, "held", ())


@functools.lru_cache(maxsize=32)
def _urgent_line_re(mark: re.Pattern) -> re.Pattern:
    """The owner's urgent marker line, `[for <owner>] urgent: <reason>` (also `[for <owner>]: urgent: <reason>`), for the display only: the same mark `mark`
    (from _mark_re) reads, then `urgent`, optional spaces and a colon on the same line. Group `reason` is the rest of that line. Detection never uses it
    (readyauto._urgent_re reads the urgent mark for the ready lines; `mark` alone decides what is a marked reply)."""
    head = mark.pattern[:-len(_MARK_TAIL)]
    return re.compile(head + r"[ \t]*:?[ \t]*urgent[ \t]*:[ \t]*(?P<reason>[^\n]*)(?:\n|$)", re.I)


def shown_text(raw: str, mark: re.Pattern) -> str | None:
    """What the chat shows of a reply `raw` (its label already off) that opens with the owner's urgent marker line, else None. The whole first line is not
    shown; a reply that is only that line shows its reason (never an empty reply). None: no urgent marker line, or one with no reason and nothing after it."""
    m = _urgent_line_re(mark).match(raw)
    if m is None:
        return None
    return raw[m.end():].strip() or m.group("reason").strip() or None


# THE REPLY-CLASS LABEL. A reply's writer may label it `[pre-answer]` (an answer is still owed in this chat: the reply promises one, such as a cause to find, a lookup or a
# text to write) or `[answer]` (everything owed in the chat is in the reply, even when work goes on: work on a board item is followed there and keeps no chat row open), the same
# carrier as the owner's mark: on its first line, case-insensitive, with text allowed after it on that line, and an optional `:` after it. With the owner's
# mark (`[for <owner>]`) the two go together in either order: `[for Rowan] [answer] text`, `[for Rowan]` then `[answer]` on the next line (blank lines between are fine), or the label
# first and the mark after it. A label anywhere else (in the middle of the text, or on a later line of a reply with no mark) is plain text. The label is
# never displayed: split_label takes it off, and a reply that is only the label has nothing left to show.
_LABEL = r"\[(pre-answer|answer)\][ \t]*:?[ \t]*"
_LABEL_FIRST = re.compile(r"^\s*" + _LABEL + r"\n?", re.I)
_MARK_THEN_LABEL = re.compile(r"^(\s*\[for [^\]\n]{1,40}\][ \t]*:?(?:[ \t]*urgent[ \t]*:[^\n]*(?=\n))?)(?:[ \t]*\n\s*|[ \t]+)" + _LABEL + r"\n?", re.I)


def split_label(text: str) -> tuple[str | None, str]:
    """(the reply-class label, "pre-answer" or "answer", or None; the text without the label). The owner's mark stays where it is."""
    m = _LABEL_FIRST.match(text)
    if m:
        return m.group(1).lower(), text[m.end():]
    m = _MARK_THEN_LABEL.match(text)
    if m:
        rest = text[m.end():]
        return m.group(2).lower(), (m.group(1) + "\n" + rest) if rest.strip() else m.group(1)
    return None, text


# THE ADDRESSED MARKER. A reply may end with `<!-- addressed: i:<id>,i:<id> -->` (chatrecord.parse_addressed reads it): the inbox items it answered. Only the very
# end of the reply counts, trailing whitespace allowed. It is a note for the record and never displayed: strip_markers takes it off, once, in the place
# where the text enters a surface: reply_of, on the whole reply before it cuts it to TEXT_MAX (a marker the cut falls in never leaves a partial one), and
# chatkeep for the blocks it shows.
# THE KEPT MARKER. A reply that answers an open promise may end with `<!-- kept: q:<id>,q:<id> -->` (kept_ids reads it: the promise record ids, `q:` off), under
# the same rule. `q:none` says that the reply answers no promise: it is a kept marker like any other (it is taken off) and names no record.
# A reply may end in both markers, in either order: each tail is found through the other, and strip_markers takes both off. strip_addressed and
# strip_kept each take off their own marker only.
# TAKING A MARK OFF DOES NOT DEPEND ON ITS IDS: a `<!-- addressed: ... -->` or `<!-- kept: ... -->` closed on its own line at the end is a hidden note whatever it
# says. It never spans a line break, so a mention of an opening in prose cannot take the lines after it. The ids are read strictly: a list that does not read names nothing.
def _mark(word: str) -> "re.Pattern":
    return re.compile(r"<!--[ \t]*" + word + r":[ \t]*((?:(?!-->)[^\n])*?)[ \t]*-->\s*\Z")


def _id_list(one: str) -> "re.Pattern":
    return re.compile(one + r"(?:[ \t]*,[ \t]*" + one + r")*")


ADDRESSED_TAIL = _mark("addressed")
KEPT_TAIL = _mark("kept")
_ADDRESSED_IDS = _id_list(r"i:[A-Za-z0-9][A-Za-z0-9._-]{0,150}")
_KEPT_IDS = _id_list(r"q:[A-Za-z0-9][A-Za-z0-9._:-]{0,200}")
# A session name that a link pass turned into a markdown link inside a kept id (`q:r:[name](url):<seq>`): read as the plain name.
_NAME_LINK = re.compile(r"(?<=q:r:)\[([A-Za-z0-9._-]{1,100})\]\(https?://[^()\s,]{1,300}\)(?=:[0-9])")
KEPT_NONE = "none"


def _tail(rx: "re.Pattern", other: "re.Pattern", text: str) -> "re.Match | None":
    """The match of `rx` at the last `<!--` of `text`, else (when `other`'s marker ends the text) at the last `<!--` before it. Positions are those of `text`."""
    at = text.rfind("<!--")
    if at < 0:
        return None
    m = rx.match(text, at)
    if m:
        return m
    o = other.match(text, at)
    if o is None:
        return None
    at = text.rfind("<!--", 0, o.start())
    return rx.match(text[:o.start()], at) if at >= 0 else None


def addressed_tail(text: str) -> "re.Match | None":
    """The trailing addressed marker of `text` as a match (group 1: what it holds), or None. A marker anywhere but the end (a kept marker may follow it), or one not closed, is None."""
    return _tail(ADDRESSED_TAIL, KEPT_TAIL, text)


def kept_tail(text: str) -> "re.Match | None":
    """The trailing kept marker of `text` as a match (group 1: what it holds), or None. Same rule as addressed_tail (an addressed marker may follow it)."""
    return _tail(KEPT_TAIL, ADDRESSED_TAIL, text)


def _listed(held: str, ids: "re.Pattern") -> list[str]:
    """The ids of a marker's contents `held`, in order, each once; none when they are not a list of `ids`."""
    return list(dict.fromkeys(x.strip() for x in held.split(","))) if ids.fullmatch(held) else []


def addressed_ids(text: str) -> list[str]:
    """The inbox ids of a reply's trailing addressed marker; none when there is no marker or its list does not read."""
    m = addressed_tail(text or "")
    return _listed(m.group(1), _ADDRESSED_IDS) if m else []


def kept_ids(text: str) -> list[str]:
    """The promise record ids of a reply's trailing kept marker, `q:` off, in order, each once; none when there is no marker, its list does not read, or it says `q:none`."""
    m = kept_tail(text or "")
    got = _listed(_NAME_LINK.sub(r"\1", m.group(1)), _KEPT_IDS) if m else []
    return [i[2:] for i in got if i[2:] != KEPT_NONE]


def _cut(text: str, m: "re.Match | None") -> str:
    """`text` without the marker `m` matched (and the blank space before it); a marker that the other one follows leaves that one at the end."""
    if m is None:
        return text
    after = text[m.end():].strip()
    head = text[:m.start()].rstrip()
    return head + ("\n" + after if after and head else after)


def strip_addressed(text: str) -> str:
    """`text` without a trailing addressed marker (and the blank space before it); `text` itself, unchanged, when it has none. A kept marker stays."""
    return _cut(text, addressed_tail(text))


def strip_kept(text: str) -> str:
    """`text` without a trailing kept marker, as strip_addressed does for its own. An addressed marker stays."""
    return _cut(text, kept_tail(text))


def strip_markers(text: str) -> str:
    """`text` with both trailing markers off, in either order: the text a surface shows."""
    return strip_kept(strip_addressed(text))


def unlabeled(text: str) -> str:
    """`text` as the chat shows it: the reply-class label taken off. (The markers are off already: reply_of took them, once.)"""
    return split_label(text)[1]


def label_of(turn: "Turn") -> str | None:
    """The reply-class label ("pre-answer" or "answer") of the turn's last reply that has text, None when it has none or the turn has no reply."""
    last = next((r for r in reversed(turn.replies) if r["text"]), None)
    return None if last is None else split_label(last["text"])[0]


def reply_of(d: dict, strict: bool) -> dict | None:
    """{"text", "ts", "uuid", "kept"} when an assistant line is a final reply (module docstring, TURNS), else None. `text` has no trailing addressed or kept
    marker, and is "" for a reply that was only the markers. `kept` is the ids of the kept marker (kept_ids), [] when none."""
    if d.get("type") != "assistant" or d.get("isSidechain") or d.get("isMeta"):
        return None
    msg = d.get("message")
    if not isinstance(msg, dict) or msg.get("model") == "<synthetic>":
        return None
    stop = msg.get("stop_reason")
    if stop == "tool_use" or (strict and stop is None):
        return None
    text, _ = _texts(msg.get("content"))
    text = text.strip()
    if not text:
        return None
    return {"text": strip_markers(text)[:TEXT_MAX], "ts": _ms(d.get("timestamp")), "uuid": d.get("uuid") or "", "kept": kept_ids(text)}


class Turn:
    __slots__ = ("by", "user", "src", "replies", "open", "start_ts", "uuid", "taken", "task", "scheduled")

    @property
    def reply_label(self) -> str | None:
        """label_of(self): "pre-answer", "answer" or None."""
        return label_of(self)

    def __init__(self, by: str, user: dict | None, src: dict | None, ts: int | None, uuid: str):
        self.by, self.user, self.src, self.replies, self.open = by, user, src, [], True
        self.start_ts, self.uuid = ts, uuid
        self.taken = False       # something else started it and the person spoke into it: it is theirs now, and its first line stays on record
        self.scheduled = False   # its first message carries the scheduled-turn mark: every reply of the turn shows, and the turn is no kept line
        self.task = bool(src and src.get("kind") == "task")   # a background task's notice started it: the chat session draws no line for it, and counts none


class TurnBuilder:
    """build_turns, kept between calls: `feed(lines)` takes more parsed lines in file order and goes on from where the last call stopped, so feeding a file in
    parts gives the turns of feeding it whole. `turns` is the list so far (a Turn already in it can still take replies on a later feed)."""

    def __init__(self, strict: bool = False) -> None:
        self.strict = strict
        self.turns: list[Turn] = []
        self.cur: Turn | None = None
        self.bang: bool | None = None       # a `!` command whose output is still to come: whether a turn was open as it was typed
        self.stopped = False                # the turn ended at that output with no reply: a line of the model's takes it up again

    def feed(self, lines) -> None:
        self.cur, self.bang, self.stopped = _turns_of(lines, self.strict, self.turns, self.cur, self.bang, self.stopped)


def build_turns(lines, strict: bool = False) -> list[Turn]:
    """Turns from parsed transcript lines (dicts), in file order (the module docstring has the rule)."""
    b = TurnBuilder(strict)
    b.feed(lines)
    return b.turns


def _turns_of(lines, strict: bool, turns: list, cur: "Turn | None", bang: bool | None, stopped: bool):
    """The loop of build_turns over `lines`, on the state it is given; returns the state (cur, bang, stopped) after them."""
    for d in lines:
        if not isinstance(d, dict):
            continue
        if stopped and d.get("type") == "assistant" and from_model(d):
            cur.open, stopped = True, False
        r = reply_of(d, strict)
        if r is not None:
            if cur is not None:
                cur.replies.append(r)
                cur.open = False
            continue
        if d.get("type") == "assistant":
            continue
        e = classify_user(d)
        if e is None:
            if bang is not None and bang_output(d):
                if not bang:
                    cur.open, stopped = False, True
                bang = None
            continue
        bang, stopped = (cur is not None and cur.open) if e.get("bang") else None, False
        if e["by"] == "human":
            if cur is not None and cur.open:
                if cur.by != "human":    # they spoke into a turn something else started: it is theirs now
                    cur.by, cur.src, cur.taken = "human", None, True
                if cur.user is None:
                    cur.user = e
                else:
                    cur.replies.append({"text": "", "ts": None, "uuid": "", "extra_user": e})   # a second message in one open turn
                continue
            cur = Turn("human", e, None, e["ts"], e["uuid"])
            turns.append(cur)
            continue
        # delivered
        if cur is not None and cur.open:
            continue
        if e.get("cont") and cur is not None and not cur.open and cur.replies:
            cur.open = True            # a hook's follow-up: the same turn goes on
            continue
        cur = Turn("other", None, {**e["src"], "text": e["text"], "images": e["images"]}, e["ts"], e["uuid"])
        cur.scheduled = bool(e.get("scheduled"))
        turns.append(cur)
    return cur, bang, stopped


def _read_window(path: Path, size: int, window: int) -> list[dict]:
    start = max(0, size - window)
    with path.open("rb") as f:
        f.seek(start)
        raw = f.read(size - start)
    parts = raw.split(b"\n")
    pos = start
    if start > 0:
        pos += len(parts[0]) + 1
        parts = parts[1:]          # cut mid-line
    if parts and parts[-1] and not parts[-1].endswith(b"}"):
        parts = parts[:-1]         # a line still being written
    return _parse_lines(path, parts, pos)


def _parse_lines(path: Path, parts: list[bytes], pos: int) -> list[dict]:
    """The transcript lines among `parts` (raw lines, the first at byte offset `pos` of `path`): the user, assistant and attachment ones, as delivered."""
    out = []
    for p in parts:
        at, pos = pos, pos + len(p) + 1
        if not p or (b'"user"' not in p and b'"assistant"' not in p and b'"queued_command"' not in p):
            continue
        try:
            d = json.loads(p)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("type") in ("user", "assistant", "attachment"):
            out.append(TR.as_delivered(path, at, d))
    return out


def day_start_ms(now_ms: int, zone: object) -> int:
    """Midnight today, in `zone` (a tzinfo), as epoch milliseconds."""
    now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).astimezone(zone)
    return int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)


def read_turns(path: Path, now_ms: int, zone: object, strict: bool = False) -> tuple[list[Turn], bool]:
    """(the turns at the end of the transcript, whether the read reached back to the start of today). The window grows from the end until it
    holds TURNS_WANTED turns and reaches back before today began, or hits WINDOW_CAP (then `reached` is False and a count of today is a floor)."""
    try:
        size = path.stat().st_size
    except OSError:
        return [], True
    midnight = day_start_ms(now_ms, zone)
    window = WINDOW_FIRST
    while True:
        lines = _read_window(path, size, window)
        turns = build_turns(lines, strict)
        whole = window >= size
        first_ts = next((t.start_ts for t in turns if t.start_ts), None)
        reached = whole or (first_ts is not None and first_ts < midnight)
        if (reached and len(turns) >= TURNS_WANTED) or whole or window >= WINDOW_CAP:
            if not whole and turns and not reached:
                pass
            return turns, bool(reached)
        window = min(window * 4, WINDOW_CAP)


LAST_WINDOW = 512 << 10         # `last_message_of` reads this much from the end first, then four times as much, up to LAST_WINDOW_CAP
LAST_WINDOW_CAP = 8 << 20


def last_message(turns: list[Turn], owner: str, ignore=None, draw: frozenset = frozenset()) -> dict | None:
    """The newest message the chat shows, from the turns (the module docstring says what shows): {"by": "human" | "reply", "ts" (ms or None), "turn", "until"
    (the start, in ms, of the turn after it, or None)}, None when no turn shows one. A person's message is the newest of a turn whose last shown item is
    their text; a reply is the newest reply of a turn they started, or the marked (`[for <owner>]`) final reply of a turn something else started, or any reply of a
    scheduled one. A background task's turn shows nothing. `ignore(text)`: a person's message that is not theirs (sala's own tap) is passed over.
    `draw`: the uuids of the replies the causal rule draws (chatcausal.py); the newest of them in a turn something else started is a reply the chat shows too, a
    background task's turn included. Empty (the default) is the rule above."""
    mark = _mark_re(owner)
    for i in range(len(turns) - 1, -1, -1):
        t = turns[i]
        if t.task and not (draw and any(r.get("uuid") in draw for r in t.replies)):
            continue
        until = turns[i + 1].start_ts if i + 1 < len(turns) else None
        if t.by == "human":
            for r in reversed(t.replies):
                if isinstance(r.get("extra_user"), dict):
                    if not (ignore and ignore(r["extra_user"].get("text") or "")):
                        return {"by": "human", "ts": r["extra_user"].get("ts"), "turn": t, "until": until}
                elif r["text"]:
                    return {"by": "reply", "ts": r["ts"], "turn": t, "until": until}
            if isinstance(t.user, dict) and not (ignore and ignore(t.user.get("text") or "")):
                return {"by": "human", "ts": t.user.get("ts"), "turn": t, "until": until}
            continue
        last = next((r for r in reversed(t.replies) if r["text"]), None)
        if last is not None and (t.scheduled or says(mark, last["text"], last.get("uuid"), draw)):
            return {"by": "reply", "ts": last["ts"], "turn": t, "until": until}
        drawn = next((r for r in reversed(t.replies) if r["text"] and r.get("uuid") in draw), None) if draw else None
        if drawn is not None:
            return {"by": "reply", "ts": drawn["ts"], "turn": t, "until": until}
    return None


def last_message_of(path: Path, owner: str, ignore=None) -> dict | None:
    """`last_message` of the end of the transcript at `path`: a short read first, longer while it shows no message. None for none, and for a file that cannot be read."""
    try:
        size = path.stat().st_size
        window = LAST_WINDOW
        while True:
            got = last_message(build_turns(_read_window(path, size, window), False), owner, ignore)
            if got is not None or window >= size or window >= LAST_WINDOW_CAP:
                return got
            window *= 4
    except OSError:
        return None


def kept_today(turns: list[Turn], owner: str, midnight_ms: int, with_taken: bool = False, draw: frozenset = frozenset()) -> int:
    """How many hidden turns started today (since `midnight_ms`) and were not marked for the person. `with_taken`: a turn something else started
    that the person then spoke into counts too (the chat session's view keeps its first line, chatkeep.py). A turn a background task's notice started has
    no line in the chat session (chatkeep.Keeper), so it is never counted, taken over or not. A turn with a reply in `draw` (the causal rule, chatcausal.py) is
    drawn, so its kept line is withdrawn and it is not counted either."""
    mark = _mark_re(owner)
    n = 0
    for t in turns:
        if (t.start_ts or 0) < midnight_ms or t.task or (t.by != "human" and t.scheduled):
            continue     # a scheduled turn shows all its replies: it is no kept line
        if draw and t.by != "human" and any(r.get("uuid") in draw for r in t.replies):
            continue
        if t.by == "human":
            n += 1 if (with_taken and t.taken) else 0
            continue
        last = next((r for r in reversed(t.replies) if r["text"]), None)
        said = unlabeled(last["text"]) if last is not None else ""
        if says(mark, said, last.get("uuid") if last is not None else None, draw):
            continue
        n += 1
    return n
