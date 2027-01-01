"""sala-web: a web UI for the Claude Code sessions in tmux on this machine.

Every endpoint and what it answers is listed in docs/web-endpoints.md.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import html as htmllib
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, quote

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route, request_response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp

from . import board as B
from . import chatcapture as CCAP
from . import chatmatters as CM
from . import chatview as CV
from . import chatstore as CS
from . import chatreconcile as CRC
from . import chatpage as CP
from . import compress
from . import minify as MF
from . import idlecompact as IC
from . import promisewatch as PW
from . import handoff as HO
from . import notify as NF
from . import stripsource as SS
from . import access as ACS
from . import refusal_log
from . import request_log
from . import apicredit as AC
from . import appgoogle as AG
from . import appsignin as AS
from . import routes_appupdate
from . import routes_callrecord
from . import routes_apperror
from . import routes_chat
from . import routes_debug
from . import routes_dialog
from . import routes_logincard
from . import routes_usagecard
from . import routes_item
from . import tapanswer as TAP
from . import routes_outbox
from . import routes_pages
from . import routes_prefs
from . import routes_profile
from . import pagetitle as PT
from . import profile as PF
from . import routes_push
from . import vmpush as VP
from . import routes_jobs
from . import routes_reads
from . import routes_send
from . import routes_shell
from . import shelllink as SL
from . import routes_spawn
from . import routes_stop
from . import routes_stream
from . import routes_transcript
from . import routes_upload
from .appstate import AppState
from . import account as ACC
from . import clientkind as CK
from . import owner as OW
from . import signin_guard as SG
from . import signin_gate as SIG
from . import emergency as EM
from . import emergency_button as EB
from . import owner_signin as OS
from . import routes_emergency as RE
from .old_address import OldAddress
from .drain_refused import DrainRefused
from .key_door_guard import KeyDoorGuard
from .peer_guard import PeerGuard
from . import movedaway as MA
from . import moving as MV
from . import peers as PR
from . import vmhosts as VM
from . import farterm as FT
from . import ttyd as TY
from . import vmtty as VT
from .front import Front, RefusedWrites
from .peer_guard import is_peer
from .prefix_header import PrefixHeader, chat_root_prefix
from .screenrole import ScreenOnly
from . import lanenames as LNM
from . import lanes as LN
from . import lanestate as LS
from . import itemref as IR
from . import mockup as MK
from . import oplog as OL
from . import outbox as OB
from . import outboxcore as OBC
from . import sendcore as SND
from .vouchloop import vouch_loop
from .activity import answering_loop
from . import pageversion as PV
from . import search as SRC
from . import retired as RT
from . import sessionref as SR
from . import scopes as SC
from . import spend as SPD
from . import sentimages as SI
from . import sessions as S
from . import spawn as SP
from . import tz as TZ
from . import tmuxio as T
from . import webpush as WP
from . import transcript as TR
from . import usage as USG
from . import machinepeers as MP
from . import usagelimits as UL
from . import viewsmoving as VMV
from .config import AVATAR_TYPES, SCREEN_ROLE, SHELL_SESSION, Settings, _stackshot_get_cmd, board_origins, board_url, brand_suffix, card_on, chat_session, help_session, log_dir, on_stackshot, owner_name, prefix_or, sala_setting
from .appconst import PAGE_CSP
from .appconst import (
    GRACEFUL_SHUTDOWN_S,
    KEEP_ALIVE_S,
    IMAGE_HEADERS,
    IMAGE_TYPES,
    NAME_MAX,
    PREFS_MAX_BYTES,
    SEARCH_DEFAULT_HOURS,
    UPLOAD_DIR_RE,
    UPLOAD_MAX_AGE_DAYS,
    UPLOAD_PARTIAL,
    UPLOAD_PARTIAL_MAX_AGE_S,
    UPLOAD_RE,
)
from .apphelpers import (
    _bound_path,
    _cross_origin,
    _err,
    _read_prefs,
    _systemd_listen_fd,
    _write_prefs,
    clean_name,
    display_name,
    link_compat_sockets,
    ui_lang,
    log,
    valid_file_ref,
)

STATIC = Path(__file__).parent / "static"
SEARCH_PARALLEL = 2           # transcript searches that may run at once (each reads a lot; a third is refused with a sentence)
SEND_NOW_WINDOW = 5.0  # seconds: a send-now for a pane inside this of the last press there (another page's) is refused
OUTBOX_TICK = 1.5             # seconds between two looks of the outbox's sender at the messages it holds (a new message wakes it at once)
OUTBOX_GAP = 0.4              # seconds after a message went in before the next is tried (the pane clears its box)
TAKE_BACK_WAIT = 8.0          # seconds the take-back waits for the transcript and the input box to show the Up took the queue (the answer is a busy after it)
TAKE_BACK_LINE_WAIT = 12.0    # seconds a take-back waits, before its Up, for the transcript line of a message just typed (then busy; mostly ~2.5 s, seen up to 10.4)
TAKE_BACK_LINE_POLL = 0.5     # seconds between two looks for it
LINE_PATIENCE = 120.0         # seconds a typed message with no line holds a take-back; past it none is expected (a command the CLI runs at once writes none)
PULLED_BACK = "the message was pulled back into the terminal's input line and not sent; check the terminal"
OUTBOX_GIVE_UP = 30 * 60      # a held message whose session is not listed, or whose pane is not found, is failed (its text kept) after this long
OUTBOX_LOST_AFTER = 40.0      # seconds idle before a queued message no transcript line shows is failed, text kept
STOP_WAIT = 1.0               # seconds between Stop's Escape and its Ctrl-C (sent only if the command still runs)


def _git_commit(start: Path | None = None) -> str:
    """The short commit of the checkout this process was started from ("" outside one). Read once at start: it names
    the Python code running, which only a restart changes. git finds the checkout itself, walking up from the package's
    directory (`git -C`): sala-web is web/ of the salamander repo (Wed Oct 14th 2026), whose .git is above web/, so a
    look for web/.git (what this did when web/ was a repository of its own) would find nothing there."""
    try:
        out = subprocess.run(["git", "-C", str(start or Path(__file__).resolve().parent), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


SALA_VERSION_TIMEOUT = 5.0   # seconds `<sala> --version` may take


def _read_sala_version(cmd: list[str]) -> str:
    """What `<sala> --version` prints, its first line trimmed to 40 characters; "" when the command is missing, fails, times out or prints
    nothing. The output is decoded with replacement, so no output makes it raise. The command runs in a process group of its own, which a
    timeout kills whole: a child that inherited the pipe cannot hold the read past the timeout."""
    try:
        proc = subprocess.Popen([*cmd, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except (OSError, ValueError):
        return ""
    try:
        out, _ = proc.communicate(timeout=SALA_VERSION_TIMEOUT)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return ""
    if proc.returncode != 0:
        return ""
    lines = out.decode("utf-8", "replace").strip().splitlines()
    return " ".join(lines[0].split())[:40] if lines else ""


class SalaVersion:
    """The version line of the page (api/config `salaVersion`). The command runs once, at the first read after the server starts (the page's first
    load; a server that is never asked never runs it), and again in the background when a read finds the last one older than `every`
    seconds. A read after the first never waits for the command and never starts it twice at once."""

    def __init__(self, cmd: list[str], every: float = 600.0, clock=time.monotonic, read=_read_sala_version, spawn=None):
        self._cmd, self._every, self._clock, self._read = cmd, every, clock, read
        self._spawn = spawn or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self._lock = threading.Lock()
        self._busy = False
        self._text = ""
        self._at: float | None = None

    def _attempt(self) -> str:
        """One reading; a reading that raises counts as an empty one, so a failure waits `every` seconds like any other result."""
        try:
            return self._read(self._cmd)
        except Exception:
            return ""

    def _refresh(self) -> None:
        text = self._attempt()
        with self._lock:
            self._busy = False
            self._text, self._at = text, self._clock()

    def get(self) -> str:
        with self._lock:
            if self._at is None:   # the first read: inline, under the lock, so that two first requests run the command once
                self._text, self._at = self._attempt(), self._clock()
                return self._text
            due = not self._busy and self._clock() - self._at >= self._every
            if due:
                self._busy = True
        if due:
            self._spawn(self._refresh)
        return self._text



class RevalidatedStatic(StaticFiles):
    """Static files that the browser re-checks on every load (a cheap 304 by ETag), so a deploy shows at the next
    reload instead of after the browser's heuristic cache expires. A script, style sheet, font or icon asked for by a version of what it
    holds now is kept without re-checking: a change to it gives it another address (pageversion.py)."""

    async def get_response(self, path: str, scope) -> Response:
        resp = await super().get_response(path, scope)
        asked = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("v", [""])[0]
        kept = resp.status_code in (200, 304) and PV.current(Path(self.directory), path, asked)
        if kept and MF.applies(path):   # what a served page asks for goes minified (minify.py)
            resp = await run_in_threadpool(MF.MINIFIED.response, Path(self.lookup_path(path)[0]), Headers(scope=scope)) or resp
        resp.headers["Cache-Control"] = "private, max-age=31536000, immutable" if kept else "no-cache"
        return resp


FACE_INLINE_MAX = 256 * 1024   # the served page carries the chat session's picture up to this size (an uploaded one is a 512 px JPEG, under 256 KB, so only a large hand-placed file is left to api/config)


class _LoggedApp(Starlette):
    """The app with the request log around all of it, the 500 an unhandled error is answered with included."""

    def build_middleware_stack(self) -> ASGIApp:
        return request_log.RequestLog(super().build_middleware_stack())


def create_app(settings: Settings | None = None) -> Starlette:
    request_log.install()
    settings = settings or Settings()

    async def lane_configured() -> dict[str, bool | None]:
        """Whether sala's lane table says each AWS lane is set up (status other than "not set up"); {} when it cannot be read."""
        if "lanes" in settings.moving:   # no sala to ask about lanes: nothing is run here or in the two below
            return {}
        rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], LN.TIMEOUT)
        if rc != 0:
            return {}
        rows = LN.parse_table(out)
        return {lane: r["status"] != "not set up" for lane in SPD.LANES if (r := LN.record_of(rows, lane))}

    async def lane_table() -> list[dict]:
        """sala's lane table rows (`sala lane --json`), [] when it cannot be read: the Usage analysis tab's billed-or-flat flag per lane."""
        if "lanes" in settings.moving:
            return []
        rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], LN.TIMEOUT)
        return LN.parse_table(out) if rc == 0 else []

    async def run_lane_names() -> str | None:
        """`sala lane names --json`: its output, None when sala did not print it (no such command yet, a failure, a timeout)."""
        if "lanes" in settings.moving:
            return None
        try:
            rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "names", "--json"], LNM.TIMEOUT)
        except (OSError, TimeoutError):
            return None
        return out if rc == 0 else None

    def weekly_reset() -> float | None:
        """The week the lane cards count by: the subscription lane's weekly reset (the ultra card's), else the last one the Usage count used."""
        sub1 = next((a for a in st.quota.saved(dormant_lanes()) if LS.norm(a.get("lane")) == "subscription-1"), None)
        r = USG.reset_epoch(USG.weekly_limit(sub1))
        return r if r is not None else st.usage.anchor()

    def feed_sources() -> list:
        """The boards the feeds read: this machine's own, then every one of the boards file (itemref.py), asked again at each refresh so a board added to the file is read."""
        return B.sources(settings.home_board or "board", settings.stackshot_token, settings.stackshot_url, settings.stackshot_web, IR.other_boards())

    # every cache, lock, event and per-session dict the handlers share (appstate.py); the patched module constants come in from here
    st = AppState(settings, commit=_git_commit(), sala_version=SalaVersion(SP.resolve_cmd(settings.sala_cmd)), search_parallel=SEARCH_PARALLEL,
                  lane_configured=lane_configured, lane_table=lane_table, run_lane_names=run_lane_names, feed_sources=feed_sources,
                  dormant_lanes=lambda: dormant_lanes(), weekly_reset=lambda: weekly_reset())

    def spawn_lanes() -> list[str]:
        """The lanes the form offers: the spawn lanes without the dormant ones (a dormant lane is refused by sala too)."""
        d = dormant_lanes()
        return [lane for lane in S.SPAWN_LANES if lane not in d]

    def page_versions() -> tuple[str, str]:
        # (page, styles): hashes of the content of static/'s files, the style sheets apart (pageversion.py). Neither the files'
        # times nor the commit are in them: a restart that changes nothing the browser loads leaves both as they were
        return PV.versions(STATIC)

    def build_version() -> str:
        # what an open page compares with the version it loaded: only a change to the page itself (a script, a shell, a
        # vendor file, an icon) differs; a style-only change is applied in place by the page (styles_version) and a
        # server-only change shows nothing
        return page_versions()[0]

    def styles_version() -> str:
        return page_versions()[1]

    async def _chat_doc(name: str) -> dict:
        rows = await run_in_threadpool(_live_and_sleeping)
        sess = SR.pick(rows, name)
        name = sess.name if sess else name      # the page reads the session's own name, whether the setting holds its name or its id
        lang = await run_in_threadpool(ui_lang, st.prefs_path)   # the texts of the board's items are asked for in the UI language (stackshot's `locale`), never translated here
        board_doc = await st.board.get([x.name for x in rows], lang)
        your_move = st.your_move_cache.items(lang)   # the strip's list: stackshot's whole Your move read, None -> the board feed
        group = st.your_move_cache.group()       # stackshot's own name for the group ({"en", "ko"}), None -> the page's own words
        statuses = st.your_move_cache.statuses(lang)   # read here, not in the thread below: a list that has fallen due starts its refresh on the event loop
        way, lost = st.outbox.line_states(OB.key_of(sess) if sess else name)

        def read() -> dict:
            doc = CP.assemble(
                name=name, display=PF.chat_name(settings.sala_state_dir / "sessions.json"), owner=owner_name(), sess=sess,
                projects_dir=settings.projects_dir, zone=TZ.zone(), now_ms=int(time.time() * 1000), board_doc=board_doc,
                cache=st.chat_cache, your_move=your_move, group=group, rendered_dir=settings.sala_state_dir,
                not_reached=B.not_reached(board_doc, {"boards": statuses}),
                unseen=st.read_state.unseen_ids(sess.name, sess.agent_id) if sess else None)
            got = _matters(name, sess, board_doc, doc.get("motion", []), way, lost, lang)
            return {**doc, "matters": got} if got else doc

        return await run_in_threadpool(read)

    def _matters(name: str, sess, board_doc: dict, panel: list[dict], way: set[str], lost: set[str],
                 lang: str) -> dict | None:
        """The chat's matters (chatmatters.py), or None; a failed read is a log line and leaves the rest of the answer."""
        home = settings.home_board or "board"
        webs = {home: settings.stackshot_web, **{n: b.web for n, b in IR.other_boards().items() if n != home}}

        def read_item(item: str) -> dict | None:
            board, _, number = item.rpartition("#")
            status, body = st.item_reader.read(number, item, lang=lang)
            return CM.read_fact(body, B.item_url(webs.get(board, ""), item)) if status == 200 else None

        transcript = TR.transcript_path(settings.projects_dir, sess.cwd, sess.session_id) if sess else None
        running = sess is not None and sess.sleeping is None and sess.status in ("busy", "waiting")
        try:
            return st.matters.doc(
                root=settings.sala_state_dir, name=name, transcript=transcript, board_doc=board_doc, panel=panel,
                on_the_way=way, lost=lost, running=running, boards=webs, home=home, read_item=read_item,
                now_ms=int(time.time() * 1000), zone=TZ.zone())
        except Exception as e:      # the class only: the chat's other data does not wait on this
            log.warning("chat matters not read: %s", type(e).__name__)
            return None


    def face_address(name: str, at: int) -> str:
        return f"api/avatar/{name}?v={at}"

    def _chat_face() -> str:
        """The chat session's picture, where it has one, carried whole in the served page: the first frame that draws its face has the pixels, with no
        request to wait for (v3-names.js). `data-at` is the address api/config names for the same state. Over FACE_INLINE_MAX bytes it is left to api/config."""
        registry = settings.sala_state_dir / "sessions.json"
        label = PF.chat_of(registry)[1]
        got = PF.faces(registry).get(label) if label else None
        if not got:
            return ""
        try:
            if got[0].stat().st_size > FACE_INLINE_MAX:
                return ""
            data = base64.b64encode(got[0].read_bytes()).decode("ascii")
        except OSError:
            return ""
        return (f'<meta name="chat-face" data-session="{htmllib.escape(label)}" data-at="{htmllib.escape(face_address(label, got[1]))}" '
                f'content="data:{AVATAR_TYPES[got[0].suffix]};base64,{data}">')

    def _page(name: str, base: str = "./", ui: str = "", owner: bool = True, pages: bool = False, attrs: str = "", title: PT.Name = "", late: bool = False, admin: bool = True, title_board: str = "") -> Response:
        # the title bar's text is in the served page (paintBrand only repaints it), so a reload shows no flash of the bare name.
        suffix = brand_suffix()
        brand = "stackshot" if on_stackshot() else htmllib.escape("salamander : " + suffix if suffix else "salamander")
        page, styles = page_versions()
        lang = _read_prefs(st.prefs_path)["lang"]
        html = (PV.stamp(STATIC, PT.as_site((STATIC / name).read_text())).replace("{{build}}", page).replace("{{v}}", page).replace("{{sv}}", styles)
                .replace("{{brand}}", brand).replace("{{owner}}", htmllib.escape(owner_name()))
                .replace("{{lang}}", lang)   # the saved language is in the served page: no flash of the other
                .replace("{{base}}", base).replace("{{pages}}", " data-pages" if pages else "").replace("{{ui}}", (f' data-ui="{ui}"' if ui else "") + ("" if owner else ' data-owner="0"') + ("" if admin else ' data-admin="0"')
                + (' data-tap="1"' if owner and TAP.enabled() else "") + (f' data-title-end="{PT.STACKSHOT_END}"' if on_stackshot() else "") + attrs))   # data-tap: the chat's decision cards can be tapped (tapanswer.py), the owner's page only
        # the v3 script and style sheet are in the page's v3 blocks, which a page with no ui (the terminal's) is served without
        if ui != "v3":
            html = re.sub(r"<!--v3-->.*?<!--/v3-->\n", "", html, flags=re.S)
        # views being moved: the page is told by an attribute and loads their script; with none, neither is there
        if name == "index.html" and settings.moving:
            told = f'<html data-moving="{" ".join(sorted(settings.moving))}" '
            html = re.sub(r"<!--/?moving-->", "", html.replace("<html ", told, 1))
        else:
            html = re.sub(r"<!--moving-->.*?<!--/moving-->\n", "", html, flags=re.S)
        # the overview's Get Help chip opens the session SALA_HELP_SESSION names; with none set the chip is not in the page
        # the chip's address is the session's id, never its name (a name is not an address outside Advanced); a session the registry has no row for has none, so no chip
        help_ = help_session()
        help_id = quote(SR.id_of(settings.sala_state_dir / "sessions.json", help_), safe="") if help_ else ""
        html = (html.replace('href="s/{{help}}"', f'href="s/{help_id}"').replace("{{help}}", htmllib.escape(help_)) if help_id
                else re.sub(r"<!--help-->.*?<!--/help-->", "", html, flags=re.S))
        # static/chatboot.js, which keeps the chat session's address from showing another view while it loads, is told the session; with none set the page has no such script
        chat = chat_session()
        home = PR.chat_home(settings.sala_state_dir)   # a chat that lives in a VM is "name@host" on the page
        told = f"{home.name}@{home.peer.label}" if home else chat
        html = (html.replace("{{chatSession}}", htmllib.escape(told)) if chat
                else re.sub(r"<!--chatboot-->.*?<!--/chatboot-->\n", "", html, flags=re.S))
        # the sala logo at the left of the bar on every page but the chat (static/v3-bar.css, #v3-home) goes to the chat view; with no chat session set
        # there is no chat to go back to, so the link is not in the page (the Usage page is what a launch opens then)
        html = (html.replace("{{home}}", "chat").replace("<!--home-->", "").replace("<!--/home-->", "") if chat
                else re.sub(r"<!--home-->.*?<!--/home-->", "", html, flags=re.S))
        html = routes_pages.late_scripts(html, late, lang)
        if pages:   # the pages are at the root of the address (routes_pages.py): the links to them name those addresses
            html = routes_pages.links_at_root(html)
        # the board's address (index.html #v3-board, a link drawn at no width; the rail and the phone's tab read it) is SALA_BOARD_URL; with none set the link is not in the page
        board = board_url()
        html = (html.replace("{{boardUrl}}", htmllib.escape(board)).replace("{{boardOrigins}}", htmllib.escape(board_origins())).replace("<!--board-->", "").replace("<!--/board-->", "") if board
                else re.sub(r"<!--board-->.*?<!--/board-->", "", html, flags=re.S))
        # the chat session's display name, so the first frame that names it uses it (app.js chatLabel); last, so no placeholder inside a name is filled
        html = html.replace("{{chatName}}", htmllib.escape(PF.chat_name(settings.sala_state_dir / "sessions.json")))
        html = html.replace("{{title}}", htmllib.escape(PT.tab(STATIC, lang, title, title_board)))   # last: a name may come from the address, and no placeholder in it is filled
        if "<!--chatface-->" in html:
            html = html.replace("<!--chatface-->", _chat_face())
        if name == "index.html" and VM.chat_names():   # search.js asks other machines only on a page that says so
            html = html.replace("<head>", '<head>\n<meta name="sala-forward" content="on">', 1)
        headers = {"Cache-Control": "no-cache"}
        if name == "index.html":   # the chat page's cards are pressed: no other site may show this page in a frame of its own
            headers["Content-Security-Policy"] = "frame-ancestors 'self'" + (f"; {PAGE_CSP}" if VM.chat_names() else "")
        return HTMLResponse(html, headers=headers)

    async def sessions_page(request: Request) -> Response:
        # the list is the Agents page; links and bookmarks to /sessions land on it. Relative, so
        # it resolves against whatever host and path prefix the browser used
        return routes_pages.moved(request, "agents") or RedirectResponse("./agents", status_code=302)

    async def manifest(request: Request) -> Response:
        # The web app manifest, at the root: its start_url and scope ("./") resolve against its own URL, so the app
        # is the whole site. The page links it with crossorigin="use-credentials" (the login in front of the site: without the
        # cookie the fetch gets the login redirect and the browser sees no manifest). Re-checked on every load, like
        # the static files, so a change shows at the next reload.
        if not on_stackshot():
            return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json",
                                headers={"Cache-Control": "no-cache"})
        made = json.loads((STATIC / "manifest.webmanifest").read_text())
        made.update(PT.STACKSHOT_APP)
        pfx = chat_root_prefix(request)
        if pfx:
            # the pages are at the root of the address: the app is the whole address and opens on the chat. "id" keeps the identity an installed app has (its old start_url)
            made.update(id=pfx + "/", start_url=routes_pages.root_address(""), scope="/")
        return JSONResponse(made, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})

    async def service_worker(request: Request) -> Response:
        # At the root, not under /static/: a service worker controls only what is under the path it is served
        # from. No-cache: the browser re-reads it on every check, so a changed worker takes over at the next load.
        if on_stackshot():
            return Response(PT.worker_as_site((STATIC / "sw.js").read_text()), media_type="text/javascript", headers={"Cache-Control": "no-cache"})
        return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    async def mockup_page(request: Request) -> Response:
        # The old address of a design page: a redirect to the canvas on the board, a 404 for anything else. EVERY answer here (a 302, a 404, a 405)
        # carries the headers of mockup.py. The sign-in is the proxy's, as for every route. "n" is the number as written in the address.
        if request.method not in ("GET", "HEAD"):
            return Response("method not allowed", status_code=405, media_type="text/plain",
                            headers={**MK.HEADERS, "Allow": "GET, HEAD"})
        raw = request.path_params.get("n", "")
        # Forwarding to the board, off unless SALA_CANVAS_FORWARD is on. Here, after the proxy's sign-in like every answer of this
        # route, and only for GET/HEAD (the 405 above is first). The target is mockup.forward_target's: the configured base and the integer, nothing else.
        if MK.forward_on(await run_in_threadpool(sala_setting, "SALA_CANVAS_FORWARD")):
            url, why = MK.forward_target(raw, await run_in_threadpool(sala_setting, "SALA_CANVAS_FORWARD_URL"), IR.other_boards())
            if why:
                log.warning("canvas forward is on but not used: %s", why)
            if url:
                return Response(status_code=302, headers={**MK.HEADERS, "Location": url})
        return Response("no such Canvas", status_code=404, media_type="text/plain", headers=MK.HEADERS)

    async def op_log_page(request: Request) -> Response:
        # The log of one `sala op` operation (oplog.py), linked from the operation's Slack post. EVERY answer here (a log, a 404, a 405) carries
        # the headers of oplog.py. Read-only; the sign-in is the proxy's, as for every route. "id" is the id as written in the address.
        if request.method not in ("GET", "HEAD"):
            return Response("method not allowed", status_code=405, media_type="text/plain",
                            headers={**OL.HEADERS, "Allow": "GET, HEAD"})
        raw = request.path_params.get("id", "")
        # the folder is resolved inside the worker too: reading sala's config is a file read, never on the event loop
        text = await run_in_threadpool(lambda: OL.read_log(settings.log_dir or log_dir(), raw))
        if text is None and "oplog" in settings.moving:   # the log is still where the operation ran
            return PlainTextResponse(await run_in_threadpool(VMV.sentence, st.prefs_path), headers=OL.HEADERS)
        if text is None:
            return Response("no such log", status_code=404, media_type="text/plain", headers=OL.HEADERS)
        return PlainTextResponse(text, headers=OL.HEADERS)   # text/plain; charset=utf-8

    class OpLogApp:
        # An object, not the function: Starlette gives a Route whose endpoint is a function the methods ["GET"] when none are named (and 405s
        # every other verb itself, without our headers), but a Route whose endpoint is any other ASGI app takes every method, however unusual.
        def __init__(self) -> None:
            self.app = request_response(op_log_page)

        async def __call__(self, scope, receive, send) -> None:
            await self.app(scope, receive, send)

    op_log_app = OpLogApp()

    owners: OW.Owner     # made below, with the sign-in's other parts

    async def config_doc() -> dict:
        # shellSession and host name the Shell drawer (sala's SALA_SHELL_SESSION and this machine); timezone (SALA_TZ, "" = the
        # viewer's own zone), tzLabel and tzOffsetMin say which zone every time shown is in (tz.py); brand is the suffix of the
        # title bar's "salamander" (SALA_BRAND_SUFFIX, "" = none), scopes and defaultScope the project scopes (scopes.py)
        # salaVersion: `sala --version` (one line, at most 40 characters), run once and again every 10 minutes, never per request; no key when there is none
        # loginCard, usageCard: false = that card is off here and the page never asks for it (logincard.js, usagecard.js)
        # chatName: the name the chat session's entry shows (profile.chat_name; one line of at most 40 characters); the page names the sender with it. No key when none is set
        # avatars: the sessions with a picture of their own (config.avatars, and the profile sheet's, profile.faces), each at the address of its file's present state; no key when none has
        faces = {n: face_address(n, at) for n, (_, at) in (await run_in_threadpool(PF.faces, settings.sala_state_dir / "sessions.json")).items()}
        page, styles = page_versions()
        version = await run_in_threadpool(st.sala_version.get)   # the very first read runs the command
        linked = await run_in_threadpool(SL.page_config)         # a linked machine's terminals: for_reader, below
        return {"terminalUrl": (prefix_or(settings.path_prefix) + "/tty/?arg=") if settings.terminal_url == settings.path_prefix + "/tty/?arg=" else settings.terminal_url, "version": page, "styles": styles, "commit": st.commit,
                "shellSession": SHELL_SESSION, "host": socket.gethostname().split(".")[0], "brand": brand_suffix(),
                "scopes": SC.names(), "defaultScope": SC.default(), **TZ.info(),
                "loginCard": card_on("SALA_LOGIN_CARD"), "usageCard": card_on("SALA_USAGE_CARD"), **({"salaVersion": version} if version else {}),
                **({"chatName": shown} if (shown := PF.chat_name(settings.sala_state_dir / "sessions.json")) else {}), **({"avatars": faces} if faces else {}),
                **linked, **({"noLocalShell": True} if await run_in_threadpool(SL.no_local_shell, settings) else {})}

    async def page_version(request: Request) -> Response:
        # the versions of the files THIS server draws the page from: an open page compares them with what it loaded (a SCREEN route, sides.py)
        page, styles = page_versions()
        return JSONResponse({"version": page, "styles": styles}, headers={"Cache-Control": "no-store"})

    async def config(request: Request) -> Response:
        doc = await run_in_threadpool(SL.for_reader, await config_doc(), owners, request)
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    async def avatar(request: Request) -> Response:
        got = (await run_in_threadpool(PF.faces, settings.sala_state_dir / "sessions.json")).get(request.path_params["name"])   # only a file the folders list: the name is never a path
        if not got:
            return _err(404, "no avatar")
        try:
            data = await run_in_threadpool(got[0].read_bytes)
        except OSError:
            return _err(404, "no avatar")
        # the address names the file's state (`?v=`), so the browser keeps it
        return Response(data, media_type=AVATAR_TYPES[got[0].suffix], headers={"Cache-Control": "private, max-age=31536000, immutable", **IMAGE_HEADERS})

    def _live_and_sleeping() -> list[S.Session]:
        """The live sessions, then the sleeping ones (sala ended their claude on purpose and kept their pane: pid 0, status "sleeping"): every list a person
        reads shows both, and only the live ones have a process to open, read or send to."""
        live = S.read_live_sessions(settings)
        # each carries its registry id: what a list is kept under (outbox.key_of)
        return live + S.read_sleeping_sessions(settings, live)

    def dormant_lanes() -> dict[str, dict]:
        """The lanes sala's record says are dormant (lanestate.py; read at each request, a small file): their card is one
        line, they are asked nothing, and the New session form does not offer them."""
        return LS.dormant(settings.sala_state_dir / "lane-state.tsv")

    async def get_search(request: Request) -> Response:
        response = await search_here(request)
        if is_peer(request.scope):   # the time and the route, never the query
            log.info("peer search time=%s route=GET /api/search status=%s",
                     datetime.now().astimezone().isoformat(timespec="seconds"), response.status_code)
        return response

    async def search_here(request: Request) -> Response:
        # a search of this machine's transcripts (search.py): text, a range and on/off switches in, matches (snippets) out. No
        # parameter is a path or a file name, nothing is written, and a search reads a lot, so two run at a time at most
        qp = request.query_params

        def on(name: str, default: bool) -> bool:
            v = qp.get(name)
            return default if v is None else v.lower() in ("1", "true", "on", "yes")

        try:
            words = SRC.parse_words(qp.get("q", ""))
            now = time.time()
            if "from" in qp or "to" in qp:
                since = SRC.parse_when(qp.get("from", ""), TZ.zone())
                until = SRC.parse_when(qp["to"], TZ.zone()) if "to" in qp else now
            else:
                since, until = now - float(qp.get("hours", SEARCH_DEFAULT_HOURS)) * 3600, now
            if not (0 < since < until < 4e9) or until - since > SRC.MAX_RANGE_S:
                raise SRC.SearchError("That time range is not one a search can use (the start before the end, at most a year).")
        except SRC.SearchError as e:
            return _err(400, str(e))
        except ValueError:
            return _err(400, "That time range is not one a search can use.")
        params = SRC.Params(
            words=words, since=since, until=until,
            agents={c for c in SRC.AGENT_CATS if on(c, SRC.agent_default(qp.get("scope"), c))},
            content={k for k, d in (("messages", True), ("tools", True), ("output", False), ("thinking", False)) if on(k, d)})
        archive = on("archive", False)   # the retired chats' part alone: asked for after the rest, and it takes no slot of it
        if not archive and st.search_gate.locked():
            return _err(429, "Two searches are already running; try again in a moment.")
        async with st.archive_gate if archive else st.search_gate:
            r = await st.roles.get()
            chat = chat_session()
            since_sent = CS.sends_only_since(settings.sala_state_dir, chat) if chat else None
            stop = threading.Event()

            async def watch() -> None:   # a page that left stops the archive's part, so the next one does not wait for it
                while not await request.is_disconnected():  # noqa: ASYNC110 -- a disconnect has no event to wait on
                    await asyncio.sleep(0.2)
                stop.set()

            watching = asyncio.create_task(watch()) if archive else None
            try:
                sent = None
                if chat and CS.enabled() and not archive:
                    sent = (chat, await run_in_threadpool(CV.sent_lines, settings.sala_state_dir, chat, owner_name()))
                out = await run_in_threadpool(SRC.run, params, settings.projects_dir,
                                              settings.sala_state_dir / "sessions.json", r,
                                              quiet=None if since_sent is None else (chat, since_sent),
                                              sent=sent, archive=archive, cancelled=stop.is_set)
            finally:
                if watching:
                    watching.cancel()
        out["timezone"], out["tzLabel"] = TZ.setting(), TZ.label()
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def get_lane(request: Request) -> Response:
        lane = request.path_params["lane"]
        if not LN.LANE_ID_RE.match(lane):
            return _err(400, "that is no lane id")
        doc = await lane_doc(lane)
        if doc is None:
            return _err(404, "sala's lane table has no such lane")
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    async def lane_doc(lane: str) -> dict | None:
        # a lane's details page: its record from sala's lane table (`sala lane --json`, read-only; lanes.py takes
        # every file path out of it), and its state from lane-state.tsv. A table sala cannot print is {"record": null,
        # "error"}: the page says so and still shows the rest from the answers it already has
        canonical = LS.norm(lane)
        if "lanes" in settings.moving:   # sala's lane table is not here: nothing is run, and the page says so
            return {"lane": canonical, "record": None, "state": None, "error": None}
        rows, error = None, None
        try:
            rc, out, err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], LN.TIMEOUT)
            if rc != 0:
                error = f"sala exited {rc}"
            else:
                rows = LN.parse_table(out)
        except (OSError, TimeoutError) as e:
            error = f"could not run sala: {e}"
        except ValueError as e:
            error = str(e)
        record = LN.record_of(rows, lane) if rows is not None else None
        if rows is not None and record is None:
            return None
        row = dormant_lanes().get(canonical)
        # as api/credit: with no api row in sala's record, a refusal in the shared API-credit record shows the api lane dormant
        refused = AC.refusal() if canonical == "api" and not row else None
        state = LN.state_of(record, row, refused)
        return {"lane": canonical, "record": record, "state": state, "error": error}

    def _session(request: Request) -> S.Session | None:
        try:
            pid = int(request.path_params["pid"])
        except (KeyError, ValueError):
            return None
        return S.find_session(settings, pid)

    async def _own_pane(s: S.Session) -> str | None:
        """The session's tmux pane when it is one of its own (the pane's process is the session's process or its ancestor),
        else None: the check send makes before it types anything, made before a capture or a key here too."""
        pane = s.pane_id
        if not pane:
            return None
        try:
            return pane if S.is_same_or_descendant(s.pid, await T.pane_pid(settings, pane)) else None
        except T.TmuxError:
            return None

    async def _bang_screen(pane: str, bang: dict | None = None) -> dict | None:
        """{"command", "text"} of the `!` command running in the pane, or None (tmuxio.bang_of reads the capture)."""
        try:
            captured = await T.capture(settings, pane)
        except T.TmuxError:
            return None
        return T.bang_of(captured, bang)

    def _transcript_of(sid: str) -> Path | None:
        """A picture's conversation file: in the projects folder, else its copy in the archive of retired chats (retired.py)."""
        return TR.transcript_path(settings.projects_dir, "", sid) or RT.archived(settings.sala_state_dir, sid)

    async def image(request: Request) -> Response:
        sid = request.path_params["sid"]
        uuid = request.path_params["uuid"]
        if not (TR.UUID_RE.match(sid) and TR.UUID_RE.match(uuid)):
            return _err(400, "bad id")
        path = await run_in_threadpool(_transcript_of, sid)
        if not path:
            return _err(404, "no transcript")
        got = await run_in_threadpool(TR.find_image, path, uuid, int(request.path_params["i"]),
                                      int(request.path_params["j"]))
        # the type is whatever the transcript line says: only the raster types in IMAGE_TYPES are answered
        if not got or got[0] not in IMAGE_TYPES:
            return _err(404, "no image")
        mt, data = got
        return Response(data, media_type=mt, headers={"Cache-Control": "private, max-age=86400", **IMAGE_HEADERS})

    async def file_image(request: Request) -> Response:
        sid = request.path_params["sid"]
        uuid = request.path_params["uuid"]
        if not (TR.UUID_RE.match(sid) and TR.UUID_RE.match(uuid)):
            return _err(400, "bad id")
        path = await run_in_threadpool(_transcript_of, sid)
        if not path:
            return _err(404, "no transcript")
        named = await run_in_threadpool(TR.find_sent_file, path, uuid, request.path_params["i"], request.path_params["k"])
        got = named and await run_in_threadpool(SI.read_sent_image, named[0], named[1], settings.image_roots,
                                                settings.max_sent_image_bytes)
        if not got:
            return _err(404, "no image")
        mt, data = got
        return Response(data, media_type=mt, headers={"Cache-Control": "private, max-age=300", **IMAGE_HEADERS})

    def stored_md_image(seq: int, n: int) -> tuple[str, str] | None:
        """(the path as written, no working directory) of a picture a stored reply of the chat session names
        (chatview.stored_image). The session is the configured one, never named by the request."""
        chat = chat_session()
        if not chat:
            return None
        sess = SR.pick(_live_and_sleeping(), chat)
        ref = CV.stored_image(settings.sala_state_dir, sess.name if sess else chat, seq, n, owner_name())
        return (ref, "") if ref else None

    async def md_image(request: Request) -> Response:
        """An image a reply names in its markdown (![caption](/abs/path.png)): served only for the n-th local image of that
        assistant text block, or, with CV.STORE_ID as both ids, of the chat's stored reply numbered i; with the same
        rules as a sent file either way. A refusal says why (the page shows it in place of the image)."""
        sid = request.path_params["sid"]
        uuid = request.path_params["uuid"]
        if not (TR.UUID_RE.match(sid) and TR.UUID_RE.match(uuid)):
            return _err(400, "bad id")
        i, n = request.path_params["i"], request.path_params["n"]
        if sid == uuid == CV.STORE_ID:
            named = await run_in_threadpool(stored_md_image, i, n)
        else:
            path = await run_in_threadpool(_transcript_of, sid)
            if not path:
                return _err(404, "no transcript")
            named = await run_in_threadpool(TR.find_md_image, path, uuid, i, n)
        if not named:
            return _err(404, "the reply does not name this image", code="imgNotNamed")
        got = await run_in_threadpool(SI.check_image, named[0], named[1], settings.image_roots, settings.max_sent_image_bytes)
        if isinstance(got, str):
            return _err(404, got, code=SI.WHY_CODES.get(got))
        mt, data = got
        return Response(data, media_type=mt, headers={"Cache-Control": "private, max-age=300", **IMAGE_HEADERS})

    def upload_path(ref: str) -> Path | None:
        """The stored file a reference from the page names, or None: an image's flat name or a file's "<hex>/<name>",
        validated strictly, and its resolved path must lie inside uploads_dir."""
        if not (UPLOAD_RE.match(ref) or valid_file_ref(ref)):
            return None
        root = settings.uploads_dir
        p = root / ref
        return p if p.resolve().is_relative_to(root.resolve()) else None

    _duplicate, _log_cleared, _send_locked, _answer_dialog, NOT_SUBMITTED = SND.send_core(st, settings)   # the send core (sendcore.py)

    # ── the outbox: a message sent from a page is kept here until the session has taken it ─────────────────────────────
    _session_named, _view, _readiness, _release, _track, _box_kept, _box_emptied, _pump_name, outbox_loop = OBC.outbox_core(
        st, settings, _live_and_sleeping, _own_pane, upload_path, _send_locked, NOT_SUBMITTED,
        lambda: OUTBOX_TICK, lambda: OUTBOX_GAP, lambda: OUTBOX_GIVE_UP, lambda: PULLED_BACK,
        lambda: OUTBOX_LOST_AFTER)   # the outbox core (outboxcore.py)

    async def _enqueue(name: str, s: S.Session, text: str, names: list[str], cid: str | None, line: str | None = None,
                       plain: bool = False) -> dict | None:
        rows = await run_in_threadpool(_live_and_sleeping)
        key = await run_in_threadpool(st.outbox.adopt_for, s, rows)     # the list is the session's by its id; `name` is the chat store's key
        e, created = st.outbox.add(key, text, names, cid, line, plain)
        if created:
            st.outbox_kick.set()
            await _pump_name(key, s)   # try it now: the answer says where the message is
        return _view(key, e["id"])

    async def post_read(request: Request) -> Response:
        """The owner opened a session: its read marker moves up to its latest reply (unread.py). The server takes the time from
        the transcript, so a page cannot mark a reply it was not shown."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "read takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 4096:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str) or not name:
            return _err(400, 'body must be {"name": "<session name>"}')
        live = await run_in_threadpool(S.read_live_sessions, settings)
        found = next((x for x in live if x.name == name), None)
        if found is None:      # a client that only knows an old name: the session that is the only one to have had it (the chat store's rule)
            row = await run_in_threadpool(CS._writer_row, settings.sala_state_dir, name)
            found = next((x for x in live if row and x.agent_id == row.get("id")), None)
        if found is None:
            return _err(404, "no live session with that name")
        # a Slack agent is read in Slack and has no read-marker row (unread.py): opening it moves nothing and writes nothing.
        # Its surface comes from the registry row or the roles entry, the two places the session list reads it from
        role = S.role_entry(found, await st.roles.get())
        if found.surface == "slack" or role.get("surface") == "slack":
            return JSONResponse({"ok": True, "name": found.name, "moved": False}, headers={"Cache-Control": "no-store"})
        moved = await run_in_threadpool(st.read_state.mark_read, found.name, found.cwd, found.session_id, None, found.agent_id)
        return JSONResponse({"ok": True, "name": found.name, "moved": moved}, headers={"Cache-Control": "no-store"})

    # The form's project step (projpick.py): a scope, a project in it, and on Create the project made or listed
    # again and the agent added to it before the spawn above. Every value is checked here against the shapes stackshot
    # checks (a bad one is a 400 and no request), with the same origin and content-type guards as the spawn; the calls are
    # HTTP with a JSON body, so there is no shell. stackshot's own refusals pass on in plain words (`error`) with a `code`
    # the page words its answer by. Nothing typed is logged; the token and the address never leave projpick.py.
    async def read_json_post(request: Request) -> object:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "this takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 16 * 1024:
                return _err(413, "body too large")
        try:
            return json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")

    def prune_uploads() -> None:
        cutoff = time.time() - UPLOAD_MAX_AGE_DAYS * 86400
        if settings.uploads_dir.is_dir():
            now = time.time()
            for p in settings.uploads_dir.iterdir():
                try:
                    if UPLOAD_RE.match(p.name) and p.stat().st_mtime < cutoff:
                        p.unlink()
                    elif UPLOAD_DIR_RE.match(p.name) and p.is_dir() and not p.is_symlink():
                        # a file's folder: gone after 30 days, a half-written one (still holding its temporary file) after one
                        age = now - p.stat().st_mtime
                        if age > UPLOAD_MAX_AGE_DAYS * 86400 or (age > UPLOAD_PARTIAL_MAX_AGE_S and (p / UPLOAD_PARTIAL).exists()):
                            shutil.rmtree(p, ignore_errors=True)
                except OSError:
                    pass
        routes_callrecord.prune_partials(settings)
        SP.prune_mandates(settings.mandates_dir, UPLOAD_MAX_AGE_DAYS)  # a spawned session read its mandate long ago


    static_app = RevalidatedStatic(directory=STATIC)
    app_signin = AS.AppSignin()
    signin_gate = SIG.SignInGate()        # on where a board server is named: its answer decides who may use this server
    account = ACC.Account(
        settings.state_dir, own_check=lambda: signin_gate.on() or SG.required(),
        app_email=lambda header: app_google.email_of_cookie(AG.cookie_value(header)) if app_google.on else None)
    app_google = AG.AppGoogle(record=lambda email: account._record(email, "app-google"), gate=signin_gate)

    emergency_button: EB.Button           # made below, before the first request

    def account_of(request: Request) -> dict:
        """account.py's answer for THIS request. Blocking."""
        return account.answer(request.headers.get("cookie"), request.headers.get("user-agent"),
                              owner_email=lambda: emergency_button.own_address(request))

    async def api_account(request: Request) -> Response:
        # the signed-in account of THIS request, asked of the sign-in proxy (account.py): {"email": addr | null, "source": whether a source is set}, plus the two
        # paths the menu's rows go to when there are rows. Read-only, no-store; a source that fails is a null email, never an error.
        doc = await run_in_threadpool(account_of, request)
        if not doc.get("email") and OW.proxy_key_matches(request.headers):
            # no cookie of ours: the board's relay sends the owner's address in the identity header with the proxy key
            # (owner.py checks both). A browser there holds the board's sign-in, not one of sala's, so it gets no
            # sign-out and no switch link. The Android app's own session is at the board's app address, which passes
            # sign-out through at its root (never under the page's prefix); the app watches for that exact path and
            # signs itself out
            ident = await run_in_threadpool(owners.email_of, request)   # only after the key matched: with no key set the header is anyone's to send
            if ident:
                doc = {"email": ident, "source": True}
                if CK.is_app(request.headers.get("user-agent")):
                    doc["signOut"] = doc["switch"] = ACC.APP_SIGN_OUT
        if doc.get("email"):
            doc["name"] = display_name(await run_in_threadpool(_read_prefs, st.prefs_path), doc["email"])   # the header's name: the saved one, else the address before the @
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    async def tty_auth(request: Request) -> Response:
        # A member's proxy asks this before every request (contrib/member/Caddyfile). The ttyd behind it is this
        # machine's shell; a screen server's proxy passes the terminal on to the sessions' machine instead.
        if (settings.role != SCREEN_ROLE and await run_in_threadpool(SL.no_local_shell, settings)
                and SL.may_reach_terminal(request.headers.getlist("x-forwarded-uri"))):
            return _err(403, "this server has no shell of its own", code="noShell")
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    async def put_account_name(request: Request) -> Response:
        # the display name of the signed-in account of THIS request, saved in the prefs under its address ("" takes the saved name away, the default shows again).
        # The address is the proxy's answer for the request's own cookie, never a field of the body: nobody sets another account's name
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "the name takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 4096:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        name = clean_name(body.get("name")) if isinstance(body, dict) and set(body) == {"name"} else None
        if name is None:
            return _err(400, f'body must be {{"name": text}}, one line of at most {NAME_MAX} characters')
        email = (await run_in_threadpool(account_of, request)).get("email")
        if not email and OW.proxy_key_matches(request.headers):
            email = await run_in_threadpool(owners.email_of, request)   # the board's relay: the owner's address with the proxy key, as in api_account
        if not email:
            refusal_log.refused(refusal_log.NO_IDENTITY, "/api/account/name")
            return _err(403, "not signed in")
        async with st.prefs_lock:
            prefs = await run_in_threadpool(_read_prefs, st.prefs_path)
            names = dict(prefs.get("displayNames") or {})
            if name:
                names[email.lower()] = name
            else:
                names.pop(email.lower(), None)
            prefs["displayNames"] = names
            if len(json.dumps(prefs, ensure_ascii=False).encode()) > PREFS_MAX_BYTES:
                return _err(413, "prefs too large")
            try:
                await run_in_threadpool(_write_prefs, st.prefs_path, prefs)
            except OSError as e:
                return _err(500, f"could not save the name: {e.strerror or e}")
        return JSONResponse({"ok": True, "name": display_name(prefs, email)}, headers={"Cache-Control": "no-store"})

    emergency_links = EM.Store()      # `sala sign-in-link`: the way in that needs no board server (routes_emergency.py)
    emergency_button = EB.Button(emergency_links, signin_gate, account, signin=OS.OwnerSignin(app_google))     # the way in with only a phone, while the board server does not answer
    signin_gate.on_answer = emergency_button.answered
    owners = OW.Owner(account, app_google, emergency=emergency_links.signed_in, gate=signin_gate, button=emergency_button.session)

    def owned(handler):
        """The owner's routes (owner.py): a request that is not the owner's gets 403 "owner only" and the handler does not run."""
        async def view(request: Request) -> Response:
            # a peer is here only for a route of peer_guard's lists, its owner checked there
            if not is_peer(request.scope) and not await run_in_threadpool(owners.is_owner, request):
                refusal_log.refused(refusal_log.NOT_OWNER, refusal_log.route_of(request.scope["path"]))
                return OW.refusal()
            return await handler(request)
        return view

    notifier = NF.Notifier(settings, WP.Store(settings.state_dir), NF.Presence(), step_of=st.item_reader.owner_step,
                           opened_upto=st.read_state.opened_upto, may=signin_gate.may_notify)   # Web Push (notify.py)

    def _on_sign_out(request: Request) -> None:
        """A sign-out ends the request's emergency session; the app's, by an identified owner, removes the app's notifications too (a request with no identity
        removes none, and a browser's sign-out leaves them). Web terminals (ttyd's connections outlive the cookie) end only for this site's own page: it is a plain GET that any site's link can send."""
        here = request.headers.get("sec-fetch-site") == "same-origin"
        emergency_button.sign_out(request.headers.get("cookie"), close=here)
        emergency_button.tick()      # an emergency session ended: its web terminals too
        email = owners.email_of(request)
        if email is None:
            log.info("sign-out: no identity came with it; no sign-in of an account ended")
            return
        owner = owners.is_owner(request)
        if owner or (owners.gated() and signin_gate.admitted(email)):       # the second: the board server gives no answer now
            if here:
                signin_gate.close_terminals("sign-out")
            else:
                log.warning("sign-out: not by this site's own page; web terminals left open")
        elif owners.gated():
            log.info("sign-out: not an account this server has admitted; web terminals left open")
        if ACC.proxy_target(request.query_params.get("to")):
            return                # a browser's sign-out: the phone app is still signed in
        if owners.gated():        # its own subscriptions only, so a refused account's sign-out ends no one else's
            who = email
        elif owner:
            who = None
        else:
            return
        if gone := notifier.store.remove_device("app", who):
            log.info("push: app subscription dropped on sign-out: count=%d", gone)

    def own_ids() -> set[str]:   # every session this machine knows, asleep too: another machine may claim none of them
        live = S.read_live_sessions(settings)
        return {x for s in [*live, *S.read_sleeping_sessions(settings, live)] for x in (s.session_id, s.agent_id) if x}

    def moved_ids(label: str) -> set[str]:   # ids of this machine's that the VM `label` may claim: never one awake here
        names = VM.released().get(label) or set()
        home = PR.chat_home(settings.sala_state_dir)
        home = home if home is not None and home.peer.label == label else None
        chat = home.refs if home is not None else frozenset()
        live = S.read_live_sessions(settings)
        # asleep here and gone to `label`: released to it, the chat session, or one the move mark here names it for
        asleep = {x for s in S.read_sleeping_sessions(settings, live)
                  if s.name.lower() in names or MV.vm_of(settings.sleep_dir, s.session_id) == label
                  or (home is not None and home.holds(s))
                  for x in (s.session_id, s.agent_id) if x}
        awake = {x for s in live for x in (s.session_id, s.agent_id) if x}
        return (set(chat) | asleep) - awake

    def awake_ids() -> set[str]:
        return {x for s in S.read_live_sessions(settings) for x in (s.session_id, s.agent_id) if x}

    collector = PR.Collector(own_ids, moved_ids, lambda: MA.gone(settings), awake_ids)

    async def address_rows(request: Request) -> list[tuple[str, dict]] | None:
        if is_peer(request.scope) or not await run_in_threadpool(PR.may_see, owners, request):
            return None
        return await collector.address_rows()

    async def remote_rows(request: Request, topic: str = "rows") -> tuple[list[dict], dict[str, str]]:
        if is_peer(request.scope) or not await run_in_threadpool(PR.may_see, owners, request):
            return [], {}
        local = await run_in_threadpool(collector.local)
        if topic == "overview":
            return collector.overview_rows(local), collector.errors()
        rows = collector.session_rows(local)
        if home := await run_in_threadpool(PR.chat_home, settings.sala_state_dir):
            for r in rows:   # the chat session, in the VM: the page's own chat (static/address.js)
                if r["host"] == home.peer.label and (SR.name_in(r["name"], home.refs) or r["sessionId"] in home.refs):
                    r["chat"] = r["chatHere"] = True
        return rows, collector.errors()

    reads = routes_reads.docs(st, settings, _live_and_sleeping, dormant_lanes, weekly_reset)   # the Overview's answers: its routes and the page's stream

    routes = [
        # the page is served at the root and at each view's path; /v3, /v3/<path>, /old and /old/<path> (addresses of before) are a 302 to the same path without the prefix
        *routes_pages.routes(settings, owners, owned, _page, st.prefs_path, st.lane_names, lambda: STATIC),   # the pages: the root and each view, the /v3 and /old redirects (addresses of before), /chat, the terminal (routes_pages.py)
        *routes_chat.routes(st, settings, _live_and_sleeping, _chat_doc, _enqueue),   # the chat entry, thread and rendered report (routes_chat.py)
        *AG.routes(app_google, _on_sign_out),   # the app's native Google sign-in (appgoogle.py): nonce and google are open doors like pickup, verify is the gate's forward_auth target
        *RE.routes(emergency_links, emergency_button),   # the emergency page (routes_emergency.py): the link's, issued from a shell only, and the button
        *AS.routes(app_signin, owners, app_google),   # the Android app's sign-in (appsignin.py); /app-signin/pickup is the one path with no sign-in in front of it
        Route("/manifest.webmanifest", manifest),
        Route("/sw.js", service_worker),
        # everything under /mockup (any method, any depth) is answered by mockup_page, so no answer of this prefix lacks the sandbox headers
        Route("/mockup/{n:path}", mockup_page, methods=MK.METHODS),
        Route("/mockup", mockup_page, methods=MK.METHODS),
        # everything under /op (any method, any depth) is answered by op_log_page, so no answer of this prefix lacks its headers
        # (an ASGI-app endpoint and no methods= list: a verb no list names, PROPFIND for one, would otherwise get Starlette's own 405, without the headers and with a wrong Allow)
        Route("/op/{id:path}", op_log_app),
        Route("/op", op_log_app),
        Route("/api/config", config),
        Route("/api/page-version", page_version),
        Route("/api/avatar/{name}", avatar),
        Route("/api/account", api_account),
        Route("/api/tty-auth", owned(tty_auth)),   # the proxy's question, before ttyd at least (docs/web-proxy.md)
        Route("/api/account/name", put_account_name, methods=["PUT"]),
        Route("/sessions", sessions_page),
        *routes_reads.routes(st, settings, owned, _live_and_sleeping, reads, remote_rows, address_rows, owners),   # the read-only JSON APIs (routes_reads.py)
        # other machines' sessions (peers.py; off unless SALA_PEERS_FILE)
        *PR.routes(collector, owners),
        *FT.routes(settings),   # a session's terminal for another machine's page (farterm.py)
        *routes_jobs.routes(st, settings, owned, owners, read_json_post),   # the recurring jobs of both machines and their on/off switch (routes_jobs.py)
        Route("/api/search", get_search),
        Route("/api/lanes/{lane}", owned(get_lane)),
        *MP.routes(settings),   # this host's machine readings, for a peer alone (machinepeers.py)
        *UL.routes(st.quota.lanes),   # this machine's readings, for a peer alone (usagelimits.py)
        *routes_item.routes(st, _live_and_sleeping, read_json_post, owned, owners.verified_address),   # the board items, v3 item and canvas, color combos (routes_item.py)
        *routes_transcript.routes(st, settings, _session, _own_pane, page_versions, still=lambda request: routes_stream.admitted(owners, request)),   # the transcript and stream routes (routes_transcript.py)
        *routes_stream.routes(st, settings, owners, notifier, _own_pane, page_versions, remote_rows=remote_rows, live_and_sleeping=_live_and_sleeping, chat_doc=_chat_doc,
                              config_doc=config_doc, session_named=_session_named,
                              reads=reads, lane_doc=lane_doc),   # the page's one stream (routes_stream.py)
        # the page's send to a session (routes_send.py)
        *routes_send.routes(st, settings.state_dir, _session, upload_path, _duplicate, _send_locked,
                            lambda: LINE_PATIENCE),
        *routes_stop.routes(st, settings, _session, _own_pane, _bang_screen, _readiness, lambda: STOP_WAIT, lambda: SEND_NOW_WINDOW),   # stop a ! command, send the waiting messages now (routes_stop.py)
        *routes_dialog.routes(st, settings, _session, _own_pane),   # the question or dialog card and its answer (routes_dialog.py)
        *routes_logincard.routes(st, settings, _session, _own_pane, owned),   # the login card: its state, the one-use link, the code (routes_logincard.py; off unless SALA_LOGIN_CARD)
        *routes_usagecard.routes(settings, _session, owned),   # the usage card: a session stopped on its usage limit, read from its transcript (routes_usagecard.py; off unless SALA_USAGE_CARD)
        *routes_outbox.routes(st, settings, upload_path, _session_named, _view, _enqueue, _readiness, _release, _track, _box_kept, _box_emptied,
                              _own_pane, _answer_dialog, _log_cleared, lambda: TAKE_BACK_WAIT, lambda: TAKE_BACK_LINE_WAIT,
                              lambda: TAKE_BACK_LINE_POLL, lambda: LINE_PATIENCE),   # the outbox: list, a message from a page, cancel and edit (routes_outbox.py)
        Route("/api/image/{sid}/{uuid}/{i:int}/{j}", image),
        Route("/api/file-image/{sid}/{uuid}/{i:int}/{k:int}", file_image),
        Route("/api/md-image/{sid}/{uuid}/{i:int}/{n:int}", md_image),
        *routes_upload.routes(settings, owned),   # the image and file upload (routes_upload.py)
        *routes_profile.routes(settings, owned, read_json_post),   # the chat session's picture and name, set on the page (routes_profile.py)
        *routes_callrecord.routes(settings, owned),   # a phone app's record of a voice call (routes_callrecord.py)
        *routes_apperror.routes(settings, owned),     # the app's page-load errors, kept and read back (routes_apperror.py)
        *routes_appupdate.routes(settings, owned),   # the Android app's update: which version is published, and its package (routes_appupdate.py)
        *routes_shell.routes(st, settings, owned),   # the Shell drawer (routes_shell.py)
        *routes_prefs.routes(st, owners),   # the saved page settings (routes_prefs.py)
        *routes_push.routes(notifier, owned, read_json_post, owners),   # notifications: the key, the subscriptions, which pages are visible (routes_push.py)
        Route("/api/read", post_read, methods=["POST"]),
        *routes_spawn.routes(st, settings, owners, owned, spawn_lanes, read_json_post),   # the New session form and the wake (routes_spawn.py)
        *routes_debug.routes(st, owned),   # the temporary debug logs (routes_debug.py)
        Mount("/static", compress.static(static_app), name="static"),
    ]

    handoff_cache: dict = {}

    def _handoff_rows() -> list[dict] | None:
        # the chat session's strip rows, read with no page open: the handoff loop's input (handoff.py). None when no chat session is set.
        # The loop posts them to the board, so only a registered session's are read.
        from . import chatcausal as CC     # here, not at the top: chatcausal builds on chatkeep, which imports the chat page
        name = chat_session()
        if not name:
            return None
        sess = SR.pick([s for s in _live_and_sleeping() if s.agent_id], name)
        return SS.rows(sess, settings.projects_dir, settings.sala_state_dir, time.time(), handoff_cache, CC._FACTS, CC._LOCK)

    screen = settings.role == SCREEN_ROLE

    @contextlib.asynccontextmanager
    async def lifespan(app):
        await run_in_threadpool(SL.warn_if_unsaid)
        if screen:   # no loop, no tmux: the sessions' server does that work
            warning = asyncio.create_task(signin_gate.warn_at_start())   # beside the start: getting a pass may take a while
            yield
            await warning
            st.shutting_down.set()
            return
        await run_in_threadpool(prune_uploads)
        await bring_up_shell(settings)
        sender = asyncio.create_task(outbox_loop())   # the outbox's sender: releases what the pages sent, in order, when a pane can take it
        # records open answers (activity.py)
        answering_task = asyncio.create_task(answering_loop(st, settings, _live_and_sleeping))
        vouch_task = asyncio.create_task(vouch_loop(st, settings))   # the said-vouch loop (vouchloop.py)
        notify_task = asyncio.create_task(NF.notify_loop(st, notifier, VP.Watch()))   # sends the notifications (notify.py); with no subscription it does nothing
        handoff_task = asyncio.create_task(HO.handoff_loop(st, settings, _handoff_rows, sala_setting, lambda: PF.chat_name(settings.sala_state_dir / "sessions.json"),
                                                           lambda project: HO.client_post(_stackshot_get_cmd(), project)))   # the move-list handoff (handoff.py)
        capture_task = asyncio.create_task(CCAP.capture_loop(st, settings))   # received information into the chat record as it arrives (chatcapture.py)
        reconcile_task = asyncio.create_task(CRC.reconcile_loop(st, settings, TZ.zone))   # fills in the last reply of a session that died before its Stop hook ran (chatreconcile.py)
        promise_task = asyncio.create_task(PW.watch_loop(st, settings, _live_and_sleeping))   # closes a promise record the chat has answered, alerts the lead about a late one (promisewatch.py)
        compact_task = asyncio.create_task(IC.watch_loop(st, settings, _live_and_sleeping, _readiness))   # compacts a named session while it is idle (idlecompact.py)
        button_task = asyncio.create_task(emergency_button.watch())   # ends the emergency button's session on time (emergency_button.py)
        gate_task = asyncio.create_task(signin_gate.watch())   # ends the web terminals of a removed account (signin_gate.py); with the gate off it does nothing
        yield
        gate_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await gate_task
        button_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await button_task
        st.shutting_down.set()
        st.outbox_kick.set()
        st.vouch_stop.set()
        st.handoff_stop.set()
        st.push_stop.set()
        notify_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await notify_task
        capture_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await capture_task
        reconcile_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reconcile_task
        promise_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await promise_task
        compact_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await compact_task
        handoff_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await handoff_task
        answering_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await answering_task
        vouch_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await vouch_task
        with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError):
            await asyncio.wait_for(sender, GRACEFUL_SHUTDOWN_S - 1)   # a message being typed is finished; else it is left typing and a restart fails it, never sends it twice

    role_gate = [Middleware(ScreenOnly)] if screen else []   # before any sign-in or handler (screenrole.py)
    # default-deny in front of every route (signin_guard.py), off unless SALA_REQUIRE_SIGNIN; the owner's routes after
    # it (access.py)
    tickets = VT.Tickets()   # the one-use tokens of a linked machine's terminal (vmtty.py)
    app = _LoggedApp(routes=routes, lifespan=lifespan, middleware=[Middleware(compress.BodyGzip), Middleware(DrainRefused), Middleware(KeyDoorGuard), Middleware(PeerGuard, routes=routes), Middleware(RefusedWrites), *role_gate, Middleware(PrefixHeader), Middleware(OldAddress, emergency_session=owners.emergency_session), Middleware(SG.SigninGuard, email_of=owners.signed_in, owners=owners), Middleware(ACS.AccessGate, routes=routes, owners=owners), Middleware(Front, routes=routes, owners=owners, collector=collector, state_dir=settings.sala_state_dir), Middleware(VT.Door, settings=settings, owners=owners, collector=collector, tickets=tickets, relays=signin_gate.relays)])
    app.state.shell_tickets = tickets
    app.state.settings = settings
    app.state.shutting_down = st.shutting_down
    app.state.build_version = build_version
    app.state.styles_version = styles_version
    app.state.quota = st.quota
    app.state.credit = st.credit
    app.state.spend = st.spend
    app.state.usage = st.usage
    app.state.board = st.board
    app.state.your_move = st.your_move_cache
    app.state.notifier = notifier
    app.state.item_reader = st.item_reader
    app.state.canvas_reader = st.canvas_reader
    app.state.schedules = st.schedules
    app.state.outbox = st.outbox
    app.state.app_signin = app_signin
    app.state.app_google = app_google
    app.state.account = account
    app.state.signin_gate = signin_gate
    app.state.emergency_button = emergency_button
    return app


