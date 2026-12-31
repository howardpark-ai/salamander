"""The only tmux access sala-web has: read a pane (display, capture-pane), paste into it (load-buffer,
paste-buffer -p, send-keys Enter), answer a numbered dialog in it (send-keys of one digit, or Escape), and stop a running
`!` command (send-keys of Escape, then Ctrl-C), and, only when the page's Replace asks for it or the outbox finds text in the box, empty the input box of text
that is there (send-keys of Ctrl+U, End and Delete: clear_box).

Nothing here kills, renames or restarts a session, window or pane. The one thing it creates is the Shell drawer's own tmux
session, `sala-shell` (sala's SALA_SHELL_SESSION) (ensure_shell_session): a plain login bash, never a Claude pane, and the one place
send_shell_key sends keys to (from a fixed list of key names, never text).

One more write into a session's pane: Ctrl+X Ctrl+S (send_now_chord), the page's "send now" for waiting messages (sendnow.py).

Image paths go in by bracketed paste (paste-buffer -p): the step-0 probe showed Claude Code turns a pasted image
path into an "[Image #N]" chip, while the same path typed with send-keys -l stays raw text.
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
import string
import textwrap
import time
import unicodedata
import weakref

from . import slashesc
from .config import SHELL_SESSION, Settings

PANE_RE = re.compile(r"^%\d+$")
CSI_RE = re.compile(r"\x1b\[([0-9;:?]*)([A-Za-z])")
OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
OTHER_ESC_RE = re.compile(r"\x1b[()][A-Za-z0-9]|\x1b[=>78]")
PROMPT = "❯"  # ❯
SHELL = "!"  # the box's first glyph after "!" is typed: Claude Code's shell mode draws "!" where "❯" stood
BOX_GLYPHS = (PROMPT, SHELL)
RULE_CHAR = "─"  # ─
BLOCK_BORDER_RE = re.compile("[▁-█▔]+")   # the block-element border characters (see _is_block_border)
CHIP_RE = re.compile(r"\[Image #\d+\]")
# the label Claude Code draws in the rule above an input box that holds more lines than it shows ("──── ↑ 1 more ────"):
# its first glyph line has scrolled out of view, and a "↓ N more" label shows in the rule below when the tail is cut off
MORE_ABOVE_RE = re.compile(r"\u2191\s*\d+\s+more\b")
MORE_BELOW_RE = re.compile(r"\u2193\s*\d+\s+more\b")
OPTION_RE = re.compile(r"^(?:" + PROMPT + r"\s*)?([1-9])\.\s+\S")
BOX_SIDES = "│┃|"  # a dialog drawn inside a box: its side borders are not part of the text
DIALOG_KEYS = {str(d) for d in range(1, 10)} | {"Escape"}
MULTI_KEYS = {"Down", "Enter"}  # a multi-select question's own keys (the answer to a card): Down to reach its Submit row, Enter on it
SETTLE_S = 0.15  # the wait after a key for the pane to draw it, before the screen is read again
STOP_KEY = "C-c"  # the second key of Stop (Escape is the first): only the Stop endpoint sends it
# the keys the Shell drawer's key row may send to the shell session (tmux key names): the phone's row (Esc, Tab, Ctrl, the
# arrows, Ctrl+C) and the Ctrl-letter a sticky Ctrl turns a typed letter into. Never free text: send-keys without -l would read
# a longer string as a key name or as literal text, so only these exact names pass.
SHELL_KEYS = frozenset({"Escape", "Tab", "Up", "Down", "Left", "Right", "Enter", "BSpace"}
                       | {f"C-{c}" for c in string.ascii_lowercase})
LIVE_LINES = 40   # the most lines of a running command's screen the chat shows
LIVE_LINE_CHARS = 400
# a spinner / status line Claude Code draws under a running command: "✻ Running… (12s · esc to interrupt)"
STATUS_RE = re.compile(r"esc to interrupt|ctrl\+c to (?:interrupt|cancel|stop)|^[✻✶✳✢✽·*●⏺]\s*\S+…(?:\s*\(.*\))?$", re.I)


# What Claude Code 2.1.312 draws while a `!` command runs (a real-pane check): the command's echo "! <command>",
# its output folded to a few lines, "+14 lines (18s)", "(ctrl+b ctrl+b (twice) to run in background)", and, under the input
# box that stays on screen, a footer with "esc to interrupt". The transcript has no record of the command until it ends.
INTERRUPT_RE = re.compile(r"esc to interrupt", re.I)
BG_HINT_RE = re.compile(r"ctrl\+b.*run in background", re.I)
# the elapsed-time line Claude Code 2.1.312 draws under a running `!` command, whole line after the "⎿" glyph and the
# indent are dropped: "+14 lines (18s)" after output, a bare "(4s)" after short output, "Running… (3s)" for a quiet one
FOLD_TIMER_RE = re.compile(r"^(?:\+\d+ lines? )?(?:Running… )?\((?:\d+h )?(?:\d+m )?\d+s\)$")
BANG_ECHO_RE = re.compile(r"^!\s+(\S.*)$")  # the echo is at column 0
TURN_GLYPHS = ("●", "⏺", "❯")  # a line at column 0 that starts with one begins a reply, a tool call or a prompt of the owner's


class TmuxError(RuntimeError):
    pass


async def run_tmux(settings: Settings, *args: str, stdin: bytes | None = None, timeout: float = 10) -> str:
    cmd = ["tmux"]
    if settings.tmux_socket_name:
        cmd += ["-L", settings.tmux_socket_name]
    cmd += list(args)
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    if proc.returncode != 0:
        raise TmuxError(f"tmux {args[0]}: {err.decode(errors='replace').strip() or proc.returncode}")
    return out.decode(errors="replace")


_shell_locks: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = weakref.WeakKeyDictionary()


def _shell_lock() -> asyncio.Lock:
    """The shell lock of the running event loop, made on first use: one lock shared by two loops (a test's, a reload's) would
    be bound to the first."""
    loop = asyncio.get_running_loop()
    lock = _shell_locks.get(loop)
    if lock is None:
        lock = _shell_locks[loop] = asyncio.Lock()
    return lock


async def ensure_shell_session(settings: Settings) -> bool:
    """Make sure the Shell drawer's tmux session exists; True when this call created it. ttyd-tmux-attach only
    attaches to a session that is already there (otherwise it asks), so this is called when sala-web starts (app.bring_up_shell, only
    when a tmux server answers), by `POST /api/shell/open` (the drawer before its iframe loads, the full-size page before its frame
    when ?arg is the Shell session). Only the one configured name is ever made here, never another a page asks for. The
    session is a plain login bash in the home directory: `new-session -d -s <SALA_SHELL_SESSION> -c ~ bash -l`. An existing session is
    never restarted or sent anything (`=` makes the name an exact match); both paths only set its window option `scroll-on-clear off`.
    Two calls at once, or a second sala-web, are safe: the loser of the race
    sees "duplicate session" and re-checks."""
    async with _shell_lock():
        if await _has_session(settings, SHELL_SESSION):
            await _shell_scroll_on_clear_off(settings)
            return False
        try:
            await run_tmux(settings, "new-session", "-d", "-s", SHELL_SESSION, "-c", os.path.expanduser("~"), "bash", "-l")
        except TmuxError:
            if await _has_session(settings, SHELL_SESSION):
                await _shell_scroll_on_clear_off(settings)
                return False
            raise
        await _shell_scroll_on_clear_off(settings)
        return True


async def server_running(settings: Settings) -> bool:
    """True when a tmux server answers on this app's socket. `new-session` would start one, so a caller that must not start a
    server (sala-web's own start-up, which would otherwise bring up a bare tmux server ahead of sala's restore) asks first."""
    try:
        await run_tmux(settings, "list-sessions", "-F", "#{session_name}")
    except TmuxError:
        return False
    return True


async def _shell_scroll_on_clear_off(settings: Settings) -> None:
    """Turn `scroll-on-clear` off on the Shell session's window (this session only; the global tmux config is not touched).
    Why: the Shell's `bash -l` loads ble.sh, which redraws its prompt with `\\r\\e[J` on every terminal resize. With the prompt on
    the pane's top row, tmux 3.6 takes that `\\e[J` at home for a full clear and, with the default `scroll-on-clear on`, pushes
    the screen into scrollback; ttyd resizes on attach and the drawer on every height change, so stray bare-prompt lines pile
    up in the history and show when a drag-select scrolls into copy mode. The cost: `clear` in the Shell no longer keeps the
    old screen in scrollback. Setting an option is idempotent, so every ensure call does it, which also reaches a Shell that
    is already running. A tmux without the option refuses it; that is ignored."""
    try:
        await run_tmux(settings, "set-option", "-w", "-t", "=" + SHELL_SESSION + ":", "scroll-on-clear", "off")
    except TmuxError:
        pass


async def _has_session(settings: Settings, name: str) -> bool:
    try:
        await run_tmux(settings, "has-session", "-t", "=" + name)
    except TmuxError:
        return False
    return True


async def send_shell_key(settings: Settings, key: str) -> None:
    """One key from SHELL_KEYS into the Shell session's active pane, and nowhere else. Nothing outside the list is sent."""
    if key not in SHELL_KEYS:
        raise TmuxError(f"refusing to send key {key!r}")
    if not await _has_session(settings, SHELL_SESSION):
        raise TmuxError("the shell is not running")
    await run_tmux(settings, "send-keys", "-t", "=" + SHELL_SESSION + ":", key)


