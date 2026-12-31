#!/usr/bin/env python3
"""view-door.py: `sala view-door exec -- <command ...>`, a read-only way for a headless render on this box to see sala-web's signed-in pages.

A browser cannot add a header to each request, and sala-web has no sign-in of its own (docs/web-proxy.md, *Require a sign-in*): it reads an identity from a
trusted-proxy header. So a render cannot open the page by itself. This runs a small HTTP forwarder on 127.0.0.1, ONLY while the wrapped command runs, and
adds the identity headers `sala web-identity --headers` prints (lib/web-identity.py) on the way to sala-web's unix socket. Nothing is always on, no credential is new,
no cookie is made, and the render's own credentials are never forwarded.

Every request is judged by default deny (docs/subcommands/696-view-door.md has the reasons per route):
  1. the request's Host is a loopback name with the door's own port, and none of the proxy headers (Forwarded, X-Forwarded-*, Cf-*, ...) is present: it came
     from the render, not through a tunnel or a proxy; no body and no Upgrade;
  2. the method is GET or HEAD;
  3. the path is on the allow list below (ALLOW_EXACT, ALLOW_PATTERNS, /static/),
     or it is the GET of a session's question card (dialog_read);
  4. what is forwarded is built from a short list of harmless request headers plus the identity headers; Cookie, Authorization and every other header of
     the request are dropped, and a Set-Cookie of the answer is dropped.
  5. with --board, the board's pages the shell shows (BOARD_PAGES and the files they load, BOARD_FILES; GET and HEAD) are answered on the door's own
     origin and forwarded to the board's own host with the board's read-only render cookie, read from its file inside this process; see BoardRoute.
     With --sample-board the same paths go instead to stackshot's invented sample board, run on loopback by this process, and no cookie goes with them
     (SampleBoard, SampleServer).
  6. SAMPLES (view_door_samples.py, on unless --no-samples): a GET or HEAD that passes 1 and 2 and is off the list, so would be refused, is answered by the
     door with invented data marked SAMPLE when a page needs it to draw a card, a picture or a page. Nothing of it reaches sala-web (for a refused page the
     door asks sala-web for /usage, a listed page, and serves that HTML at the address). Every other refusal stands, and no write is ever answered.
Every request, allowed, refused or answered with a sample, leaves one JSON line in <state>/view-door/<YYYY-MM>.jsonl (mode 0600): time (UTC), method, path, the query's KEYS only,
the decision, the reason, sala-web's status and the bytes sent. Never a header, a cookie, a body, an identity or a key. A start and a stop line frame each
run, with the wrapped command's first word only.

Standard library only; web-identity.py and view_door_samples.py are loaded from beside this file."""
from __future__ import annotations

import datetime
import http.client
import importlib.util
import json
import os
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

ENV_DEFAULT = "SALA_VIEW_DOOR_URL"
BOARD_MOUNT = "/_board"   # where --board puts the board on the door's own origin (the board's own root would be the shell's "/")
LANGS = {"en": "en-US", "ko": "ko-KR"}

# Refused when present: the request did not come straight from the local render.
PROXY_HEADERS = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "true-client-ip",
                 "cf-connecting-ip", "cf-ray", "cf-visitor", "cdn-loop")
# The only request headers that go on to sala-web (everything else, Cookie and Authorization first, is dropped).
PASS_HEADERS = ("accept", "accept-language", "user-agent", "if-none-match", "if-modified-since", "range", "cache-control", "pragma", "last-event-id")
# Said to sala-web on every forwarded request: an open /api/stream through the door is no page the owner looks at (routes_stream.py),
# so it holds no phone notification. The render cannot send it through (PASS_HEADERS), and the door's own is the only one.
RENDER_HEADER = "x-sala-view-door"
# Left off the answer: hop-by-hop headers, the ones send_response writes itself, and a cookie sala-web might set (the door mints none).
DROP_ANSWER = ("connection", "keep-alive", "transfer-encoding", "set-cookie", "upgrade", "te", "trailer", "proxy-authenticate", "proxy-authorization",
               "server", "date")

