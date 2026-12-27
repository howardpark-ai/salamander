#!/usr/bin/env python3
"""The way into sala-web that needs no board server: a one-time link issued in a shell on this machine (web/docs/spec/emergency-link.md).

`sala sign-in-link` (lib/sign-in-link.sh runs this file) prints a link. Opening it signs that one browser in as the owner for SESSION_S. The link works once,
for LINK_S; a new one replaces the one before, and at most ISSUE_MAX are issued in ISSUE_WINDOW_S. No request over the network issues one: the web app only
redeems (routes_emergency.py).

The page also has a button that needs no link (emergency_button.py decides when it works). What it counts and issues is kept here too: the hashes of a page's
single-use ticket and of the button's one session, the times of the last tries, and in refused.json the hashes of addresses the board server last said no to.

Kept in ${XDG_STATE_HOME:-~/.local/state}/salamander/web-signin-link/ (folder 0700, files 0600): state.json holds the SHA-256 of the live link's code and of
the live session's cookie, their ends and the times of the last issues, never a code or a cookie; events.log
holds one line per issue, use and refusal, except that of the refusals a caller who is not the owner can cause only
the first NOTE_MAX of a kind in NOTE_WINDOW_S get a line. A state
file that others can read, or that is not ours, signs nobody in.

Standard library only and no import of this package: the command line runs the file by its path.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import sys
import time
from pathlib import Path

COOKIE = "__Host-sala_emergency"
ROUTE = "/app-signin/link"
LINK_S = 600
SESSION_S = 3600
ISSUE_MAX = 5
ISSUE_WINDOW_S = 600
TRY_MAX = 5                  # presses of the button in TRY_WINDOW_S
TRY_WINDOW_S = 600
PRESS_S = 300                # a page's ticket is good this long, once
PRESS_KEEP = 8
SKEW_S = 5                   # a wall clock set back by no more than this is still the same time
LOG_MAX = 256 * 1024
NOTE_MAX = 5                 # lines in NOTE_WINDOW_S of one kind of refusal anyone can cause: the rest stay in the log
NOTE_WINDOW_S = 86400
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")          # secrets.token_urlsafe(32)
URL_RE = re.compile(r"https?://[^\s/?#]+(?:/[^\s?#]*)?")
STATE = "state.json"
EVENTS = "events.log"
REFUSED = "refused.json"


class TooMany(Exception):
    """The issue limit is reached."""


def store_dir() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    return (Path(v) if v and os.path.isabs(v) else Path.home() / ".local" / "state") / "salamander" / "web-signin-link"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()


def who_hash(address: str) -> str:
    """How an address is kept: never itself."""
    return _hash(address.strip().lower())


def _mono() -> float:
    """Seconds since this machine started, counting sleep where the system has that clock. Unlike the wall clock, nobody sets it."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


def _boot() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def cookie_value(header: str | None) -> str:
    for piece in (header or "").split(";"):
        name, eq, value = piece.strip().partition("=")
        if eq and name == COOKIE:
            return value
    return ""


def named(headers: list[str]) -> bool:
    """Whether any of these Cookie headers names the emergency cookie, whatever its value: what stands the sign-in guard where no sign-in is
    asked (signin_guard.py)."""
    return any(eq and name == COOKIE for header in headers for name, eq, _ in (piece.strip().partition("=") for piece in header.split(";")))