def _check_pane(pane: str) -> None:
    if not PANE_RE.match(pane or ""):
        raise TmuxError(f"bad pane id {pane!r}")


async def pane_pid(settings: Settings, pane: str) -> int:
    _check_pane(pane)
    out = await run_tmux(settings, "display-message", "-p", "-t", pane, "#{pane_id} #{pane_pid}")
    parts = out.split()
    # display-message on a missing pane can print nothing and still exit 0
    if len(parts) != 2 or parts[0] != pane or not parts[1].isdigit():
        raise TmuxError(f"no pane {pane} on this tmux server")
    return int(parts[1])


async def capture(settings: Settings, pane: str) -> str:
    _check_pane(pane)
    return await run_tmux(settings, "capture-pane", "-e", "-p", "-t", pane)


async def paste(settings: Settings, pane: str, text: str) -> None:
    """Bracketed paste of text into the pane, through a uniquely named buffer that paste-buffer -d deletes."""
    _check_pane(pane)
    buf = f"sala-web-{secrets.token_hex(6)}"
    await run_tmux(settings, "load-buffer", "-b", buf, "-", stdin=text.encode())
    await run_tmux(settings, "paste-buffer", "-p", "-d", "-b", buf, "-t", pane)


async def send_enter(settings: Settings, pane: str) -> None:
    _check_pane(pane)
    await run_tmux(settings, "send-keys", "-t", pane, "Enter")


async def send_key(settings: Settings, pane: str, key: str) -> None:
    """One keypress into the pane: a digit 1-9 (Claude Code's selection dialogs pick that option at once, no Enter),
    Escape (cancel), Down or Enter (a multi-select question's, MULTI_KEYS), or Ctrl-C (the Stop button's second key).
    Nothing else is ever sent this way."""
    _check_pane(pane)
    if key not in DIALOG_KEYS and key not in MULTI_KEYS and key != STOP_KEY:
        raise TmuxError(f"refusing to send key {key!r}")
    await run_tmux(settings, "send-keys", "-t", pane, key)


async def send_now_chord(settings: Settings, pane: str) -> None:
    """Ctrl+X Ctrl+S into the pane, Claude Code's "send the waiting messages now". Only the send-now route presses it, and only after
    sendnow.py's checks of the screen and the transcript (elsewhere the chord can submit a draft or cancel a call)."""
    _check_pane(pane)
    await run_tmux(settings, "send-keys", "-t", pane, "C-x", "C-s")


def above_box(captured: str) -> list[str]:
    """The captured lines above the input box's top rule (escape sequences kept); [] when there is no box."""
    lines = captured.split("\n")
    used = _used_box(lines)
    return lines[:max(used[0] - 1, 0)] if used else []


def _visible_runs(line: str) -> list[tuple[str, bool]]:
    """Split a captured line (capture-pane -e) into (text, dim) runs, dropping escape sequences.

    Claude Code draws its placeholder with the cursor on the first character: that cell is reverse video and the rest
    is dim (tmux writes the change as ESC[0;2m). A reverse-video run right before a dim run is the first character of
    that dim text, so it is returned as dim; a cursor after or inside typed text is not followed by dim text and stays
    typed.
    """
    line = OSC_RE.sub("", line)
    line = OTHER_ESC_RE.sub("", line)
    raw: list[tuple[str, bool, bool]] = []
    dim = False
    rev = False
    pos = 0
    for m in CSI_RE.finditer(line):
        if m.start() > pos:
            raw.append((line[pos:m.start()], dim, rev))
        pos = m.end()
        if m.group(2) != "m":
            continue
        params = m.group(1).replace(":", ";").split(";") if m.group(1) else [""]
        k = 0
        while k < len(params):
            p = params[k]
            if p in ("", "0"):
                dim = rev = False
            elif p == "22":
                dim = False
            elif p == "2":
                dim = True
            elif p == "7":
                rev = True
            elif p == "27":
                rev = False
            elif p in ("38", "48", "58"):
                if k + 1 < len(params) and params[k + 1] == "5":
                    k += 2
                elif k + 1 < len(params) and params[k + 1] == "2":
                    k += 4
            k += 1
    if pos < len(line):
        raw.append((line[pos:], dim, rev))
    return [(t, d or (r and i + 1 < len(raw) and raw[i + 1][1])) for i, (t, d, r) in enumerate(raw)]


def plain(line: str) -> str:
    return "".join(t for t, _ in _visible_runs(line))


RULE_LABEL_MAX = 40       # the longest label with spaces in it (a label like "↑ 1 more", or a short name)
RULE_NAME_MAX = 64        # the longest label that is one word, which is how a session name reads
RULE_LABELS_MAX = 3       # "↑ N more" and the session name are what Claude Code draws; one spare
RULE_GAP_RE = re.compile(RULE_CHAR + "{2,}")
# the input box's top rule with a session title of any length in it (only ever read with the box under it: _rules)
TITLED_RULE_RE = re.compile(RULE_CHAR + r"{3,} .*\S.* " + RULE_CHAR + "+")


