"""What the page's terminal may be sent of another machine's terminal bytes (fartty.py). That machine is trusted less
than this one, so its bytes are read here, whatever the frames they came in, and what is drawn is written anew: text,
the cursor, colors and styles, and the modes a tmux client needs. A clipboard write (OSC 52) passes only just after
the user copied something, and a link (OSC 8) only to http or https. Titles, window sizes, questions to the terminal,
DCS, APC, PM, images and anything not named here are dropped. Pure: no I/O."""

from __future__ import annotations

import base64
import codecs
import re
import time
import unicodedata

from . import termkeys as TK

COPY_S = 5.0            # how long after a copy gesture one clipboard write passes
CLIP_MAX = 100_000      # bytes of it
CSI_MAX = 64
NUMBER_MAX = 9999       # a count past this only stalls the page
REPEAT_MAX = TK.COLS[1]                     # one "repeat the last character": a line
REPEATS_MAX = TK.COLS[1] * TK.ROWS[1]       # all of them in one frame: a screen
MODES = frozenset("1 5 6 7 12 25 47 1000 1002 1003 1004 1006 1047 1048 1049 2004 2026".split())
_OSC_MAX = CLIP_MAX * 4 // 3 + 64
_PLAIN = re.compile(r"[^\x00-\x1f\x7f-\x9f]+")
_C0 = "\a\b\t\n\v\f\r\x0e\x0f"
_CSI = re.compile(r"([?<=>]?)([0-9;:]*)([ -/]*)")
_LINK = re.compile(r"https?://[\x21-\x7e]{1,2000}")
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}|rgb:[0-9A-Fa-f]{1,4}/[0-9A-Fa-f]{1,4}/[0-9A-Fa-f]{1,4}|[A-Za-z]{1,24}")


def _sequence(body: str, final: str) -> str:
    """A CSI sequence written anew, or "" for one the page is not to get."""
    m = _CSI.fullmatch(body)
    if not m:
        return ""
    private, params, between = m.groups()
    params = re.sub(r"[0-9]+", lambda n: str(min(int(n[0][:6]), NUMBER_MAX)), params)
    if private == "?" and not between and final in "hl":
        kept = [p for p in params.split(";") if p in MODES]
        return f"\x1b[?{';'.join(kept)}{final}" if kept else ""
    if private:
        return ""
    if between:
        cursor = between == " " and final == "q" and re.fullmatch(r"[0-6]?", params)
        soft_reset = between == "!" and final == "p" and not params
        return f"\x1b[{params}{between}{final}" if cursor or soft_reset else ""
    if final == "m":
        return f"\x1b[{params}m"
    if ":" in params:
        return ""
    if final in "ABCDEFGHIJKLMPSXZ@`adefgr" or (final == "T" and ";" not in params) or (
            final in "hl" and params == "4") or (final in "su" and not params):
        return f"\x1b[{params}{final}"
    return ""       # window operations (t), reports (n, c) and the rest