class Store:
    """The files. `directory`, `clock` (epoch seconds) and `mono` (seconds since start) are what a test hands in."""

    def __init__(self, directory: Path | None = None, clock=time.time, mono=_mono):
        self.directory = Path(directory) if directory else store_dir()
        self.clock = clock
        self.mono = mono
        self._no: set[str] = set()          # refused.json as far as this process heard it, should the file not be written

    # ── the files ─────────────────────────────────────────────────────────────
    @contextlib.contextmanager
    def _locked(self):
        """The folder (made private) held by one writer at a time, the command line and the web app alike. OSError when it cannot be made ours."""
        d = self.directory
        d.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(FileExistsError):
            d.mkdir(mode=0o700)
        st = os.lstat(d)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
            raise OSError("the sign-in link folder is not a folder of this user")
        if st.st_mode & 0o077:
            os.chmod(d, 0o700)
        fd = os.open(d / "lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _read(self) -> dict:
        """The state, or {} when there is none, it cannot be read, or it is not ours alone."""
        try:
            fd = os.open(self.directory / STATE, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                st = os.fstat(f.fileno())
                if st.st_uid != os.getuid() or st.st_mode & 0o077:
                    return {}
                doc = json.loads(f.read(8192).decode("utf-8"))
        except (OSError, ValueError):
            return {}
        return doc if isinstance(doc, dict) else {}

    def _write(self, doc: object, name: str = STATE) -> None:
        tmp = self.directory / f".{name}.{os.getpid()}.{secrets.token_hex(4)}"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(doc, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.directory / name)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(tmp)

    def _event(self, what: str) -> None:
        """One line of events.log (called with the lock held). `what` never holds a code or a cookie."""
        path = self.directory / EVENTS
        with contextlib.suppress(OSError):
            if path.stat().st_size > LOG_MAX:
                os.replace(path, f"{path}.1")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, f"{time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(self.clock()))} {what}\n".encode("utf-8"))
        finally:
            os.close(fd)

    def _save(self, doc: dict, done: str, failed: str) -> None:
        """Write the state, then log what that made true (called with the lock held): events.log never says `done` for a write that failed. A failed
        write is logged as `failed` and raised; so is a line that cannot be written, and then the caller hands out nothing."""
        try:
            self._write(doc)
        except OSError:
            with contextlib.suppress(OSError):
                self._event(failed)
            raise
        self._event(done)

    def _live(self, row: object, value: str) -> bool:
        """Whether `value` is the one a row holds the hash of, and the row has not ended."""
        if not isinstance(row, dict) or not isinstance(row.get("hash"), str) or not isinstance(row.get("expires"), (int, float)):
            return False
        return hmac.compare_digest(row["hash"].encode("utf-8"), _hash(value).encode("ascii")) and row["expires"] > self.clock()

    # ── what is done with them ────────────────────────────────────────────────
    def issue(self) -> str:
        """A new code, replacing the one before. TooMany past the limit; OSError when nothing can be kept (then there is no code)."""
        with self._locked():
            doc = self._read()
            now = self.clock()
            issued = [t for t in doc.get("issued", []) if isinstance(t, (int, float)) and now - ISSUE_WINDOW_S < t <= now]
            if len(issued) >= ISSUE_MAX:
                self._event("issue refused: too many")
                raise TooMany
            code = secrets.token_urlsafe(32)
            doc["issued"] = [*issued, now]
            doc["link"] = {"hash": _hash(code), "expires": now + LINK_S}
            self._save(doc, f"issued: one link, {LINK_S} s", "issue failed: the state could not be saved")
        return code

    def redeem(self, code: str) -> str | None:
        """The session cookie's value for a good code, which is used up by this; None otherwise. The one session before it ends."""
        if not TOKEN_RE.fullmatch(code):
            return None
        with self._locked():
            doc = self._read()
            if not self._live(doc.get("link"), code):
                self._note_refusal(doc, "use refused: no such live link")
                return None
            session = secrets.token_urlsafe(32)
            del doc["link"]
            doc.pop("button", None)          # one browser at a time: the link's replaces the button's
            doc["session"] = {"hash": _hash(session), "expires": self.clock() + SESSION_S}
            # before the cookie leaves: a link that cannot be marked used signs nobody in
            self._save(doc, f"used: one browser signed in, {SESSION_S} s", "use failed: the state could not be saved")
        return session

    def signed_in(self, cookie_header: str | None) -> bool:
        value = cookie_value(cookie_header)
        return bool(value) and bool(TOKEN_RE.fullmatch(value)) and self._live(self._read().get("session"), value)

    def link_row(self) -> dict | None:
        """The link's live session, whoever's browser holds it."""
        row = self._read().get("session")
        if not isinstance(row, dict) or not isinstance(row.get("hash"), str) or not isinstance(row.get("expires"), (int, float)):
            return None
        return row if row["expires"] > self.clock() else None

    def sign_out(self, cookie_header: str | None) -> None:
        """End the session this request holds. Never raises."""
        if not (self.signed_in(cookie_header) or self.button_who(cookie_header)):
            return
        with contextlib.suppress(OSError), self._locked():
            doc = self._read()
            value = cookie_value(cookie_header)
            ended = False
            if self._live(doc.get("session"), value):
                del doc["session"]
                ended = True
            row = doc.get("button")
            if self._fresh(row, SESSION_S) and self._is(row, value):
                del doc["button"]
                ended = True
            if ended:
                self._save(doc, "signed out", "sign-out failed: the state could not be saved")

    # ── the button (emergency_button.py) ──────────────────────────────────────
    def _stamp(self) -> dict:
        return {"at": self.clock(), "mono": self.mono(), "boot": _boot()}

    def _ages(self, row: object) -> tuple[float, float | None] | None:
        """(wall age, age since start) of a stamped row; the second is None across a restart of the machine."""
        if not isinstance(row, dict) or not isinstance(row.get("at"), (int, float)) or not isinstance(row.get("mono"), (int, float)):
            return None
        return self.clock() - row["at"], self.mono() - row["mono"] if row.get("boot") == _boot() else None

    def _fresh(self, row: object, span: int) -> bool:
        """Something issued is still good: by both clocks, so setting one back gives no more time, and not across a restart."""
        ages = self._ages(row)
        return ages is not None and ages[1] is not None and -SKEW_S <= ages[0] < span and 0 <= ages[1] < span

    def _recent(self, row: object, span: int) -> bool:
        """A try still counts: by either clock, so setting one forward forgets none."""
        ages = self._ages(row)
        return ages is not None and (-span < ages[0] < span or (ages[1] is not None and 0 <= ages[1] < span))

    def _is(self, row: dict, value: str) -> bool:
        return isinstance(row.get("hash"), str) and hmac.compare_digest(row["hash"].encode("utf-8"), _hash(value).encode("ascii"))

    def mint_press(self, who: str) -> str:
        """A page's ticket for `who`: good once, for PRESS_S."""
        with self._locked():
            doc = self._read()
            rows = [r for r in doc.get("press", []) if self._fresh(r, PRESS_S)][-(PRESS_KEEP - 1):]
            ticket = secrets.token_urlsafe(32)
            doc["press"] = [*rows, {**self._stamp(), "hash": _hash(ticket), "who": who}]
            self._write(doc)
        return ticket

    def try_button(self, bucket: str, who: str, ticket: str) -> str:
        """Count one press in `bucket` and use its ticket up: "limit" past TRY_MAX (not counted), "ticket" for no good ticket of `who`, else "ok"."""
        with self._locked():
            doc = self._read()
            tries = doc.get("tries") if isinstance(doc.get("tries"), dict) else {}
            rows = [r for r in tries.get(bucket, []) if self._recent(r, TRY_WINDOW_S)]
            if len(rows) >= TRY_MAX:
                return "limit"
            doc["tries"] = {**tries, bucket: [*rows, self._stamp()]}
            got = "ticket"
            kept = []
            for row in doc.get("press", []):
                if ticket and isinstance(row, dict) and self._is(row, ticket):
                    if self._fresh(row, PRESS_S) and row.get("who") == who:
                        got = "ok"
                else:
                    kept.append(row)
            doc["press"] = kept
            self._write(doc)          # before anything is done with the press: a try that cannot be counted is no try
        return got

    def open_button(self, who: str) -> str | None:
        """The session cookie's value; None while any emergency session is live (one browser at a time)."""
        with self._locked():
            doc = self._read()
            link = doc.get("session")
            if self._fresh(doc.get("button"), SESSION_S) or (isinstance(link, dict) and isinstance(link.get("expires"), (int, float))
                                                            and link["expires"] > self.clock()):
                return None
            session = secrets.token_urlsafe(32)
            doc["button"] = {**self._stamp(), "hash": _hash(session), "who": who}
            self._save(doc, f"button: opened: one browser signed in, {SESSION_S} s", "button: open failed: the state could not be saved")
        return session

    def button_row(self) -> dict | None:
        """The button's live session, whoever's browser holds it."""
        row = self._read().get("button")
        return row if self._fresh(row, SESSION_S) and isinstance(row.get("who"), str) and isinstance(row.get("hash"), str) else None

    def button_who(self, cookie_header: str | None) -> str | None:
        """Whose the button's session is, when this request's cookie holds it."""
        value = cookie_value(cookie_header)
        row = self.button_row() if TOKEN_RE.fullmatch(value) else None
        return row["who"] if row and self._is(row, value) else None

    def seconds_left(self, row: dict) -> float:
        ages = self._ages(row)
        return 0.0 if ages is None or ages[1] is None else max(0.0, SESSION_S - max(ages))

    def end_button(self, what: str) -> None:
        """End the button's session. Never raises."""
        with contextlib.suppress(OSError), self._locked():
            doc = self._read()
            if doc.pop("button", None) is not None:
                self._save(doc, what, "button: ending failed: the state could not be saved")

    def note(self, what: str) -> None:
        """One line of events.log. Never raises."""
        with contextlib.suppress(OSError), self._locked():
            self._event(what)

    def note_refusal(self, what: str) -> None:
        """`note` for a refusal a non-owner can cause: only the first NOTE_MAX of a kind in NOTE_WINDOW_S.
        Never raises."""
        with contextlib.suppress(OSError), self._locked():
            self._note_refusal(self._read(), what)

    def _note_refusal(self, doc: dict, what: str) -> None:
        """note_refusal with the lock held and the state read."""
        noted = doc.get("noted")
        if not isinstance(noted, dict):
            noted = {}
        row = noted.get(what)
        if not (isinstance(row, dict) and self._recent(row, NOTE_WINDOW_S) and isinstance(row.get("n"), int)):
            row = {**self._stamp(), "n": 0}
        if row["n"] >= NOTE_MAX:
            return
        doc["noted"] = {**noted, what: {**row, "n": row["n"] + 1}}
        self._write(doc)
        self._event(what)

    def _refused_file(self) -> set[str] | None:
        """refused.json: empty when there is none, None when there is one that cannot be read as ours."""
        try:
            fd = os.open(self.directory / REFUSED, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                st = os.fstat(f.fileno())
                if st.st_uid != os.getuid() or st.st_mode & 0o077:
                    return None
                doc = json.loads(f.read(8192).decode("utf-8"))
        except FileNotFoundError:
            return set()
        except (OSError, ValueError):
            return None
        return {x for x in doc if isinstance(x, str)} if isinstance(doc, list) else None

    def answered(self, who: str, allowed: bool) -> None:
        """Keep the board server's latest yes or no for an address, across restarts. OSError when it cannot be written (this process still holds it)."""
        (self._no.discard if allowed else self._no.add)(who)
        with self._locked():
            known = self._refused_file()
            now = (known or set()) - {who} if allowed else (known or set()) | {who}
            if now != known:
                self._write(sorted(now), REFUSED)
                self._event("button: the board server said " + ("yes: open again for that address" if allowed else "no: shut for that address"))

    def refused(self, who: str) -> bool:
        """Whether the board server's last answer for this address was no. A file that cannot be read says yes: shut."""
        known = self._refused_file()
        return who in self._no or known is None or who in known


# ── the command line ──────────────────────────────────────────────────────────
def link_base(url: str, session_url: str) -> str | None:
    """The address the web server is opened at: `url` (--url, else SALA_SIGNIN_LINK_URL), else SALA_SESSION_URL's when that is a sala-web session link
    (.../s/{id}); "" when neither says,
    None for a `url` that is not an address."""
    if url:
        url = url.rstrip("/")
        return url if URL_RE.fullmatch(url) else None
    for end in ("/s/{id}", "/s/{name}"):
        base = session_url[: -len(end)]
        if session_url.endswith(end) and URL_RE.fullmatch(base):
            return base
    return ""


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args and (len(args) != 2 or args[0] != "--url"):
        print("usage: sala sign-in-link [--url ADDRESS]", file=sys.stderr)
        return 2
    named = args[1] if args else os.environ.get("SALA_SIGNIN_LINK_URL", "")
    base = link_base(named, os.environ.get("SALA_SESSION_URL", ""))
    if base is None:
        print("sign-in-link: --url and SALA_SIGNIN_LINK_URL take http(s)://host or http(s)://host/prefix", file=sys.stderr)
        return 2
    try:
        code = Store().issue()
    except TooMany:
        print(f"sign-in-link: {ISSUE_MAX} links were issued in the last {ISSUE_WINDOW_S // 60} minutes; wait and run it again", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"sign-in-link: the link cannot be kept, so none was made ({type(e).__name__})", file=sys.stderr)
        return 1
    print(f"{base}{ROUTE}#{code}")
    print(f"Open it once, within {LINK_S // 60} minutes: that browser is signed in as the owner for {SESSION_S // 60} minutes." +
          ("" if base else " Put the web server's address (https://...) in front of it."), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
