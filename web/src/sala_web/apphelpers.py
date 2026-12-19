"""Pure helpers of sala-web's app.py: the upload names, the prefs, the socket-activation fd, the refusal log and the cross-origin check."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import socket
import stat
import sys
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response

from .appconst import (NAME_MAX, PREFS_AGENT_GROUPS, PREFS_BOOLS, PREFS_DEFAULTS, PREFS_LANGS, PREFS_LISTS, PREFS_MAX_GROUPS, SD_LISTEN_FDS_START, SHELL_HEIGHT_RANGE, UPLOAD_DIR_RE, UPLOAD_NAME_MAX_BYTES, UPLOAD_NAME_MAX_CHARS)
from .config import Settings, app_origins


def _systemd_listen_fd() -> int | None:
    """fd 3 when systemd passed exactly one listening socket to this process (socket activation), else None."""
    pid, fds = os.environ.get("LISTEN_PID"), os.environ.get("LISTEN_FDS", "0")
    for k in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"):  # not for the children (tmux, the roles command)
        os.environ.pop(k, None)
    if pid != str(os.getpid()):
        return None
    try:
        n = int(fds)
    except ValueError:
        return None
    if n != 1:
        if n > 1:
            print(f"sala-web: systemd passed {n} sockets; expected 1", file=sys.stderr)
        return None
    return SD_LISTEN_FDS_START


def _bound_path(fd: int) -> Path | None:
    """The unix path the listening socket on `fd` is bound to (socket activation), or None."""
    try:
        s = socket.socket(fileno=os.dup(fd))
    except OSError:
        return None
    try:
        name = s.getsockname()
    except OSError:
        return None
    finally:
        s.close()
    return Path(name) if isinstance(name, str) and name.startswith("/") else None


def link_compat_sockets(settings: Settings, own: Path) -> list[tuple[Path, Path]]:
    """Keep the old socket paths working (Settings.compat_socket, compat_ttyd_socket): each old path whose parent
    directory exists becomes a symlink to the socket it stands for (this app's own, `own`; ttyd's), so a proxy that
    still points at the old path reaches the new one. A stale socket or an older link at the old path is replaced;
    anything else there (a file, a directory) is left alone and reported. Returns the links made."""
    made = []
    for old, target in ((settings.compat_socket, own), (settings.compat_ttyd_socket, settings.ttyd_socket)):
        if old is None or old == target:
            continue
        if not old.parent.is_dir():
            print(f"sala-web: {old.parent} does not exist; the old socket path {old} is not linked", file=sys.stderr)
            continue
        try:
            st = old.lstat()
        except FileNotFoundError:
            st = None
        except OSError as e:
            print(f"sala-web: cannot look at {old}: {e}", file=sys.stderr)
            continue
        if st is not None:
            if not (stat.S_ISLNK(st.st_mode) or stat.S_ISSOCK(st.st_mode)):
                print(f"sala-web: {old} is neither a socket nor a link; left alone", file=sys.stderr)
                continue
            if stat.S_ISLNK(st.st_mode) and os.readlink(old) == str(target):
                made.append((old, target))
                continue
        try:
            tmp = old.with_name(f".{old.name}.{os.getpid()}")
            with contextlib.suppress(FileNotFoundError):
                tmp.unlink()
            os.symlink(target, tmp)
            os.replace(tmp, old)   # atomic: a proxy connecting meanwhile finds either the old socket or the link
        except OSError as e:
            print(f"sala-web: cannot link {old} to {target}: {e}", file=sys.stderr)
            continue
        print(f"sala-web: the old socket path {old} now points at {target}", file=sys.stderr)
        made.append((old, target))
    return made


def _safe_char(ch: str) -> bool:
    return ch in "._-" or (ch.isascii() and ch.isalnum()) or (not ch.isascii() and (ch.isalpha() or ch.isdecimal()))


def safe_upload_name(raw: str) -> str:
    """A file name made safe to store and to paste into a pane unquoted: no path part, no control character, only
    letters (non-ASCII ones too), digits, dot, dash and underscore; whitespace and every other character become an
    underscore (runs of them one), runs of dots one dot, no leading dot, 120 characters and 240 bytes at most with the
    extension kept, never empty ("file")."""
    name = unicodedata.normalize("NFC", raw or "")
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = "".join(ch if _safe_char(ch) else "_" for ch in name)
    name = re.sub(r"_{2,}", "_", re.sub(r"\.{2,}", ".", name)).lstrip(".")
    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) > 20:  # no extension, or a tail too long to be one: cut the whole name
        stem, ext = name, ""
    else:
        ext = "." + ext
    while stem and (len(stem) + len(ext) > UPLOAD_NAME_MAX_CHARS or len((stem + ext).encode()) > UPLOAD_NAME_MAX_BYTES):
        stem = stem[:-1]
    return (stem + ext).lstrip(".") or "file"


def valid_file_ref(ref: str) -> bool:
    """"<32 hex>/<name>" with a name that safe_upload_name() could have made: nothing else is a stored file."""
    folder, sep, name = ref.partition("/")
    return bool(sep and UPLOAD_DIR_RE.match(folder) and name and safe_upload_name(name) == name
                and ".." not in name and "/" not in name)


def _err(status: int, msg: str, **more: object) -> JSONResponse:
    return JSONResponse({"ok": False, "error": msg, **more}, status_code=status)


DISCARD_MAX = 1 << 20    # a refused request's body is read and dropped up to this many bytes, and for this many seconds: past either the connection is closed as it was
DISCARD_SECONDS = 5.0


async def discard_body(chunks) -> None:
    """Read and drop what is left of a request body (`chunks`: request.stream(), or the generator a handler was already reading) before the handler refuses.
    A server that answers and closes with the body still on its way gets the body back as a TCP reset, and the client, a browser too, can lose the status it was
    sent. A body that is already in, one that is too big or one that stalls ends the wait."""
    async def read() -> None:
        seen = 0
        async for chunk in chunks:
            seen += len(chunk)
            if seen > DISCARD_MAX:
                return
    try:
        await asyncio.wait_for(read(), DISCARD_SECONDS)
    except (asyncio.TimeoutError, ClientDisconnect):
        pass


log = logging.getLogger("sala_web")


def refusal_reason(resp: Response) -> str:
    """The reason a refused response gives, for the log: its JSON `error` on one line, cut at 300 characters. Only that field:
    the rest of a body (the text a pane's input box held, which is what the owner typed) never reaches the log."""
    try:
        err = json.loads(bytes(resp.body)).get("error")
    except (ValueError, AttributeError, TypeError):
        err = None
    return " ".join(str(err).split())[:300] if err else "no reason in the response"


def logged(what: str, handler):
    """Wraps an endpoint so that every refusal (status 400 and up) and every unhandled error is logged with the request path,
    the status and the reason, and never the request body (the typed text, the file's bytes): uvicorn's access line says
    "409 Conflict" and nothing more, which left a refused send without a reason anywhere but the page that showed it.
    A client that drops the connection while sending is no error of the server's: one line, no traceback."""
    async def run(request: Request) -> Response:
        try:
            resp = await handler(request)
        except ClientDisconnect:
            log.warning("%s: %s the client went away before the request was complete", what, request.url.path)
            return Response(status_code=400)   # nobody is left to read it
        except Exception as e:
            log.warning("%s refused: %s 500 %s: %s", what, request.url.path, type(e).__name__, " ".join(str(e).split())[:300])
            raise
        if resp.status_code >= 400:
            log.warning("%s refused: %s %d %s", what, request.url.path, resp.status_code, refusal_reason(resp))
        return resp
    return run


def _cross_origin(request: Request) -> bool:
    """A POST from another site. With the JSON / image content types required below, a browser must preflight a
    cross-site request (which fails: no CORS headers), and a request that carries an Origin must match the Host.
    The Host it came in on, not a fixed hostname: whatever host the page was served from posts to its own.
    An Origin that exactly equals (lowercased) one entry of SALA_APP_ORIGINS is also accepted: an address whose proxy rewrites the Host."""
    origin = request.headers.get("origin")
    if not origin or origin == "null":
        return origin == "null"
    if origin.lower() in app_origins():
        return False
    return urlsplit(origin).netloc.lower() != (request.headers.get("host") or "").lower()


def _validate_prefs(body: object) -> dict | str:
    """The known keys of a prefs object, checked; an error message for anything else (unknown keys included)."""
    if not isinstance(body, dict):
        return "prefs must be a JSON object"
    if "displayNames" in body:
        return "displayNames is set with PUT /api/account/name"
    unknown = sorted(set(body) - set(PREFS_DEFAULTS))
    if unknown:
        return f"unknown prefs keys: {', '.join(unknown)}"
    out: dict = {}
    for name in PREFS_LISTS:
        if name not in body:
            continue
        keys = body[name]
        if not isinstance(keys, list) or not all(isinstance(k, str) and 0 < len(k) <= 512 for k in keys):
            return f"{name} must be a list of non-empty strings"
        if len(keys) > PREFS_MAX_GROUPS:
            return f"{name} has more than {PREFS_MAX_GROUPS} entries"
        out[name] = list(dict.fromkeys(keys))  # drop repeats, keep the first place
    for name in PREFS_BOOLS:
        if name not in body:
            continue
        if not isinstance(body[name], bool):
            return f"{name} must be true or false"
        out[name] = body[name]
    if "shellHeight" in body:
        h = body["shellHeight"]
        if isinstance(h, bool) or not isinstance(h, int) or not SHELL_HEIGHT_RANGE[0] <= h <= SHELL_HEIGHT_RANGE[1]:
            return f"shellHeight must be a whole number from {SHELL_HEIGHT_RANGE[0]} to {SHELL_HEIGHT_RANGE[1]}"
        out["shellHeight"] = h
    if "agentsGroup" in body:
        g = body["agentsGroup"]
        if not isinstance(g, str) or g not in PREFS_AGENT_GROUPS:
            return "agentsGroup must be one of: " + ", ".join(repr(x) for x in PREFS_AGENT_GROUPS)
        out["agentsGroup"] = g
    if "lang" in body:
        if body["lang"] not in PREFS_LANGS:
            return f"lang must be one of {', '.join(PREFS_LANGS)}"
        out["lang"] = body["lang"]
    return out


def clean_name(value: object) -> str | None:
    """A display name as saved: one line, trimmed, at most NAME_MAX characters, no control character; "" (no name, the default shows) is allowed.
    None for anything else."""
    if not isinstance(value, str):
        return None
    name = value.strip()
    if len(name) > NAME_MAX or not name.isprintable():
        return None
    return name


def display_name(prefs: dict, email: str) -> str:
    """The name the header shows for a signed-in address: the one saved for it, else the part of the address before the @."""
    saved = (prefs.get("displayNames") or {}).get(email.lower())
    return saved if isinstance(saved, str) and saved else email.split("@", 1)[0]


def _read_prefs(path: Path) -> dict:
    """Saved prefs over the defaults; a missing or unreadable file gives the defaults."""
    prefs = json.loads(json.dumps(PREFS_DEFAULTS))
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError):
        return prefs
    if isinstance(saved, dict):
        for k in PREFS_DEFAULTS:  # key by key: one bad or unknown key does not lose the others
            if k == "displayNames":
                if isinstance(saved.get(k), dict):
                    prefs[k] = {a.lower(): n for a, v in saved[k].items() if isinstance(a, str) and a and (n := clean_name(v))}
            elif k in saved and isinstance(ok := _validate_prefs({k: saved[k]}), dict):
                prefs.update(ok)
    return prefs


def ui_lang(path: Path) -> str:
    """The UI language the owner saved ("en" or "ko"): the language stackshot's client API is asked for."""
    return "ko" if _read_prefs(path).get("lang") == "ko" else "en"


def _write_prefs(path: Path, prefs: dict) -> None:
    """Write to a temp file in the same directory, fsync, then rename over the old file: a reader sees the old
    prefs or the new ones, never half a file."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".prefs-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(prefs, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