def _is_rule(line: str) -> bool:
    """A horizontal rule: mostly rule characters, or a run of them, one or more labels, and rule characters again.

    Claude Code draws labels inside the rule of the input box: the session name ("──── name ─────"), and, on the top
    rule of a box that has scrolled, "↑ N more" in front of it ("──── ↑ 1 more ──── name ──"). A long name or a narrow
    pane leaves far less than the 60% of rule characters a plain rule needs (a 25-character name at 80 columns leaves
    about 20%), and the pane can draw a single rule character after the last label ("───────── example-engineer ─").
    So a line counts too when it starts with a run of 3 or more rule characters, ends with 1 or more, and between
    them holds up to three labels set off by spaces and separated by runs of 2 or more rule characters. A label is
    either at most 40 characters or a single word of at most 64 (a session name; prose has spaces). Rule characters
    must be at least 40% of the line around one label and at least 10% around several (the labels take most of the
    width there), and the whole line at least 10 characters.
    """
    s = plain(line).replace("\u00a0", " ").strip()
    if len(s) < 10:
        return False
    n = s.count(RULE_CHAR)
    if n >= 0.6 * len(s):
        return True
    lead = len(s) - len(s.lstrip(RULE_CHAR))
    trail = len(s) - len(s.rstrip(RULE_CHAR))
    if lead < 3 or trail < 1:
        return False
    labels = RULE_GAP_RE.split(s[lead:len(s) - trail])
    if len(labels) > RULE_LABELS_MAX or n < (0.4 if len(labels) == 1 else 0.1) * len(s):
        return False
    for label in labels:
        word = label.strip()
        if label[:1] != " " or label[-1:] != " " or not word:
            return False
        if len(word) > RULE_LABEL_MAX and (len(word) > RULE_NAME_MAX or word.split() != [word]):
            return False
    return True


def _is_block_border(line: str) -> bool:
    """A line made only of block-element border characters (U+2581-U+2588 and U+2594, the upper one eighth block the startup banner
    draws its box with): the end of whatever sits above a dialog on a fresh pane. lib/stuck.sh keeps the same set (BLOCK in sq_read)."""
    s = plain(line).replace(" ", " ").strip()
    return len(s) >= 3 and BLOCK_BORDER_RE.fullmatch(s) is not None


def _glyph(line: str) -> str | None:
    """The box glyph a line starts with (❯, or ! in shell mode), or None."""
    t = plain(line).replace("\u00a0", " ").lstrip()
    return next((g for g in BOX_GLYPHS if t.startswith(g)), None)


def _rules(lines: list[str]) -> list[int]:
    """The rule lines a box is read between: what _is_rule accepts, and the box's top rule with a long title.

    A session title with spaces can be any length and can leave few rule characters in a narrow pane, which reads like
    prose. So such a line counts only right above a box: the next line starts with the box glyph at column 0 (or the
    title line says "↑ N more"), the lines after it are blank or indented, and the next rule is a plain one (or
    "↓ N more")."""
    rules = [i for i, ln in enumerate(lines) if _is_rule(ln)]
    titled = []
    for top, ln in enumerate(lines[:-1]):
        if top in rules or not TITLED_RULE_RE.fullmatch(plain(ln).rstrip()):
            continue
        if not (plain(lines[top + 1]).startswith(BOX_GLYPHS) or MORE_ABOVE_RE.search(plain(ln))):
            continue
        bottom = next((i for i in rules if i > top + 1), None)
        if bottom is None:
            continue
        end = plain(lines[bottom]).strip()
        inside = (plain(x).replace("\u00a0", " ") for x in lines[top + 2:bottom])
        closes = not end.strip(RULE_CHAR) or MORE_BELOW_RE.search(end)
        if closes and all(not x.strip() or x[0] == " " for x in inside):
            titled.append(top)
    return sorted(rules + titled)


def _box(lines: list[str], rule_idx: list[int]):
    """Yield (first, bottom, glyph) for each candidate input box, last one first: a rule, then a line starting with a
    box glyph; bottom is the next rule after it, or None (never for a shell-mode box).

    A box that holds more lines than it shows has scrolled its glyph line out of view: its top rule then carries an
    "↑ N more" label and the first visible line is a continuation line with no glyph. That is a box too, when a bottom
    rule closes it with at least one line between; its glyph is None. A label like that over no closing rule is not
    a box, nor is any other label."""
    for top in reversed(rule_idx):
        first = top + 1
        if first >= len(lines):
            continue
        if MORE_ABOVE_RE.search(plain(lines[top])):
            bottom = next((i for i in rule_idx if i > top), None)
            if bottom is not None and bottom > first:
                yield first, bottom, None
            continue
        glyph = _glyph(lines[first])
        if not glyph:
            continue
        bottom = next((i for i in rule_idx if i > first), None)
        if glyph == SHELL and bottom is None:
            continue  # the footer hint "! for bash mode" under every empty box starts with "!", a box needs its bottom rule
        yield first, bottom, glyph


def _used_box(lines: list[str]):
    """(first, bottom, glyph) of the input box input_box reads: the last candidate box that has a bottom rule, or None."""
    rule_idx = _rules(lines)
    return next(((first, bottom, glyph) for first, bottom, glyph in _box(lines, rule_idx) if bottom is not None), None)


def input_box(captured: str) -> tuple[str, str]:
    """Find Claude Code's input box (a line starting with ❯, or ! in shell mode, between two horizontal rules) and
    say whether it holds text. Dim text is the placeholder suggestion and counts as empty. A box scrolled past its
    glyph line (its top rule says "↑ N more") has no glyph line to find: it holds text by definition, and its visible
    text is the lines between its two rules.

    Returns ("empty" | "text" | "missing", the box's visible text).
    """
    lines = captured.split("\n")
    used = _used_box(lines)
    if used is None:
        return "missing", ""
    first, bottom, glyph = used
    content_chars: list[str] = []
    all_text: list[str] = []
    for i in range(first, bottom):
        runs = _visible_runs(lines[i])
        if i == first and glyph:
            # drop everything up to and including the prompt glyph
            seen = False
            kept: list[tuple[str, bool]] = []
            for t, d in runs:
                if not seen and glyph in t:
                    t = t.split(glyph, 1)[1]
                    seen = True
                elif not seen:
                    continue
                kept.append((t, d))
            runs = kept
        for t, d in runs:
            all_text.append(t)
            if not d:
                content_chars.append(t)
        all_text.append("\n")
    visible = "".join(content_chars).replace(" ", " ").strip()
    # a scrolled box (no glyph) always holds text: its glyph line is out of view and "↑ N more" says so
    return ("text" if visible or glyph is None else "empty"), "".join(all_text).replace(" ", " ").strip()


def _box_rows(captured: str) -> tuple[str, ...]:
    """The rows between the input box's rules as plain text, trailing spaces dropped: what clear_box compares to see whether a
    key changed the box. input_box's text strips the blank line a Ctrl+U leaves behind, so it cannot tell that key from none."""
    lines = captured.split("\n")
    used = _used_box(lines)
    if used is None:
        return ()
    first, bottom, _ = used
    return tuple(plain(ln).replace("\u00a0", " ").rstrip() for ln in lines[first:bottom])