NAME = r"[A-Za-z0-9._~%@:+-]{1,200}"
# The pages the shell serves that a render needs (routes_pages.py): the root, the chat view, the board page, the Agents page, Usage, the old Overview address, the old
# Schedules address, the Jobs page, and a session's page. Not /terminal, not the other owner pages (machines, harness, new, side, search, lane).
# The GET /api/* routes those pages read on load. Each was read against its handler in the PR (Scope); none returns a key, token or cookie.
ALLOW_EXACT = frozenset((
    "/", "/chat", "/board", "/agents", "/overview", "/usage", "/schedules", "/jobs",
    "/api/config", "/api/account", "/api/prefs", "/api/overview", "/api/sessions", "/api/lane-names", "/api/board-items",
    "/api/chat", "/api/chat/session", "/api/chat/thread", "/api/chat/replies", "/api/chat/ready", "/api/quota", "/api/credit", "/api/spend",
    "/api/usage", "/api/usage/digest", "/api/schedules", "/api/jobs", "/api/stream",   # the page's event stream
    "/api/page-version",   # the hashes of static/'s files, for the "update available" notice
))
ALLOW_PATTERNS = tuple(re.compile(p) for p in (
    r"/s/" + NAME,                          # a session's page
    r"/api/s/\d{1,9}/(?:transcript|stream)",  # its transcript and its server-sent events
    r"/api/sleeping/" + NAME + r"/transcript",
    r"/api/v3/item/" + NAME,                # the board item sheet
    r"/api/v3/canvas/\d{1,9}",
    r"/api/resolve/" + NAME,                # a session reference to the session it is now
    r"/api/image/[0-9A-Fa-f-]{8,64}/[0-9A-Fa-f-]{8,64}/\d{1,9}/-?\d{1,9}",   # a chat image the transcript holds (read-only; the route answers only the raster types, read from the transcript by its two ids)
    r"/static/[A-Za-z0-9._~%/-]{1,200}",    # the page's own scripts, styles, fonts and icons
))
# The question card of a session (routes_dialog.py, get_dialog): what its pane shows, read only. Forwarded to sala-web
# for GET alone, not HEAD, and only with the query key static/address.js adds for a session of a linked VM (`host`).
# Not the `name` static/dialogcard.js retries with: for a pid with no live session it makes sala-web read any tmux
# session of that name, one with no page too. The POST that answers the card is refused.
DIALOG_PATH = re.compile(r"/api/s/[0-9]{1,9}/dialog")
DIALOG_KEYS = frozenset(("host",))
# --board: the board paths that are forwarded, below the board's own address. Anything else of the board is refused: no token, sign-in or API route.
# The route list and the pages the shell draws or frames, under BOARD_MOUNT only.
BOARD_PAGES = tuple(re.compile(p) for p in (
    r"/?",                                                      # the home
    r"/fragment-routes\.json",                                  # the list of pages the shell draws as fragments
    r"/items/" + NAME + r"(?:/brief)?/?",
    r"/(?:projects|infra)/" + NAME + r"/?",                     # a project page, in the folders the shell knows (static/address.js BOARD_PAGE)
    r"/(?:runners|closed|projects|canvas|audits|search|open)/?",
    r"/canvas/\d{1,9}/?",
))
# What those pages load by the board's own address, which the board writes without BOARD_MOUNT: also answered at that address on the door. An item's brief is
# the one page among them: the home's item panel reads it there (the board's route writes nothing).
BOARD_FILES = tuple(re.compile(p) for p in (
    r"/canvas/\d{1,9}/raw",                                     # the canvas itself, in the canvas page's frame
    r"/static/[0-9a-f]{12}\.(?:js|css)",                        # a whole page's scripts and styles, named by their hash
    r"/fonts/[A-Za-z0-9_.-]+",
    r"/items/" + NAME + r"/brief",                              # the item panel's read
))
# A board at its host's root may write "/<name>" in front of its addresses. Only its own name is taken there, as the board itself says it (BoardRoute.owns);
# these first parts are the board server's routes, never a board's name, and are not even asked about.
NOT_A_BOARD = frozenset((".well-known", "admin", "all", "answer-tokens", "api", "app-signin", "app-update", "audit", "audits", "auth", "authorize", "board",
                         "boards", "canvas", "chat", "client", "closed", "colors", "consent", "drive", "files", "find", "fonts", "for-you", "frontdoor",
                         "harness", "healthz", "hook", "infra", "items", "jobs", "join", "keys", "landed", "lane", "login", "machines", "mcp", "mockup", "new",
                         "open", "overview", "prefs", "probe", "projects", "register", "render-stamp", "routing", "runners", "search", "sessions", "side",
                         "static", "token", "ui", "usage", "verify"))
REDIRECTS = (301, 302, 303, 307, 308)
# What the sample board's pages ask for at the root of its address besides BOARD_FILES: the stream that says the board is reachable, the title's icon and the
# tokens of the answer boxes (invented, of the sample only; the real board's are never asked for, and no write is forwarded to either).
SAMPLE_ROOT_PATHS = ("/render-stamp", "/favicon.svg", "/answer-tokens")
# The only variables --sample-board's commands get (uv and the sample server): nothing that could carry a key or a token.
SAMPLE_ENV = ("HOME", "PATH", "TMPDIR", "LANG", "LC_ALL", "XDG_CACHE_HOME", "UV_CACHE_DIR")
SAMPLE_SYNC_SECONDS, SAMPLE_START_SECONDS = 600, 60

# The terminal address the render is told, in every mode: the door's own, never this machine's, which may be another origin the door does not stand in front
# of. There it is the samples' stand-in, or with --no-samples refused. sala-web names the address as `terminalUrl` in the config document (static/app.js and
# static/terminal.js read it), which /api/config answers and an event stream can carry (today not to a render), so the door rewrites it in both.
TERMINAL_URL = re.compile(rb'("terminalUrl"\s*:\s*)"(?:[^"\\]|\\.)*"')