class Screen:
    """One terminal's bytes, read with what was left unfinished by the frame before."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.copy_until = clock, 0.0
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.state, self.held, self.long = "ground", [], False
        self.repeats = REPEATS_MAX

    def copy_asked(self) -> None:
        self.copy_until = self.clock() + COPY_S

    def feed(self, data: bytes) -> bytes:
        text, out, i = self.decoder.decode(data), [], 0
        self.repeats = REPEATS_MAX
        while i < len(text):
            if self.state == "ground" and (m := _PLAIN.match(text, i)):
                out.append(m[0])
                i = m.end()
                continue
            out.append(self._take(text[i]))
            i += 1
        return "".join(out).encode()

    def _to(self, state: str) -> str:
        self.state, self.held, self.long = state, [], False
        return ""

    def _take(self, c: str) -> str:
        state = self.state
        if c in "\x18\x1a" and state != "ground":
            return self._to("ground")
        if state == "osc_end":
            if c == "\\":
                done = self._command()
                self._to("ground")
                return done
            self._to("esc")
            return self._take(c)
        if state == "string_end":
            if c != "\x1b":
                self.state = "ground" if c == "\\" else "string"
            return ""
        if c == "\x1b":
            if state == "osc":
                self.state = "osc_end"
                return ""
            if state == "string":
                self.state = "string_end"
                return ""
            return self._to("esc")
        if state == "ground":
            return c if c in _C0 else ""        # printable runs never come here
        if state == "esc":
            return self._escape(c)
        if state in ("charset", "skip"):
            keep = state == "charset" and c in "B0"
            done = f"\x1b{self.held[0]}{c}" if keep else ""
            self._to("ground")
            return done
        if state == "csi":
            if " " <= c <= "?":
                self.long = self.long or len(self.held) >= CSI_MAX
                if not self.long:
                    self.held.append(c)
                return ""
            if "@" <= c <= "~":
                body = "".join(self.held)
                done = "" if self.long else self._repeat(body) if c == "b" else _sequence(body, c)
                self._to("ground")
                return done
            return "" if c < " " else self._to("ground")
        if state == "osc":
            if c == "\a":
                done = self._command()
                self._to("ground")
                return done
            if c >= " ":
                self.long = self.long or len(self.held) >= _OSC_MAX
                if not self.long:
                    self.held.append(c)
        return ""       # inside DCS, APC, PM or SOS

    def _repeat(self, count: str) -> str:
        """CSI b, the one short sequence that makes the page draw any number of characters."""
        if not re.fullmatch(r"[0-9]*", count):
            return ""
        n = min(int(count[:6] or 1) or 1, REPEAT_MAX, self.repeats)
        self.repeats -= n
        return f"\x1b[{n}b" if n else ""

    def _escape(self, c: str) -> str:
        if c in "[]":
            return self._to("csi" if c == "[" else "osc")
        if c in "P_^X":
            return self._to("string")
        if c in "()":
            self._to("charset")
            self.held = [c]
            return ""
        if " " <= c <= "/":
            return self._to("skip")
        self._to("ground")
        return f"\x1b{c}" if c in "78=>MDE" else ""

    def _command(self) -> str:
        if self.long:
            return ""
        code, _, rest = "".join(self.held).partition(";")
        if code == "52":
            return self._clipboard(rest)
        if code == "8":
            _params, found, address = rest.partition(";")
            return f"\x1b]8;;{address if found and _LINK.fullmatch(address) else ''}\x1b\\"
        if code == "12" and _COLOR.fullmatch(rest):      # the cursor's color
            return f"\x1b]12;{rest}\a"
        return "\x1b]112\a" if code == "112" else ""

    def _clipboard(self, rest: str) -> str:
        where, found, coded = rest.partition(";")
        if self.clock() > self.copy_until or not found or not re.fullmatch(r"[cpqs0-7]{0,8}", where):
            return ""
        try:
            raw = base64.b64decode(coded, validate=True)
        except ValueError:
            return ""
        if not raw or len(raw) > CLIP_MAX:
            return ""
        text = "".join(c for c in raw.decode("utf-8", "replace") if c in "\n\t" or unicodedata.category(c) != "Cc")
        if not text:
            return ""
        self.copy_until = 0.0       # one write for one gesture
        return f"\x1b]52;c;{base64.b64encode(text.encode()).decode()}\a"


DOUBLE_S = 0.5
COPYING_S = 60.0       # how long copy mode, opened by the user, is taken to be open with no key of it pressed
_COPIES = (b"\r", b"y", b"\x1bw", b"\x17")


class Gestures:
    """Whether the user's input holds a copy: a drag or a double click of the left button, or a copy key after they
    opened copy mode with the tmux prefix and then "[". Judged from what the user sends, never from what the other
    machine says. So the wheel opens nothing: the pane's program may take it, and then no copy mode opened."""

    def __init__(self, prefix: bytes | None, clock=time.monotonic):
        self.prefix, self.clock = prefix, clock
        self.press, self.pressed_at, self.pressed, self.dragged = (0, 0), float("-inf"), False, False
        self.copying, self.last = float("-inf"), b""

    def saw(self, data: bytes) -> bool:
        found = False
        for token in TK.tokens(data):
            if isinstance(token, TK.Mouse):
                found = self._mouse(token) or found
            elif isinstance(token, TK.Key):
                found = self._key(token) or found
            else:
                self.copying, self.last = float("-inf"), b""
        return found

    def _mouse(self, mouse: TK.Mouse) -> bool:
        button, now = mouse.button & ~(4 | 8 | 16), self.clock()
        if button == 64 and now <= self.copying:      # scrolling in a copy mode already open keeps it
            self.copying = now + COPYING_S
        elif button == 0 and mouse.down:
            double = (mouse.x, mouse.y) == self.press and now - self.pressed_at <= DOUBLE_S
            self.press, self.pressed_at, self.pressed, self.dragged = (mouse.x, mouse.y), now, True, double
        elif button == 32 and self.pressed:
            self.dragged = self.dragged or (mouse.x, mouse.y) != self.press
        elif not mouse.down and self.pressed:
            self.pressed = False
            return self.dragged
        return False

    def _key(self, key: TK.Key) -> bool:
        last, self.last = self.last, key.raw
        if key.raw == b"[" and last == self.prefix:
            self.copying = self.clock() + COPYING_S
            return False
        if self.clock() > self.copying:
            return False
        if key.raw in _COPIES:
            self.copying = float("-inf")
            return True
        command = TK.COPY.get(key.name or key.raw)
        self.copying = float("-inf") if command in (None, "cancel") else self.clock() + COPYING_S
        return False