def shown_text(box_text: str) -> str:
    """The text input_box read, as the page shows it and as Replace echoes it back: the two spaces Claude Code indents every
    line after the first with (they sit under the "\u276f ") are dropped, so the lines read as the owner typed them."""
    first, *rest = box_text.split("\n")
    return slashesc.unescape("\n".join([first, *(ln[2:] if ln.startswith("  ") else ln for ln in rest)]))


RETRY_MIN_PARTIAL = 12  # characters a part of the retried message must have to count as the message


def box_hidden(captured: str) -> tuple[bool, bool]:
    """(above, below): whether the input box input_box reads has lines out of view. above is true when its top rule
    says "↑ N more" (its first lines have scrolled out), below when its bottom rule says "↓ N more" (its last lines are
    cut off). Both are read from the rules of that very box, never from another rule in the pane; (False, False) when
    there is no box."""
    lines = captured.split("\n")
    used = _used_box(lines)
    if used is None:
        return False, False
    first, bottom, _ = used
    return (bool(MORE_ABOVE_RE.search(plain(lines[first - 1]))),
            bool(MORE_BELOW_RE.search(plain(lines[bottom]))))


CURSOR_AT_END_RE = re.compile(r"\x1b\[(?:[0-9;]*;)?7m[ \u00a0](?:\x1b\[[0-9;]*m)*$")


def box_trailing_spaces(captured: str) -> int:
    """The spaces that end the input box's last row, which input_box strips, without the reverse-video cell of a cursor
    drawn after them. `capture-pane` keeps them only when that cell follows, so with the cursor elsewhere the answer is 0."""
    lines = captured.split("\n")
    used = _used_box(lines)
    if used is None:
        return 0
    raw = lines[used[1] - 1]
    row = plain(raw).replace("\u00a0", " ")
    return max(len(row) - len(row.rstrip(" ")) - bool(CURSOR_AT_END_RE.search(raw)), 0)


def retry_matches(box_text: str, message: str, above: bool = False, below: bool = False) -> bool:
    """True when the input box's visible text is the message being retried. A box that shows all of its text must
    equal the message. A part counts only on the side the box says is hidden (above and below come from box_hidden):
    with only "↑ N more" the text may be the message's tail, with only "↓ N more" its head, with both a slice of it
    (contained in it); a part must have at least RETRY_MIN_PARTIAL characters. Whitespace is ignored: the pane wraps
    lines at its own width, in the middle of a word when the word is longer than the line, and indents the lines it
    continues."""
    box, msg = "".join(slashesc.unescape(box_text).split()), "".join(slashesc.unescape(message).split())
    if not box or not msg:
        return False
    if box == msg:
        return True
    if len(box) < RETRY_MIN_PARTIAL:
        return False
    if above and below:
        return box in msg
    if above:
        return msg.endswith(box)
    if below:
        return msg.startswith(box)
    return False


def shell_mode(captured: str) -> bool:
    """True when the last input box is in shell mode (its first glyph is !, not ❯)."""
    lines = captured.split("\n")
    rule_idx = _rules(lines)
    for _first, bottom, glyph in _box(lines, rule_idx):
        if bottom is not None:
            return glyph == SHELL
    return False


def count_chips(captured: str) -> int:
    lines = captured.split("\n")
    rule_idx = _rules(lines)
    for first, bottom, _glyph_ in _box(lines, rule_idx):
        bottom = len(lines) if bottom is None else bottom
        return len(CHIP_RE.findall("\n".join(plain(ln) for ln in lines[first:bottom])))
    return 0


def dialog(captured: str) -> tuple[list[str], str]:
    """Find a numbered selection dialog in the pane: Claude Code's permission prompts and menus draw "❯ 1. Yes" on
    the focused option and "  2. No" on the others, below a horizontal rule.

    The options are the run 1, 2, 3... that holds the last focused line, below the last rule above it. Returns (the
    option numbers as strings, the dialog's visible text, which tells one dialog from the next), or ([], "").
    """
    raw = captured.split("\n")
    lines = [plain(ln).replace("\u00a0", " ").strip().strip(BOX_SIDES).strip() for ln in raw]
    focused = next((i for i in range(len(lines) - 1, -1, -1)
                    if lines[i].startswith(PROMPT) and OPTION_RE.match(lines[i])), None)
    if focused is None:
        return [], ""
    top = next((i for i in range(focused - 1, -1, -1) if _is_rule(raw[i]) or _is_block_border(raw[i])), -1) + 1
    options: list[str] = []
    first = last = -1
    for i in range(top, len(lines)):
        m = OPTION_RE.match(lines[i])
        if not m:
            continue
        n = m.group(1)
        if n == str(len(options) + 1):
            options.append(n)
            first = i if n == "1" else first
            last = i
        elif i <= focused:
            # the count broke above the focused line: what came before was a list, not this dialog
            options, first, last = (["1"], i, i) if n == "1" else ([], -1, -1)
        else:
            break
    if not options or not first <= focused <= last:
        return [], ""
    text = "\n".join(ln.replace(PROMPT, " ").strip() for ln in lines[top:last + 1] if ln)
    return options, text


CHECK_ROW_RE = re.compile(r"^(?:" + PROMPT + r"\s*)?([1-9])\.\s+\[([ ✔xX])\]\s*(\S.*)$")   # "1. [ ] Alpha", "2. [✔] Beta"
SUBMIT_ROW_RE = re.compile(r"^(?:" + PROMPT + r"\s*)?(Submit|Next)$")   # "Next" when the question is not the last one (Claude Code 2.1.332: submitButtonText)
FREE_TEXT_LABEL = "Type something"   # the multi-select question's last row: the free-text answer, which a button cannot give
# A question whose options carry previews (AskUserQuestion, one answer only), as Claude Code 2.1.332 draws it: the options in a left
# column (numbers and labels, no descriptions), a gap, and a framed box with the focused option's preview, its top border on the first
# option's line; a "Notes:" row under the box; the footer says "n to add notes".
PREVIEW_TOP_RE = re.compile(r"^(\s*(?:" + PROMPT + r"\s*)?1\.\s+\S.*?\s{3,})\u250c(\u2500+)\u2510$")
PREVIEW_FOOTER_START = "Enter to select"
PREVIEW_FOOTER_MARK = "n to add notes"   # no permission dialog and no question without previews offers notes


