#!/usr/bin/env python3
"""The way into sala-web that needs no board server: a one-time link issued in a shell on this machine (web/readme/218-the-emergency-link.md).

`sala sign-in-link` (lib/sign-in-link.sh runs this file) prints a link. Opening it signs that one browser in as the owner for SESSION_S. The link works once,
for LINK_S; a new one replaces the one before, and at most ISSUE_MAX are issued in ISSUE_WINDOW_S. No request over the network issues one: the web app only
redeems (routes_emergency.py).

Kept in ${XDG_STATE_HOME:-~/.local/state}/salamander/web-signin-link/ (folder 0700, files 0600): state.json holds the SHA-256 of the live link's code and of
the live session's cookie, their ends and the times of the last issues, never a code or a cookie; events.log holds one line per issue, use and refusal. A state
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
LOG_MAX = 256 * 1024
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")          # secrets.token_urlsafe(32)
URL_RE = re.compile(r"https?://[^\s/?#]+(?:/[^\s?#]*)?")
STATE = "state.json"
EVENTS = "events.log"


class TooMany(Exception):
    """The issue limit is reached."""


def store_dir() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    return (Path(v) if v and os.path.isabs(v) else Path.home() / ".local" / "state") / "salamander" / "web-signin-link"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()


def cookie_value(header: str | None) -> str:
    for piece in (header or "").split(";"):
        name, eq, value = piece.strip().partition("=")
        if eq and name == COOKIE:
            return value
    return ""


class Store:
    """The files. `directory` and `clock` (epoch seconds) are what a test hands in."""

    def __init__(self, directory: Path | None = None, clock=time.time):
        self.directory = Path(directory) if directory else store_dir()
        self.clock = clock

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

    def _write(self, doc: dict) -> None:
        tmp = self.directory / f".{STATE}.{os.getpid()}.{secrets.token_hex(4)}"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(doc, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.directory / STATE)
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
                self._event("use refused: no such live link")
                return None
            session = secrets.token_urlsafe(32)
            del doc["link"]
            doc["session"] = {"hash": _hash(session), "expires": self.clock() + SESSION_S}
            # before the cookie leaves: a link that cannot be marked used signs nobody in
            self._save(doc, f"used: one browser signed in, {SESSION_S} s", "use failed: the state could not be saved")
        return session

    def signed_in(self, cookie_header: str | None) -> bool:
        value = cookie_value(cookie_header)
        return bool(value) and bool(TOKEN_RE.fullmatch(value)) and self._live(self._read().get("session"), value)

    def sign_out(self, cookie_header: str | None) -> None:
        """End the session this request holds. Never raises."""
        if not self.signed_in(cookie_header):
            return
        with contextlib.suppress(OSError), self._locked():
            doc = self._read()
            if self._live(doc.get("session"), cookie_value(cookie_header)):
                del doc["session"]
                self._save(doc, "signed out", "sign-out failed: the state could not be saved")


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