HELP = """usage: sala view-door exec [--lang en|ko] [--board | --sample-board] [--no-samples] [--upstream <socket|http://127.0.0.1:port>] [--env NAME] [--] <command> [args...]

Run <command> with a read-only door to sala-web's signed-in pages, for a headless render on this box. The door is a small forwarder on 127.0.0.1 (a free
port) that lives only while <command> runs: it is started first, its address is put in the environment variable SALA_VIEW_DOOR_URL (--env NAME picks
another name) for <command>, and it is stopped when <command> ends, on an error or a signal too. The exit code is <command>'s (128+n for a signal n).
No listener stays, no credential is new and no cookie is made. A render opens $SALA_VIEW_DOOR_URL/chat, /board, /agents, /overview, /usage, /schedules, /jobs or /s/<name>.

The door adds the identity headers `sala web-identity --headers` prints, never forwards the request's own Cookie, Authorization or identity headers, and answers 403 to:
  - a request whose Host is not 127.0.0.1, localhost or [::1] with the door's port, or that carries Forwarded, X-Forwarded-*, Cf-Connecting-Ip, Cf-Ray
    or another proxy header (it did not come from the local render), or has a body or an Upgrade (no websocket);
  - any method but GET and HEAD (the two beacons a page posts on load, /api/chat/rendered and /api/read, are refused and never reach sala-web);
  - any path off the list: the pages /, /chat, /board, /agents, /overview, /usage, /schedules, /jobs and /s/<name>; /static/*; and the read-only /api routes config, account, prefs,
    overview, sessions, lane-names, board-items, chat, chat/session, chat/thread, chat/replies, chat/ready, quota, credit, spend, usage, usage/digest, schedules, jobs, stream, s/<pid>/transcript, s/<pid>/stream,
    sleeping/<name>/transcript, v3/item/<key>, v3/canvas/<n>, resolve/<ref> and image/<id>/<id>/<n>/<n> (a chat image the
    transcript holds). Also GET (not HEAD) of /api/s/<pid>/dialog, the question or permission dialog a session's
    pane shows, with no query key but host (never name); the POST that answers it is refused. Never
    /terminal, /api/shell, /api/debug, /api/upload, /api/push,
    /api/spawn or /api/bedrock-key.

Samples. Some of what is refused is what a card or a page is drawn from, so the door answers those GETs itself with invented data that says SAMPLE on screen:
the temporary Bedrock key card and its chip, the login and usage-limit cards of a session, waiting messages,
a lane's details, the Machines and Harness
tabs, the replies behind a usage figure, a job's runs, search, the name-and-picture sheet, saved colors, the New session and Side session forms, and pictures
(avatars and attached images), and with --board the sidebar's open count and Runners entry and the Audits link and Audit now button over a board page (the
board's own pages are not sampled). The pages /machines, /harness, /new, /side, /search, /find, /lane/<id> and /jobs/<name> are served too (the door fetches
/usage for them). The login and usage-limit cards are shown on every session, whatever this machine's switches say. sala-web never sees the refused request
and never gets a sample, a write is still refused, and the /terminal page and an operation's log are not sampled (they are only real data). No real
terminal is drawn: a terminal frame gets the door's own stand-in page of invented text at /tty/, and /sample-shell is the Shell drawer over it with its
Paste box open (a phone or a desktop width).
No real terminal, in any mode. api/config and the event streams name the door's own tty/?arg= as the terminal address, whatever this machine's is, and a
redirect that would leave the door is refused.
--no-samples    refuse all of it, as if there were none: the page as this machine's data draws it through the door (a terminal frame is refused).

--lang ko|en    the interface language of the render. sala-web does not read Accept-Language: the language is the saved page setting (prefs `lang`), which
                the page reads from the served page and from /api/prefs. The door passes the request's Accept-Language through, adds the one for --lang
                when the request has none, and, with --lang, shows that language in the served page and in /api/prefs (the saved setting is not
                changed: the door writes nothing). Board texts come in the saved language. Default: unset, the saved language.
--board         also show the board's pages inside the shell. The page's Board link is made the door's own address (/_board), and the door forwards GET
                and HEAD of these, and no other, to the board at SALA_BOARD_URL with the board's read-only render cookie:
                  under /_board: / (the home), fragment-routes.json, items/<id>, items/<id>/brief, projects/<page>, infra/<page>, runners, closed,
                  projects, canvas, audits, search, open and canvas/<n>;
                  under /_board and at the board's own address: canvas/<n>/raw, static/<hash>.js|css, fonts/<file> and items/<id>/brief.
                A board at its host's root also answers these behind "/<name>", its own name only: the door asks the board for /<name>/ once, and takes the
                name only when that page is the board's home at that address. Otherwise the address is refused.
                X-Sala-Shell goes on when the render sends it as 1 (the page's fragment), else not (the whole page). A redirect to a listed path of the same board
                is relayed as the door's own path; any other redirect is refused. The cookie is read from ~/.config/stackshot/render-cookie (or
                render-cookie.<name> when the board's URL path starts with that name) inside the door, sent only to the board's own host, never to the render
                and never to sala-web, and a Set-Cookie of the board is dropped. The board itself refuses a page its cookie may not read. With no cookie file
                the door answers 503 for those paths. Default: off, the board is not served.
--sample-board  as --board, but the pages are those of stackshot's invented sample board (`stackshot sample-board`), so the item, brief and list
                pages can be drawn without any board's sign-in. The door runs it on 127.0.0.1 from the stackshot checkout (SALA_STACKSHOT_DIR, else
                ~/stackshot) while <command> runs and stops it after. The checkout is only read: the Python environment is built in
                <state>/view-door/sample-board-venv with `uv sync --frozen` (uv: SALA_STACKSHOT_UV, else PATH). No render cookie is read and no
                Cookie, Authorization or identity header is sent to it, and the board set in SALA_BOARD_URL is not asked for anything.
                A render opens $SALA_VIEW_DOOR_URL/board (the home) or /board?<path>, for /closed, /projects, /projects/sample-app,
                /items/s1 to /items/s4, /items/s1/brief and /items/s2/brief. sala-web draws its Board link, and so the frame, only with
                SALA_BOARD_URL set. The sample alone also gets GET and HEAD of /answer-tokens (the answer boxes' tokens) at the door's root;
                sending an answer is refused. The shell around the page is this box's own sala-web: the private content guard below holds.
--upstream      sala-web's unix socket (default SALA_WEB_SOCKET, else $XDG_RUNTIME_DIR/sala-web/sala-web.sock) or a loopback http address.
--env NAME      the variable that carries the door's address (default SALA_VIEW_DOOR_URL).

Log: one JSON line per request (decision allow, refuse or sample), in <state>/view-door/<YYYY-MM>.jsonl (mode 0600): time (UTC), method, path, the query's keys only,
decision, reason, sala-web's status and bytes; plus a start and a stop line per run holding the command's first word. No header, cookie, body, identity or
key is ever written.

Private content. The signed-in pages hold private chat material. A render through the door stays on this box: its screenshots and text are never uploaded
to a board, canvas, pull request or CI artifact. Checks on the chat use synthetic or test-session content where possible. A render of real chat content
reports layout facts only (sizes, positions, counts), never text.
"""