def multi_dialog(captured: str) -> dict | None:
    """The multi-select question Claude Code draws in the pane (AskUserQuestion with several answers allowed), or None. Its options are rows
    "1. [ ] Alpha" ("[✔]" once chosen) with their descriptions under them, the last row being "Type something" (the free-text answer), and a row
    "Submit" under them; the focus mark sits on one of those rows. A digit toggles that option, Down moves the focus a row, and Enter on Submit goes
    on to the answers' review (a numbered dialog of its own). Read from panes of Claude Code 2.1.332 (tests/fixtures/capture-ask-multi*.txt).

    Returns {"rows": [{"n", "label", "description", "checked", "focused"}], "focus": the focused row's number, "submit", or None, "title": the
    words above the rows, "text": the dialog's text}: the rows are the run 1, 2, 3... that ends right above the Submit row, below the last rule
    above it. None for any other screen."""
    raw = captured.split("\n")
    lines = [plain(ln).replace("\u00a0", " ").strip().strip(BOX_SIDES).strip() for ln in raw]
    submit = next((i for i in range(len(lines) - 1, -1, -1) if SUBMIT_ROW_RE.match(lines[i])), None)
    if submit is None:
        return None
    top = next((i for i in range(submit - 1, -1, -1) if _is_rule(raw[i])), -1) + 1
    rows: list[dict] = []
    first = submit
    for i in range(top, submit):
        m = CHECK_ROW_RE.match(lines[i])
        if m:
            if m.group(1) != str(len(rows) + 1):
                return None
            first = min(first, i)
            rows.append({"n": len(rows) + 1, "label": m.group(3).strip(), "description": "", "checked": m.group(2) != " ",
                         "focused": lines[i].startswith(PROMPT)})
        elif rows and lines[i]:
            rows[-1]["description"] = (rows[-1]["description"] + " " + lines[i]).strip()
    if len(rows) < 2:      # a real one holds an option and the free-text row at least
        return None
    focus = "submit" if lines[submit].startswith(PROMPT) else next((r["n"] for r in rows if r["focused"]), None)
    button = SUBMIT_ROW_RE.match(lines[submit]).group(1)   # "Submit" on the last question, "Next" before it: the row the picks go on through
    return {"rows": rows, "focus": focus, "button": button, "title": "\n".join(ln for ln in lines[top:first] if ln and ln[0] not in "←→"),   # not the tab bar ("← ☐ Pick ✔ Submit →")
            "text": "\n".join(ln.replace(PROMPT, " ").strip() for ln in lines[top:submit + 1] if ln)}


# A window with no numbered options, such as /auto-mode-setup, /config or /permissions (read from panes of Claude Code
# 2.1.358): drawn under a rule where the input box was, its words indented, and a last paragraph of key hints apart by
# "·", one of them "Esc to ...".
ESC_HINT_RE = re.compile(r"esc to (?:cancel|close|exit|go back)", re.I)
# Windows that ask for consent or an account keep their own handling, since Esc there quits Claude Code or refuses
# something. Claude Code's yes/no questions (folder trust, a new API key) say "enter to confirm"; the other words cover
# one that draws another footer. They are looked for in all of the window, not in its title alone.
CONSENT_RE = re.compile(r"\btrust\b|\b(?:sign|log)(?:ing|ging)?[ -]?in\b|\bAPI key\b|\bdo you want to\b|enter to confirm",
                        re.I)
BOX_DRAWING = "\u256d\u256e\u2570\u256f\u250c\u2510\u2514\u2518\u251c\u2524\u2502\u2503"   # a line that starts so is part of a box
# the prompt history search (Ctrl+R) is told by this hint and keeps what it had: overlay() holds the keys, and no card
HISTORY_SEARCH_HINT = "ctrl+s to change scope"
CLOSE_WAIT_S = 3.0   # how long the window has to leave the screen after its one Escape


def _drawn(line: str) -> bool:
    """A line of a window that is a rule or part of a box, not words."""
    s = plain(line).strip()
    return _is_rule(line) or (bool(s) and s[0] in BOX_DRAWING)


def _window_top(raw: list[str]) -> tuple[int, bool] | None:
    """(the window's outer top line, whether it is the upper-block line), or None when it can not be told for certain.
    Claude Code 2.1.358 draws a line of U+2594 over a command's window, and the last one is it, whatever rules or boxes
    the window draws under it. Without one, only a screen with a single plain rule says where the window starts."""
    block = next((i for i in range(len(raw) - 1, -1, -1)
                  if (s := plain(raw[i]).strip()) and len(s) >= 3 and not s.strip("\u2594")), None)
    if block is not None:
        return block, True
    rules = [i for i, ln in enumerate(raw) if _is_rule(ln) and plain(ln).strip()[0] not in BOX_DRAWING]
    return (rules[0], False) if len(rules) == 1 else None


def window_card(captured: str) -> dict | None:
    """The card of a window with no numbered options that says how to leave it, or None: {"kind": "window", "title",
    "body", "text", "same", "options": [], "focus": None}. "text" is the title, the body and the key hints: what an
    answer names the window by, so a card drawn before the window changed closes nothing. "same" is the first line and
    the key hints: whether this window is still the one on screen (its body changes as it is used). "title" is "" when
    the first line can not be told to be the window's title: it is a rule or a box, or the top is a plain rule with no
    turn of the conversation above it (the window's own top may have scrolled away); the page then says a neutral one.

    All of these hold, or it is None: no input box can be read; the window's top is certain (_window_top); under it
    there is text, and then, as the screen's last paragraph of at most two lines, key hints one of which is "Esc to
    cancel/close/exit/go back"; every line there but a rule is indented (a turn of the conversation starts in the first
    column) and none is a numbered option or says "esc to interrupt"; no line says anything of consent or an account
    (CONSENT_RE; under a plain rule the whole screen is looked through). Under a plain rule it gives way to a numbered
    dialog read higher up; under the upper-block line a numbered line higher up is the conversation's."""
    if input_box(captured)[0] != "missing":
        return None
    raw = captured.split("\n")
    found = _window_top(raw)
    if found is None:
        return None
    top, block = found
    lines = [plain(ln).replace("\u00a0", " ").rstrip() for ln in raw]
    area = lines[top + 1:]
    while area and not area[-1]:
        area.pop()
    start = next((i + 1 for i in range(len(area) - 1, -1, -1) if not area[i]), 0)
    head, foot = area[:start], area[start:]
    while head and not head[0]:
        head.pop(0)
    while head and not head[-1]:
        head.pop()
    if not head or not 1 <= len(foot) <= 2 or any(ln and ln[0] != " " and not _is_rule(ln) for ln in area):
        return None
    hints = [h.strip() for h in " ".join(" ".join(foot).split()).split("\u00b7")]
    if HISTORY_SEARCH_HINT in hints or not any(ESC_HINT_RE.fullmatch(h) for h in hints):
        return None
    searched = area if block else lines
    words = " ".join(" ".join(ln.strip().strip(BOX_SIDES) for ln in searched).split())
    if CONSENT_RE.search(words) or INTERRUPT_RE.search(" ".join(area)):
        return None
    if any(OPTION_RE.match(ln.strip().strip(BOX_SIDES).strip()) for ln in area):
        return None
    if not block and (preview_dialog(captured) or multi_dialog(captured) or dialog(captured)[0]):
        return None
    first = " ".join(head[0].split())
    titled = not _drawn(head[0]) and (block or any(ln and ln[0] != " " for ln in lines[:top]))
    body = textwrap.dedent("\n".join(head[1:] if titled else head)).strip("\n")
    title, keys = first if titled else "", " \u00b7 ".join(hints)
    return {"kind": "window", "text": "\n".join((title, body, keys)), "same": first + "\n" + keys, "title": title,
            "body": body, "options": [], "focus": None}