SHELL_START_WAIT = 20   # seconds the start-up waits for tmux before it goes on without the Shell session


async def bring_up_shell(settings: Settings) -> None:
    """At start-up: make the Shell's tmux session (SALA_SHELL_SESSION) when a tmux server is already running, so a page that
    attaches to it without the drawer (/terminal, a bookmark, a restored tab) finds it. Best effort: a failure is printed and
    never stops the app. With no tmux server nothing is made (making the session would start a bare server ahead of sala's
    own restore); the full-size page then asks for the session itself (terminal.js, POST api/shell/open)."""
    try:
        if SL.no_local_shell(settings):
            return
        if not await asyncio.wait_for(T.server_running(settings), SHELL_START_WAIT):
            return
        await asyncio.wait_for(T.ensure_shell_session(settings), SHELL_START_WAIT)
    except Exception as e:   # best effort by design: tmux missing, a refused command, a timeout
        print(f"sala-web: could not bring up the Shell session at start: {type(e).__name__}: {e}", file=sys.stderr)


def _socket_in_use(path: Path) -> bool:
    if not path.exists():
        return False
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(1)
    try:
        s.connect(str(path))
        return True
    except OSError:
        return False
    finally:
        s.close()


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser(prog="sala-web", description=__doc__.splitlines()[0])
    ap.add_argument("--socket", help="unix socket path (default $XDG_RUNTIME_DIR/sala-web/sala-web.sock); "
                    "not used when systemd passes the socket (contrib/sala-web.socket)")
    ap.add_argument("--tmux-socket", help="tmux -L name (default: the default tmux server)")
    args = ap.parse_args()
    settings = Settings()
    if args.socket:
        settings.socket = Path(args.socket)
    if args.tmux_socket is not None:
        settings.tmux_socket_name = args.tmux_socket
    app = create_app(settings)
    # sala-web's own lines (a refused send or upload with its reason) go to stderr, which systemd keeps in the journal
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s:     sala-web: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False

    class Server(uvicorn.Server):
        def handle_exit(self, sig, frame):
            app.state.shutting_down.set()  # SSE generators return on their next tick (under a second)
            super().handle_exit(sig, frame)

    # ws_max_size: a long paste into a linked terminal is one message; the other sockets bound what they read themselves
    common = dict(log_level="info", access_log=False, ws_max_size=TY.INPUT_MAX, timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S,
                  timeout_keep_alive=KEEP_ALIVE_S)
    fd = _systemd_listen_fd()  # set only when systemd started this process; a manual run uses the socket path
    if fd is not None:
        # Socket activation (contrib/sala-web.socket): systemd owns the socket, so it outlives a restart and requests
        # that arrive meanwhile wait in the kernel backlog instead of failing.
        config = uvicorn.Config(app, fd=fd, **common)
        link_compat_sockets(settings, _bound_path(fd) or settings.socket)
    else:
        sock = settings.socket
        # Unix socket only, in a 0700 directory: no TCP port, which any local user (such as the CI runner's) could
        # reach.
        if _socket_in_use(sock):
            sys.exit(f"sala-web: something is already serving on {sock}; pass --socket <another path>")
        sock.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(sock.parent, 0o700)
        if sock.exists():
            sock.unlink()
        config = uvicorn.Config(app, uds=str(sock), **common)
        link_compat_sockets(settings, sock)   # a dangling link until uvicorn binds the socket, a moment later
    # only the service's own server ends web terminals: one run beside it (a test, a second copy) would end the same user's
    app.state.signin_gate.live = fd is not None and settings.role != SCREEN_ROLE
    Server(config).run()


if __name__ == "__main__":
    main()