def _load_identity():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("web_identity", os.path.join(here, "web-identity.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True      # no compiled module is left in the checkout
    spec.loader.exec_module(mod)
    return mod


def _load_samples():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("view_door_samples", os.path.join(here, "view_door_samples.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WI = _load_identity()
SAMPLES = _load_samples()


def state_dir() -> str:
    return os.environ.get("SALA_STATE_DIR") or os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "salamander")


class Log:
    """One JSON line per event in a monthly file under <state>/view-door/, mode 0600. A write is one os.write under a lock; a failed write loses the line, not the door."""

    def __init__(self, root: str):
        self.dir = os.path.join(root, "view-door")
        self.lock = threading.Lock()
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.write({"event": "probe"}, probe=True)

    def write(self, rec: dict, probe: bool = False) -> None:
        now = datetime.datetime.now(datetime.timezone.utc)
        path = os.path.join(self.dir, now.strftime("%Y-%m") + ".jsonl")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.fchmod(fd, 0o600)
            if probe:
                return
            line = json.dumps({"t": now.strftime("%Y-%m-%dT%H:%M:%SZ"), **rec}, ensure_ascii=True, separators=(",", ":")) + "\n"
            with self.lock:
                os.write(fd, line.encode("ascii"))
        finally:
            os.close(fd)

    def event(self, rec: dict) -> None:
        try:
            self.write(rec)
        except OSError:
            pass


def clean(s: str, n: int) -> str:
    return "".join(c if " " < c < "\x7f" else "?" for c in s)[:n]


def split_target(target: str) -> str | None:
    """The path of an origin-form request target, or None when the target is any other form or could be read two ways. The one string judged here is the
    one serve() forwards: a single leading "/", no "//", no "#", no space, control or non-ASCII character (absolute-form, asterisk-form, authority-form and
    empty targets all fail the first test)."""
    if not target.startswith("/") or target.startswith("//") or "#" in target:
        return None
    if any(not " " < c < "\x7f" for c in target):
        return None
    return target.split("?", 1)[0]


def board_path(path: str, prefix: str, owns) -> str | None:
    """The path below the board's address (`prefix`, "" for a board at its host's root) for a door path the board answers, else None. Under BOARD_MOUNT:
    BOARD_PAGES and BOARD_FILES; at the board's own address: BOARD_FILES. A board at its host's root also answers them behind "/<name>", for the one name
    `owns` says is its own. Judged like path_allowed, and no control character, encoded or not."""
    decoded = unquote(path)
    if "\\" in path or re.search(r"%(?:2f|5c)", path, re.I) or any(c < " " or "\x7f" <= c <= "\x9f" for c in decoded) or any(seg in (".", "..") for seg in decoded.split("/")):
        return None
    if path == BOARD_MOUNT or path.startswith(BOARD_MOUNT + "/"):
        rest, listed = path[len(BOARD_MOUNT):], BOARD_PAGES + BOARD_FILES
    elif path.startswith(prefix + "/"):
        rest, listed = path[len(prefix):], BOARD_FILES
    else:
        return None
    if any(p.fullmatch(rest) for p in listed):
        return rest or "/"
    named = None if prefix else re.fullmatch(r"/([a-z][a-z0-9-]{1,31})(/.*)", rest)
    if named and named[1] not in NOT_A_BOARD and any(p.fullmatch(named[2]) for p in listed) and owns(named[1]):
        return rest
    return None


def plain_path(path: str) -> bool:
    """A path that can be read one way only: no backslash, encoded slash, NUL or dot segment."""
    if not path.startswith("/") or "\\" in path:
        return False
    if re.search(r"%(?:2f|5c)", path, re.I):   # an encoded slash or backslash: the upstream may split it into segments the list never saw
        return False
    decoded = unquote(path)
    return "\x00" not in decoded and not any(seg in (".", "..") for seg in decoded.split("/"))


def own_terminal(data: bytes) -> bytes:
    """A JSON document, or a line of an event stream, with the door's terminal address for sala-web's."""
    return TERMINAL_URL.sub(rb'\1"tty/?arg="', data)


def stays_on_door(location: str) -> bool:
    """Whether a redirect's Location keeps the render on the door: an address with no scheme and no host, readable one way only. A browser reads a
    backslash as a slash and drops tabs and newlines."""
    return (all(" " < c < "\x7f" for c in location) and not re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", location)
            and not location.replace("\\", "/").startswith("//"))


def path_allowed(path: str) -> bool:
    if not plain_path(path):
        return False
    if path in ALLOW_EXACT:
        return True
    return any(p.fullmatch(path) for p in ALLOW_PATTERNS)


def dialog_read(method: str, target: str) -> bool:
    """Whether this is the read of a question card: a GET of DIALOG_PATH as written, no query key but DIALOG_KEYS."""
    path, _, query = target.partition("?")
    keys = {k for k, _ in parse_qsl(query, keep_blank_values=True)}
    return method == "GET" and bool(DIALOG_PATH.fullmatch(path)) and keys <= DIALOG_KEYS


def loopback_host(value: str, port: int) -> bool:
    v = value.strip().lower()
    if v.startswith("["):
        host, _, rest = v.partition("]")
        host += "]"
        given = rest[1:] if rest.startswith(":") else None
    else:
        host, sep, given = v.partition(":")
        given = given if sep else None
    return host in ("127.0.0.1", "localhost", "[::1]") and given == str(port)


class UnixConn(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._path)
        self.sock = s


def resolve_upstream(arg: str | None) -> tuple[str, str | int]:
    """("unix", path) or ("tcp", (host, port)). A tcp upstream must be loopback: the identity headers go to it."""
    v = arg or WI.setting("SALA_WEB_SOCKET") or os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "sala-web", "sala-web.sock")
    if v.startswith("~/"):
        v = os.path.expanduser(v)
    if v.startswith("http://"):
        u = urlsplit(v)
        if u.hostname not in ("127.0.0.1", "localhost", "::1") or not u.port:
            raise ValueError("--upstream over http must be a loopback address with a port")
        return "tcp", (u.hostname, u.port)
    if not v.startswith("/"):
        raise ValueError("--upstream is a socket path or http://127.0.0.1:<port>")
    return "unix", v


class BoardRoute:
    """The board behind --board: its origin pinned from SALA_BOARD_URL, and the render cookie's file. The cookie is read from the file at each request, inside
    this process, and goes only to this host; it is never logged, never in an answer and never sent to sala-web."""

    def __init__(self, url: str, cookie_dir: str):
        u = urlsplit(url.strip().rstrip("/"))
        if u.scheme not in ("http", "https") or not u.hostname or u.query or u.fragment:
            raise ValueError("--board needs SALA_BOARD_URL set to an http(s) address of the board")
        if u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("--board sends a cookie only over https (or to a loopback board)")
        self.scheme, self.host, self.port, self.prefix = u.scheme, u.hostname, u.port or (443 if u.scheme == "https" else 80), u.path.rstrip("/")
        self.netloc = u.netloc
        self.name = None      # a board at its host's root: its own name, once the board has said it (owns)
        first = self.prefix.strip("/").split("/")[0]
        named = os.path.join(cookie_dir, "render-cookie." + first)
        self.cookie_file = named if first and re.fullmatch(r"[a-z][a-z0-9-]{1,31}", first) and os.path.isfile(named) else os.path.join(cookie_dir, "render-cookie")

    def cookie(self) -> str | None:
        """The one `name=value` line of the file, or None when the file is missing or is not one such line."""
        try:
            with open(self.cookie_file, encoding="ascii") as f:
                line = f.read(4096).strip()
        except (OSError, UnicodeDecodeError):
            return None
        return line if re.fullmatch(r"[A-Za-z0-9_]{1,64}=[\x21-\x7e]{1,2048}", line) and ";" not in line else None

    def owns(self, name: str) -> bool:
        """Whether the board at this host's root is the one named `name`, by the board's own answer: its home at /<name>/ is a page whose sign-in link is
        /<name>/. Any other answer is no, so the address is refused. The name is kept once said and is never printed or logged."""
        if self.name is not None:
            return name == self.name
        cookie = self.cookie()
        if cookie is None:
            return False
        conn = self.connect()
        try:
            conn.request("GET", f"/{name}/", headers={"Cookie": cookie, "Accept": "text/html"})
            resp = conn.getresponse()
            page = resp.read(8 << 20) if resp.status == 200 else b""
        except (OSError, http.client.HTTPException, ValueError):
            return False
        finally:
            conn.close()
        if f'<a href="/{name}/" id="conn-signin">'.encode() not in page:
            return False
        self.name = name
        return True

    def relay(self, location: str, asked: str) -> str | None:
        """The door path for a redirect the board answered to `asked`, or None when it leaves the board's host or names no listed board path."""
        if not location:
            return None
        try:
            u = urlsplit(urljoin(f"{self.scheme}://{self.netloc}{asked}", location))
            port = u.port or (443 if u.scheme == "https" else 80)
        except ValueError:
            return None
        if u.scheme != self.scheme or u.hostname != self.host or port != self.port or "@" in u.netloc:
            return None
        path = u.path or "/"
        if self.prefix and path != self.prefix and not path.startswith(self.prefix + "/"):
            return None
        to = BOARD_MOUNT + path[len(self.prefix):]
        if board_path(to, self.prefix, self.owns) is None:
            return None
        to += ("?" + u.query if u.query else "") + ("#" + u.fragment if u.fragment else "")
        return to if all(" " < c < "\x7f" for c in to) else None

    def path_of(self, path: str) -> str | None:
        """The board's own path for a door path this route answers, else None."""
        return board_path(path, self.prefix, self.owns)

    def connect(self):
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port, timeout=60)
        return http.client.HTTPConnection(self.host, self.port, timeout=60)


class SampleBoard(BoardRoute):
    """--sample-board's route: the sample server on loopback. It has no cookie to read and no name of its own."""

    def __init__(self, url: str):
        if not url.startswith("http://127.0.0.1:"):
            raise ValueError("the sample board did not answer with a loopback address")
        super().__init__(url, "")

    def cookie(self) -> str:
        return ""

    def owns(self, name: str) -> bool:
        return False

    def path_of(self, path: str) -> str | None:
        return path if path in SAMPLE_ROOT_PATHS else super().path_of(path)


class SampleServer:
    """`stackshot sample-board` from a stackshot checkout, as this process's child. The checkout is only read: its environment is built under `state`."""

    def __init__(self, checkout: str, uv: str, state: str):
        self.checkout, self.uv = checkout, uv
        self.venv = os.path.join(state, "view-door", "sample-board-venv")
        self.proc = None

    def start(self) -> str:
        """The server's address, once it listens. Raises ValueError or OSError."""
        if not os.path.isfile(os.path.join(self.checkout, "pyproject.toml")):
            raise ValueError("--sample-board needs a stackshot checkout (SALA_STACKSHOT_DIR, else ~/stackshot)")
        env = {k: os.environ[k] for k in SAMPLE_ENV if k in os.environ}
        env.update(UV_PROJECT_ENVIRONMENT=self.venv, PYTHONDONTWRITEBYTECODE="1")
        sync = [self.uv, "sync", "--quiet", "--frozen", "--project", self.checkout, "--extra", "server"]
        try:
            if subprocess.run(sync, env=env, stdin=subprocess.DEVNULL, stdout=sys.stderr, timeout=SAMPLE_SYNC_SECONDS).returncode:
                raise ValueError("uv sync of the stackshot checkout failed")
        except subprocess.TimeoutExpired:
            raise ValueError("uv sync of the stackshot checkout did not end") from None
        self.proc = subprocess.Popen([os.path.join(self.venv, "bin", "stackshot"), "sample-board"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        if not select.select([self.proc.stdout], [], [], SAMPLE_START_SECONDS)[0]:
            raise ValueError("the sample board did not start")
        try:
            return str(json.loads(self.proc.stdout.readline())["url"])
        except (ValueError, KeyError, TypeError):
            raise ValueError("the sample board did not start (is the stackshot checkout new enough to have `sample-board`?)") from None

    def stop(self) -> None:
        """SIGTERM to the child's own PID (it removes its temporary folder), SIGKILL when it does not end."""
        if self.proc is None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
        self.proc = None


class Door(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, upstream, lang: str | None, log: Log, board: BoardRoute | None = None, samples: bool = False):
        super().__init__(("127.0.0.1", 0), Handler)
        self.upstream, self.lang, self.log, self.board = upstream, lang, log, board
        self.samples = SAMPLES if samples else None
        self.port = self.server_address[1]

    def connect(self):
        kind, where = self.upstream
        if kind == "unix":
            return UnixConn(where, 120)
        return http.client.HTTPConnection(where[0], where[1], timeout=120)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    server_version = "sala-view-door"
    sys_version = ""

    def log_message(self, *args) -> None:
        pass

    def handle_one_request(self) -> None:
        try:
            self.raw_requestline = self.rfile.readline(65537)
            self.close_connection = True
            if len(self.raw_requestline) > 65536:
                self.requestline, self.request_version, self.command = "", "", ""
                self.send_error(414)
                return
            if not self.raw_requestline or not self.parse_request():
                return
            self.serve()
            self.wfile.flush()
        except (TimeoutError, ConnectionError, OSError):
            self.close_connection = True

    def send_error(self, code, message=None, explain=None) -> None:   # a request line the parser refused
        self.record(self.refuse_with(code, "malformed"), None, 0)

    # -- one request ---------------------------------------------------------------------------------------------------------------------------
    def record(self, reason: str | None, status: int | None, nbytes: int, sample: str | None = None) -> None:
        parts = urlsplit(getattr(self, "path", "") or "")
        keys = sorted({clean(k, 40) for k, _ in parse_qsl(parts.query, keep_blank_values=True)})[:20]
        self.server.log.event({"event": "request", "method": clean(getattr(self, "command", "") or "", 16), "path": clean(parts.path, 300), "query_keys": keys,
                               "decision": "refuse" if reason else "sample" if sample else "allow", "reason": reason or sample, "upstream_status": status,
                               "bytes": nbytes})

    def refuse_with(self, code: int, reason: str) -> str:
        body = f"refused: {reason}\n".encode()
        try:
            self.send_response_only(code)
            for k, v in (("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("Connection", "close")):
                self.send_header(k, v)
            self.end_headers()
            if getattr(self, "command", "") != "HEAD":
                self.wfile.write(body)
        except OSError:
            pass
        return reason

    def judge(self) -> str | None:
        """The reason to refuse, or None."""
        if self.request_version not in ("HTTP/1.0", "HTTP/1.1"):   # a request line of two words (HTTP/0.9) has no headers to judge
            return "malformed"
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or not loopback_host(hosts[0], self.server.port):
            return "host-not-loopback"
        if any(self.headers.get(h) is not None for h in PROXY_HEADERS):
            return "proxied"
        if self.headers.get("Upgrade") is not None or "upgrade" in (self.headers.get("Connection") or "").lower():
            return "upgrade"
        if self.headers.get("Transfer-Encoding") is not None or (self.headers.get("Content-Length") or "0").strip() not in ("", "0"):
            return "body"
        if self.command not in ("GET", "HEAD"):
            return "method"
        path = split_target(self.path)
        if path is None:
            return "target-not-origin-form"
        if not path_allowed(path) and not self.of_the_board(path) and not dialog_read(self.command, self.path):
            return "path-not-listed"
        return None

    def of_the_board(self, path: str) -> bool:
        board = self.server.board
        return bool(board) and board.path_of(path) is not None

    def upstream_headers(self) -> dict[str, str]:
        out = {k: v for k in PASS_HEADERS if (v := self.headers.get(k)) is not None}
        lang = self.server.lang
        if lang and "accept-language" not in out:
            out["accept-language"] = LANGS[lang]
        for name, value in WI.headers():   # read at each request, as sala web-identity --headers reads at each call
            out[name] = value
        out[RENDER_HEADER] = "1"
        return out

    def serve(self) -> None:
        reason = self.judge()
        lang, samples = self.server.lang, self.server.samples
        path_only = self.path.split("?", 1)[0]   # the string judge() judged: the target is origin-form here
        shell = False
        # judge() has passed every other rule: host, proxy, body, GET or HEAD. A board path is sampled only when the board is on (--board).
        if reason == "path-not-listed" and samples and plain_path(path_only) and (self.server.board or not path_only.startswith(BOARD_MOUNT + "/")):
            made = samples.answer(path_only, self.path[len(path_only) + 1:])
            if made is not None:
                self.answer_sample(*made)
                return
            shell = samples.is_page(path_only)
            reason = None if shell else reason
        if reason:
            self.record(self.refuse_with(403, reason), None, 0)
            return
        if self.of_the_board(path_only):
            self.serve_board(path_only)
            return
        target = samples.SHELL if shell else self.path   # a refused page is never asked of sala-web: the listed shell is, and drawn at that address
        flags = bool(samples) and path_only == "/api/config"
        pages = shell or not path_only.startswith(("/api/", "/static/"))
        config = path_only == "/api/config"
        rewrite = flags or ((bool(lang) or bool(self.server.board)) and path_only == "/api/prefs") or (pages and bool(lang or self.server.board or samples))
        conn = self.server.connect()
        status, sent = None, 0
        try:
            try:
                headers = self.upstream_headers()
                if shell or config or (samples and pages):   # a 304 would leave the render with a copy the door did not change
                    headers = {k: v for k, v in headers.items() if k not in ("if-none-match", "if-modified-since", "range")}
                conn.request(self.command, target, headers=headers)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException, ValueError):
                self.record(self.refuse_with(502, "upstream-error"), None, 0)
                return
            status = resp.status
            if status in REDIRECTS and not stays_on_door(resp.getheader("Location") or ""):   # sala-web's old-address redirect, a sign-in page elsewhere
                self.record(self.refuse_with(403, "redirect-off-door"), status, 0)
                return
            ctype = resp.getheader("Content-Type", "") or ""
            rewrite = rewrite and self.command == "GET" and status == 200 and (
                ctype.startswith("text/html") or ("json" in ctype and (flags or (bool(lang) and path_only == "/api/prefs"))))
            body, sample = None, "page" if shell else None
            if rewrite and flags:
                raw = resp.read(8 << 20)
                body = samples.flagged(raw)
                sample = "switches-on" if body is not None else None
                body = raw if body is None else body
            elif rewrite:
                body = self.rewritten(resp.read(8 << 20), path_only)
                if samples and ctype.startswith("text/html"):
                    body = samples.marked(samples.shell_at(body, path_only) if shell else body)
            if config and self.command == "GET":   # whatever the status and type say: no mode hands the render this machine's terminal address
                body = own_terminal(resp.read(8 << 20) if body is None else body)
            events = body is None and ctype.startswith("text/event-stream")
            self.send_response(status)
            for k, v in resp.getheaders():
                if k.lower() in DROP_ANSWER + ("refresh",) or ((body is not None or events) and k.lower() == "content-length"):   # a rewrite changes the length
                    continue
                self.send_header(k, v)
            if body is not None:
                self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command == "HEAD":
                self.record(None, status, 0, sample)
                return
            try:
                if body is not None:
                    self.wfile.write(body)
                    sent = len(body)
                else:
                    # one chunk at a time, each going out as it arrives; an event stream in whole lines (its config event names the
                    # terminal address), by read1 alone: readline waits for the NEXT chunk, holding back the line already here
                    held = b""
                    while True:
                        chunk = resp.read1(65536)
                        if events:
                            lines, newline, rest = (held + chunk).rpartition(b"\n")
                            out, held = (own_terminal(lines + newline), rest) if chunk else (own_terminal(held), b"")
                        else:
                            out = chunk
                        if out:
                            self.wfile.write(out)
                            self.wfile.flush()
                            sent += len(out)
                        if not chunk:
                            break
            except (OSError, http.client.HTTPException):
                pass   # the render went away, or sala-web ended the stream
            self.record(None, status, sent, sample)
        finally:
            conn.close()

    def answer_sample(self, ctype: str, body: bytes) -> None:
        """The door's own answer in place of a refused GET: nothing is forwarded."""
        self.send_response(200)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        sent = 0
        if self.command != "HEAD":
            self.wfile.write(body)
            sent = len(body)
        self.record(None, None, sent, "picture" if ctype.startswith("image/") else "data")

    def serve_board(self, path_only: str) -> None:
        """GET or HEAD of a listed board path, forwarded to the pinned board host with the render cookie. X-Sala-Shell goes on only when the render sent it as "1",
        as to the board itself: with it the board answers a page's fragment, without it the whole page a frame shows."""
        board = self.server.board
        cookie = board.cookie()
        if cookie is None:
            self.record(self.refuse_with(503, "board-cookie-missing"), None, 0)
            return
        query = self.path[len(path_only):]
        target = board.prefix + board.path_of(path_only) + query
        headers = {k: v for k in PASS_HEADERS + ("sec-fetch-dest",) if (v := self.headers.get(k)) is not None}
        if self.headers.get("x-sala-shell") == "1":
            headers["x-sala-shell"] = "1"
        if cookie:   # "" is the sample board: it gets none
            headers["Cookie"] = cookie
        conn = board.connect()
        sent = 0
        try:
            try:
                conn.request(self.command, target, headers=headers)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException, ValueError):
                self.record(self.refuse_with(502, "board-upstream-error"), None, 0)
                return
            to = None
            if resp.status in REDIRECTS:   # only a redirect to a listed path of the same board is relayed, as the door's own path
                to = board.relay(resp.getheader("Location") or "", target)
                if to is None:
                    self.record(self.refuse_with(403, "board-redirect-not-listed"), resp.status, 0)
                    return
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() in DROP_ANSWER or k.lower() in ("location", "refresh") or (to and k.lower() == "content-length"):   # no cookie, nothing that leaves the door's origin
                    continue
                self.send_header(k, v)
            if to:
                self.send_header("Location", to)
                self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD" and not to:
                try:
                    while chunk := resp.read1(65536):   # as it arrives: the sample board's page stamp is a stream that stays open
                        self.wfile.write(chunk)
                        sent += len(chunk)
                except (OSError, http.client.HTTPException):
                    pass
            self.record(None, resp.status, sent)
        finally:
            conn.close()

    def rewritten(self, raw: bytes, path: str) -> bytes:
        lang = self.server.lang
        if path != "/api/prefs":
            if self.server.board:   # the page's Board link is the door's own address, so the board's frame mounts on this origin (address.js board.base)
                to = f"http://127.0.0.1:{self.server.port}{BOARD_MOUNT}".encode()
                raw = re.sub(rb'(<a\s[^>]*?id="v3-board"[^>]*?\shref=")[^"]*(")', lambda m: m.group(1) + to + m.group(2), raw, count=1)
            if not lang:
                return raw
        if path == "/api/prefs":
            try:
                doc = json.loads(raw)
                if isinstance(doc, dict):
                    doc["lang"] = lang
                    return json.dumps(doc, ensure_ascii=False).encode()
            except ValueError:
                pass
            return raw
        return re.sub(rb'(<html\s[^>]*?lang=")[a-z]{2}(")', rb"\g<1>" + lang.encode() + rb"\g<2>", raw, count=1)


def usage_error(msg: str) -> int:
    sys.stderr.write(f"sala view-door: {msg}\n(see: sala view-door --help)\n")
    return 2


def run_exec(argv: list[str]) -> int:
    lang = upstream_arg = None
    use_board, use_sample, samples = False, False, True
    env_name = ENV_DEFAULT
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            i += 1
            break
        if a == "--board":
            use_board = True
            i += 1
            continue
        if a == "--sample-board":
            use_sample = True
            i += 1
            continue
        if a == "--no-samples":
            samples = False
            i += 1
            continue
        if a in ("--lang", "--upstream", "--env"):
            if i + 1 >= len(argv):
                return usage_error(f"{a} takes a value")
            v = argv[i + 1]
            if a == "--lang":
                if v not in LANGS:
                    return usage_error("--lang is en or ko")
                lang = v
            elif a == "--upstream":
                upstream_arg = v
            else:
                if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", v):
                    return usage_error("--env is an upper case variable name")
                env_name = v
            i += 2
            continue
        if a.startswith("-"):
            return usage_error(f"unknown option {a}")
        break
    cmd = argv[i:]
    if not cmd:
        return usage_error("exec needs a command after --")
    if use_board and use_sample:
        return usage_error("--board and --sample-board are two boards: give one")

    def interrupted(sig, _frame):   # a signal before the command runs still stops the sample board
        raise SystemExit(128 + sig)
    old = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGTERM, signal.SIGHUP)}
    sample = None
    try:
        try:
            upstream = resolve_upstream(upstream_arg)
            board = BoardRoute(WI.setting("SALA_BOARD_URL"), os.path.join(os.path.expanduser("~"), ".config", "stackshot")) if use_board else None
            log = Log(state_dir())
            if use_sample:
                checkout = os.path.expanduser(WI.setting("SALA_STACKSHOT_DIR") or "~/stackshot")
                uv = WI.setting("SALA_STACKSHOT_UV") or shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
                sample = SampleServer(checkout, uv, state_dir())
                board = SampleBoard(sample.start())
        except (ValueError, OSError) as e:
            return usage_error(f"cannot start: {e.strerror if isinstance(e, OSError) and e.strerror else e}")
        return run_command(cmd, env_name, Door(upstream, lang, log, board, samples), use_sample)
    finally:
        if sample:
            sample.stop()
        for sig, h in old.items():
            signal.signal(sig, h)


def run_command(cmd: list[str], env_name: str, door: Door, sample: bool) -> int:
    """Serve the door while `cmd` runs; its exit code."""
    log = door.log
    threading.Thread(target=door.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
    first = clean(os.path.basename(cmd[0]), 64)
    log.event({"event": "start", "command": first, "port": door.port, "lang": door.lang, "board": door.board is not None and not sample,
               "sample_board": sample, "samples": door.samples is not None})
    env = {**os.environ, env_name: f"http://127.0.0.1:{door.port}"}
    code, proc, got = 127, None, []
    old = {}
    try:
        try:
            proc = subprocess.Popen(cmd, env=env)
        except FileNotFoundError:
            sys.stderr.write(f"sala view-door: {first}: command not found\n")
        except PermissionError:
            code = 126
            sys.stderr.write(f"sala view-door: {first}: cannot execute\n")
        if proc is not None:
            def forward(sig, _frame):
                got.append(sig)
                proc.send_signal(sig)
            for sig in (signal.SIGTERM, signal.SIGHUP):
                old[sig] = signal.signal(sig, forward)
            old[signal.SIGINT] = signal.signal(signal.SIGINT, signal.SIG_IGN)   # a ^C reaches the command from the terminal; the door outlives it only until it ends
            rc = proc.wait()
            code = 128 - rc if rc < 0 else rc
    finally:
        door.shutdown()
        door.server_close()
        log.event({"event": "stop", "command": first, "port": door.port, "exit": code})
        for sig, h in old.items():
            signal.signal(sig, h)
    return code


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        sys.stdout.write(HELP)
        return 0 if argv else 2
    if argv[0] == "exec":
        return run_exec(argv[1:])
    return usage_error(f"unknown argument {argv[0]}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