async def close_window(settings: Settings, pane: str, window: dict) -> str:
    """One Escape into the window `window` (window_card's answer), then the screen is read until it has left. "closed":
    the input box is back and neither a window nor a numbered dialog shows. "other": another window or a numbered dialog
    shows, or no input box came back within CLOSE_WAIT_S. "stays": the same window is still there then. The key is never
    pressed again. The caller holds the pane's send lock."""
    await send_key(settings, pane, "Escape")
    deadline = time.monotonic() + CLOSE_WAIT_S
    while True:
        await asyncio.sleep(SETTLE_S)
        shot = await capture(settings, pane)
        now = window_card(shot)
        same = now is not None and now["same"] == window["same"]
        if not same:
            if card(shot, True) is not None:
                return "other"
            if input_box(shot)[0] != "missing":
                return "closed"
        if time.monotonic() >= deadline:
            return "stays" if same else "other"


def card(captured: str, vm: bool = False) -> dict | None:
    """What the page draws as a card with buttons for the question, dialog or window the pane shows, or None (nothing
    is drawn then). {"kind": "choice" | "multi", "text": the dialog's words (an answer names them to say which dialog
    it is for),
    "title": the words above the options, "options": [{"n", "label", "description", "checked"}], "focus"}, and "free",
    the number of the "Type something" row, on a question that has one. Only a screen where overlay() says something
    sits over the prompt box counts, so a numbered line of the conversation is never a card. The free-text row of a
    multi-select question is left out of the options: a button cannot type. `vm` as in overlay()."""
    if not overlay(captured, vm):
        return None
    w = window_card(captured)
    if w is not None:
        return w
    p = preview_dialog(captured)   # first: a preview may draw anything, numbered rows and a "Submit" included
    if p is not None:
        return p
    m = multi_dialog(captured)
    if m is not None:
        options = [{k: r[k] for k in ("n", "label", "description", "checked")} for r in m["rows"] if r["label"] != FREE_TEXT_LABEL]
        free = next((r["n"] for r in m["rows"] if r["label"] == FREE_TEXT_LABEL), None)
        return {"kind": "multi", "text": m["text"], "title": m["title"], "options": options, "focus": m["focus"],
                "button": m["button"], **({"free": free} if free else {})} if options else None
    numbers, text = dialog(captured)
    if not numbers:
        return None
    head: list[str] = []
    options: list[dict] = []
    for ln in text.split("\n"):
        found = OPTION_RE.match(ln)
        if found and found.group(1) == str(len(options) + 1):
            options.append({"n": len(options) + 1, "label": ln.split(".", 1)[1].strip(), "description": "", "checked": False})
        elif options:
            options[-1]["description"] = (options[-1]["description"] + " " + ln).strip()
        else:
            head.append(ln)
    if len(options) != len(numbers):
        return None
    free = next((o["n"] for o in options if o["label"].rstrip(".") == FREE_TEXT_LABEL), None)
    return {"kind": "choice", "text": text, "title": "\n".join(head), "options": options, "focus": focused_option(captured),
            "preview": False, **({"free": free} if free else {})}


def _squash(words: str) -> str:
    """The words without spaces and rule characters: typed words wrap anywhere, and a row's description may take in the
    rule under it."""
    return "".join(c for c in words if not c.isspace() and c != RULE_CHAR)


def question_focus(captured: str, got: dict, row: str, marks: set[int], vm: bool = False) -> int | str | None:
    """Where the focus is (a row's number, "submit", or 0 for elsewhere) when the screen still shows the question of
    card `got`: the same words above the options, every other option as it was, `row` in its "Type something" row and,
    on a multi-select question, exactly `marks` set. None for any other screen. `vm` as in overlay()."""
    if not overlay(captured, vm):
        return None
    free = got["free"]
    if got["kind"] == "multi":
        seen = multi_dialog(captured)
        if seen is None or {r["n"] for r in seen["rows"] if r["checked"]} != marks:
            return None
        rows = seen["rows"]
    else:
        seen = card(captured, vm)
        if seen is None or seen["kind"] != "choice":
            return None
        rows = seen["options"]
    if seen["title"] != got["title"] or len(rows) < free:
        return None
    if _squash(rows[free - 1]["label"] + rows[free - 1]["description"]) != _squash(row):
        return None
    others = [[(o["label"], o["description"]) for o in side if o["n"] != free] for side in (rows, got["options"])]
    return (seen["focus"] or 0) if others[0] == others[1] else None


def _cells(ch: str) -> int:
    """The terminal cells one character takes (a Korean or other wide character two, a combining mark none)."""
    if unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def _left_of(line: str, cells: int) -> str:
    """The part of a screen line left of cell `cells`."""
    used = 0
    for i, ch in enumerate(line):
        used += _cells(ch)
        if used > cells:
            return line[:i]
    return line


def preview_dialog(captured: str) -> dict | None:
    """The card of a question with a side-by-side preview, or None for any other screen. It counts only when the screen shows all of it:
    the question's footer (the last block of lines, "Enter to select ... n to add notes ..."), which a permission dialog never draws; the
    top border of the preview box on option 1's line, after the option column; and the box's bottom border, of the same width, under it.
    Spacing alone never makes a preview. Everything from the box's left side on is cut away before the options are read, so no word of a
    preview (a numbered list in it included) is read as an option; "text", which an answer names the question by, holds the question and
    the option column only, so it stays the same while the focus (and with it the preview) moves."""
    raw = captured.split("\n")
    lines = [plain(ln).replace("\u00a0", " ").rstrip() for ln in raw]
    foot: list[str] = []
    for ln in reversed(lines):
        if ln:
            foot.insert(0, ln)
        elif foot:
            break
    words = " ".join(" ".join(foot).split())
    if not words.startswith(PREVIEW_FOOTER_START) or PREVIEW_FOOTER_MARK not in words:
        return None
    top = next((i for i in range(len(lines) - 1, -1, -1) if PREVIEW_TOP_RE.match(lines[i])), None)
    if top is None:
        return None
    frame = PREVIEW_TOP_RE.match(lines[top])
    bottom_border = "\u2514" + frame.group(2) + "\u2518"
    bottom = next((i for i in range(top + 1, len(lines)) if lines[i].endswith(bottom_border)), None)
    if bottom is None:
        return None
    column = sum(map(_cells, frame.group(1)))   # the cell the box starts at; the gap before it is wider than the 2 cells of slack
    start = next((i for i in range(top - 1, -1, -1) if _is_rule(raw[i])), -1) + 1
    head = [ln.strip() for ln in lines[start:top] if ln.strip()]
    options: list[dict] = []
    column_lines: list[str] = []
    focus = None
    for ln in lines[top:]:
        left = _left_of(ln, column - 2).strip()
        if not left or _is_rule(left):   # the option column ends at its first empty row
            break
        found = OPTION_RE.match(left)
        if found and found.group(1) == str(len(options) + 1):
            options.append({"n": len(options) + 1, "label": left.split(".", 1)[1].strip(), "description": "", "checked": False})
            if left.startswith(PROMPT):
                focus = len(options)
        else:   # a long label wraps inside the column (there are no descriptions here)
            options[-1]["label"] += " " + left
        column_lines.append(left.replace(PROMPT, " ").strip())
    if len(options) < 2:
        return None
    return {"kind": "choice", "text": "\n".join(head + column_lines), "title": "\n".join(head), "options": options, "focus": focus,
            "preview": True}


def focused_option(captured: str) -> int | None:
    """The number of the option the focus mark sits on in the numbered dialog the screen shows, or None."""
    for raw in reversed(captured.split("\n")):
        t = plain(raw).replace(" ", " ").strip().strip(BOX_SIDES).strip()
        found = OPTION_RE.match(t) if t.startswith(PROMPT) else None
        if found:
            return int(found.group(1))
    return None


# What Claude Code 2.1.332 draws in the last line of the screen when something sits over the prompt box and a key goes to it, not
# to the box (a real-pane check): the model picker (Alt+P) "... Enter to save · Esc to cancel", the prompt history search (Ctrl+R)
# "ctrl+s to change scope · Esc to cancel", the detailed transcript (Ctrl+O) "Showing detailed transcript · ctrl+o to toggle ...".
# The prompt box's own footer never says either, so the last two non-blank lines (a footer wrapped on a narrow pane runs onto two)
# are the only place looked in: a line quoted higher up the conversation is not an overlay.
OVERLAY_FOOTER_RE = re.compile(r"Esc\s+to\s+cancel\s*$|Showing\s+detailed\s+transcript\b")
# Claude Code 2.1.358 writes these footers in lower case ("tab to amend · esc to cancel"; lib/common.sh reads both)
VM_OVERLAY_FOOTER_RE = re.compile(r"[Ee]sc\s+to\s+cancel\s*$|Showing\s+detailed\s+transcript\b")


def overlay(captured: str, vm: bool = False) -> bool:
    """True when the screen positively shows something over the prompt box that would take an Enter instead of it: a numbered
    dialog with nothing drawn below it (the model picker is one; a numbered line in the conversation above a prompt box, such
    as the owner's own "1. fix this", has the box's rules below it and is not), or the footer of a picker, the history search
    or the transcript view (OVERLAY_FOOTER_RE). False for everything else, a screen where no prompt box can be found
    included: the pane's mod says what the box holds, the screen only refuses.
    `vm`: the question card another machine's page reads here (routes_dialog.py, routes_stream.py). Only then is a
    footer read in lower case too, and a titled rule read as a rule."""
    lines = [plain(ln).replace("\u00a0", " ").strip() for ln in captured.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    # a named session (claude -n, /rename) closes a permission dialog with a rule holding its name (2.1.358).
    # A prompt box can end the screen with such a rule too (blank footer), and it is told by its ❯ row standing right
    # under a rule: a dialog's focused option has text or other options above it, or is not option 1.
    # A plain rule is never looked past
    row = next((i for i in range(len(lines) - 1, 0, -1) if lines[i].strip(BOX_SIDES).strip().startswith(PROMPT)), None)
    option = OPTION_RE.match(lines[row].strip(BOX_SIDES).strip()) if row is not None else None
    boxed = row is not None and (not option or option.group(1) == "1") and bool(
        _is_rule(lines[row - 1]) or TITLED_RULE_RE.fullmatch(lines[row - 1]))
    if vm and lines and TITLED_RULE_RE.fullmatch(lines[-1]) and not boxed:
        lines.pop()
    tail = [ln for ln in lines if ln][-2:]
    if (VM_OVERLAY_FOOTER_RE if vm else OVERLAY_FOOTER_RE).search(" ".join(tail)):
        return True
    if multi_dialog(captured) is not None or window_card(captured) is not None:
        return True
    if not dialog(captured)[0]:
        return False
    focused = next((i for i in range(len(lines) - 1, -1, -1)
                    if lines[i].strip(BOX_SIDES).strip().startswith(PROMPT) and OPTION_RE.match(lines[i].strip(BOX_SIDES).strip())), None)
    # TITLED_RULE_RE too (`vm`): a long session title leaves too few rule characters for _is_rule
    return focused is not None and not any(
        _is_rule(ln) or (vm and TITLED_RULE_RE.fullmatch(ln)) for ln in lines[focused + 1:])


def _is_timer(line: str) -> bool:
    """True for the elapsed-time line of a running command ("+14 lines (18s)", "(4s)", "Running… (3s)"), whatever
    indent or "⎿" glyph it carries: it ticks every second, so it marks the command and is never part of its text."""
    return bool(FOLD_TIMER_RE.match(line.strip().lstrip("⎿").strip()))


def bang_of(captured: str, bang: dict | None = None) -> dict | None:
    """{"command", "text"} of the `!` command running in the captured pane, or None. The pane decides (Claude Code
    2.1.312 writes nothing to the transcript while the command runs and keeps its input box): bang_pane reads the
    capture. The fallback, only when a transcript record `bang` says a command runs: a pane that shows no input box
    at all is that command's, as live_text shows it."""
    got = bang_pane(captured)
    if got is None and bang and input_box(captured)[0] == "missing":
        got = {"command": bang.get("command") or "", "text": live_text(captured, bang.get("command") or "")}
    return got


def bang_pane(captured: str, max_lines: int = LIVE_LINES) -> dict | None:
    """The running `!` command the pane shows, as {"command", "text"}, or None.

    A `!` command leaves nothing in the transcript until it ends and the pane keeps its input box, so the pane is the
    only place to tell. It is running when all of these hold: (1) above the input box (the whole screen when there is
    none) the nearest line that starts a turn at column 0 is the command's echo, "! <command>" (a reply "●", a tool call
    "⏺" or a prompt "❯" nearer than any echo means something else is on screen: a model's own Bash call shows the same
    "ctrl+b … run in background" hint and ends up here); (2) under the echo there is the background hint or the fold
    counter "+N lines (Ns)", a bare "(Ns)" or "Running… (Ns)" (a finished command shows neither: its fold ends in "(ctrl+o to expand)"); (3) "esc to
    interrupt" is on the screen under the echo (the footer, or a status line).

    text is what the command printed: the lines between the echo and the input box, without the hint, the elapsed-time
    line and status lines (the counter ticks every second and would make every capture a change), the "⎿" glyph, the common
    indent and the blank lines at both ends; the last max_lines lines, each cut at LIVE_LINE_CHARS."""
    raw = captured.split("\n")
    lines = [plain(ln).replace(" ", " ").rstrip() for ln in raw]
    box = next(_box(raw, [i for i, ln in enumerate(raw) if _is_rule(ln)]), None)
    end = max(box[0] - 1, 0) if box else len(lines)  # the rule above the input box
    echo, command = None, ""
    for i in range(end - 1, -1, -1):
        m = BANG_ECHO_RE.match(lines[i])
        if m:
            echo, command = i, m.group(1).strip()
            break
        if lines[i].startswith(TURN_GLYPHS):
            return None
    if echo is None:
        return None
    body = lines[echo + 1:end]
    if not any(BG_HINT_RE.search(ln) or _is_timer(ln) for ln in body):
        return None
    if not any(INTERRUPT_RE.search(ln) for ln in lines[echo + 1:]):
        return None
    kept = [ln for ln in body if not (BG_HINT_RE.search(ln) or _is_timer(ln) or STATUS_RE.search(ln.strip()))]
    kept = [re.sub(r"^(\s*)⎿", r"\1 ", ln) for ln in kept]  # the glyph becomes a blank: the first line keeps its column
    indent = min((len(ln) - len(ln.lstrip()) for ln in kept if ln.strip()), default=0)
    kept = [ln[indent:] for ln in kept]
    while kept and not kept[-1].strip():
        kept.pop()
    while kept and not kept[0].strip():
        kept.pop(0)
    return {"command": command, "text": "\n".join(ln[:LIVE_LINE_CHARS] for ln in kept[-max_lines:])}


def live_text(captured: str, command: str = "", max_lines: int = LIVE_LINES) -> str:
    """For a pane with no input box (the fallback for a transcript that does record the command; bang_pane is the
    detection for a Claude Code that keeps its box): the part of a pane's screen worth showing while a `!` command runs: plain text (escape sequences dropped), the part
    below the command's echo (the last line that holds the command's first line; the whole screen when none does), without
    the trailing blank lines, the input area's rules and the footer under them, or the spinner and status lines
    Claude Code draws under the command; at most max_lines lines, the last ones, each cut at LIVE_LINE_CHARS."""
    lines = [plain(ln).replace("\u00a0", " ").rstrip() for ln in captured.split("\n")]
    raw = captured.split("\n")
    first = " ".join(command.split("\n", 1)[0].split())[:60]
    if first:
        echo = next((i for i in range(len(lines) - 1, -1, -1) if first in " ".join(lines[i].split())), None)
        if echo is not None:
            lines, raw = lines[echo + 1:], raw[echo + 1:]
    # the input area's rules and the footer under them (at most 8 lines from the bottom) are not the command's output;
    # a rule higher up is the command's own
    tail = next((i for i, ln in enumerate(raw) if len(raw) - i <= 8 and _is_rule(ln)), None)
    if tail is not None:
        lines = lines[:tail]
    lines = [ln for ln in lines if not STATUS_RE.search(ln.strip())]
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(ln[:LIVE_LINE_CHARS] for ln in lines[-max_lines:])


# --- clearing the input box (the page's Replace) ----------------------------------------------------------------------------
# Measured on Claude Code 2.1.330 and again on 2.1.332 (a one-, two- and three-line paste emptied by clear_box) in a pane of its own (private tmux socket, isolated HOME, nothing submitted): Ctrl+U deletes
# from the cursor to the start of its line, and at a line's start it deletes the newline before it, so it clears a box of N
# lines from the end in 2N-1 presses and Backspace adds nothing; End moves the cursor to the end of its line, and Delete
# removes what lies after the cursor. A paste of four lines or more is one "[Pasted text #1 +3 lines]" chip, which one Ctrl+U
# removes. Ctrl+C would clear the box in one key but also stops a running turn, and on a box already empty it arms "Press Ctrl-C
# again to exit"; a double Escape did not clear it in the same measurement. So neither is used.
EDIT_KEYS = frozenset({"C-u", "End", "Delete", "Left", "BSpace"})
CLEAR_MAX_KEYS = 120       # the keys one clear may send in all; past it the box is reported as not cleared
CLEAR_SETTLE = 0.06        # seconds a redraw gets before the box is read after a key
CLEAR_STALL_SETTLE = 0.15  # the second look at a box that did not change, before the key is judged to have done nothing
# the keys tried, in this order, each time the one before changed nothing: Ctrl+U (the cursor is at the end of the text), End
# then Ctrl+U (the cursor is inside it), Delete (text lies after the cursor); a key that changes the box starts the plan again
CLEAR_PLAN = (("C-u",), ("End", "C-u"), ("Delete",))


async def send_edit_key(settings: Settings, pane: str, key: str) -> None:
    """One editing key into the pane's input box, from EDIT_KEYS only (Ctrl+U, End, Delete, Left, Backspace).
    The page's Replace and the outbox's clearing send them to clear the box, idle compaction to take its own
    `/compact` out. Nothing else is ever sent this way."""
    _check_pane(pane)
    if key not in EDIT_KEYS:
        raise TmuxError(f"refusing to send key {key!r}")
    await run_tmux(settings, "send-keys", "-t", pane, key)


# Up with an empty input box and messages queued behind a running turn pulls every queued message into the box (measured on Claude
# Code 2.1.332: two queued messages, both in the box after one Up, a popAll transcript line each). Only the outbox's take-back sends it,
# and only once it has read the queue and found the box empty. Up is in no other list: with the box empty and no queue it recalls history.
TAKE_BACK_KEYS = frozenset({"Up"})


async def send_take_back_key(settings: Settings, pane: str, key: str) -> None:
    """The one key that takes queued messages back into the input box (TAKE_BACK_KEYS). Nothing else is ever sent this way."""
    _check_pane(pane)
    if key not in TAKE_BACK_KEYS:
        raise TmuxError(f"refusing to send key {key!r}")
    await run_tmux(settings, "send-keys", "-t", pane, key)


async def clear_box(settings: Settings, pane: str) -> tuple[bool, str]:
    """Empty the pane's input box with CLEAR_PLAN's keys, reading the box after every key and stopping as soon as it reads
    empty. Returns (True, "") when it is empty, else (False, why): the box went away, no key changed it, or CLEAR_MAX_KEYS were
    sent. It types nothing else, so a caller that gets False has put no message into a half-cleared box."""
    sent = 0

    async def look() -> tuple[str, str, tuple[str, ...]]:
        captured = await capture(settings, pane)
        state, text = input_box(captured)
        return state, text, _box_rows(captured)

    async def press(key: str, before: tuple[str, ...]) -> tuple[str, str, tuple[str, ...]]:
        # the box after the key; a box that looks unchanged is read once more (a slow redraw is not a key that did nothing)
        nonlocal sent
        sent += 1
        await send_edit_key(settings, pane, key)
        await asyncio.sleep(CLEAR_SETTLE)
        now = await look()
        if holds(now[0], now[2]) and now[2] == before:
            await asyncio.sleep(CLEAR_STALL_SETTLE)
            now = await look()
        return now

    def holds(state: str, rows: tuple[str, ...]) -> bool:
        # a box that reads "text", or reads empty but still has a blank row after the first: the newline a Ctrl+U left, which
        # would put the message on a second line (a placeholder that wraps has no blank row)
        return state == "text" or (state == "empty" and any(not r.strip() for r in rows[1:]))

    state, text, rows = await look()
    while holds(state, rows):
        progressed = False
        for step in CLEAR_PLAN:
            if sent + len(step) > CLEAR_MAX_KEYS:
                return False, f"the input box still holds text after {sent} keys"
            for key in step:
                state, _, now_rows = await press(key, rows)
                if state == "missing":
                    break
            if state == "missing":
                break
            if now_rows != rows:
                rows, progressed = now_rows, True
                break
        if state == "missing":
            break
        if not progressed:
            return False, "the input box did not clear (Ctrl+U, End and Delete changed nothing)"
    if state == "missing":
        return False, "the input box disappeared while clearing it"
    return True, ""
