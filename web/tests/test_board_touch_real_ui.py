"""Real touch on a phone: an item of the board, opened inside the chat shell, answers a finger's tap.

The board is stackshot's own server (a source tree of stackshot, named by BOARD_TOUCH_STACKSHOT) with
made-up items; playwright drives it:

    BOARD_TOUCH_STACKSHOT=<stackshot tree> uv run --project web --with playwright==1.63.0 pytest web/tests/test_board_touch_real_ui.py -s

CI's web-shard job that is dealt this file gives it both. Without them it is skipped, except under CI, where it fails.

One origin on a loopback port, as a front server does it: /<board name>/... goes to the board server, everything else to the
shell, so the shell draws the board's home as the board's content-only fragment in its own page. Every input is
`page.touchscreen.tap` at the element's coordinates (no element.click(), no dispatched event), and each tap is checked by
its effect. Run as a script (`--serve <origin> <folder>`, under stackshot's own environment) this file is the board server.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

BOARD_NAME = "northwind"
PERSON = "ada@example.invalid"


# ------------------------------------------------------------------ the board server (stackshot's environment)
def serve_board(origin: str, tmp: str) -> None:
    """The board on a free loopback port, everything it writes under `tmp`, which the caller locks and removes."""
    tree = Path(os.environ["BOARD_TOUCH_STACKSHOT"]).resolve()
    sys.path[:0] = [str(tree / "tests"), str(tree)]
    import logging
    import socket

    import _instance

    T = Path(tmp)
    (T / "secrets").mkdir()
    (T / "secrets/identity").write_text("made-up-" + "s" * 40)
    (T / "secrets/board-token").write_text("made-up-" + "t" * 40)
    for f in (T / "secrets").iterdir():
        f.chmod(0o600)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"),
                     ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml)
        assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{origin}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{origin}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{PERSON}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml)
        assert n == 1, pat
    if re.search(r"(?m)^path_prefix = ", toml):
        toml = re.sub(r"(?m)^path_prefix = .*$", f'path_prefix = "{BOARD_NAME}"', toml)
    elif re.search(r"(?m)^\[web\]\s*$", toml):
        toml = re.sub(r"(?m)^\[web\]\s*$", f'[web]\npath_prefix = "{BOARD_NAME}"', toml, count=1)
    else:
        toml += f'\n[web]\npath_prefix = "{BOARD_NAME}"\n'
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"):
        (T / d).mkdir(parents=True)
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    for n in (1, 2, 3):
        (T / f"store/a/{n}.json").write_text(json.dumps({
            "id": str(n), "subject": f"[work] made-up question {n}", "description": "- A fixture item.\n" * 4, "status": "open",
            "updated": now - n * 3600, "state_updated": now - n * 3600, "confirmed": now - n * 3600,
            "metadata": {"project": "projects/alpha", "needs": ["decision"], "ask": f"Decide: ship part {n}? · Recommend: Approve · Stakes: low · By: no date", "next": "ada: decide",
                         "options": [{"label": "Approve", "line": "Ship it", "recommended": True}, {"label": "Decline", "line": "Wait a week", "recommended": False}]}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "status": "active"}}}))
    (T / "store/next-id").write_text("40")
    (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)

    import uvicorn
    from stackshot.audit import audit as _audit, audit_overview as _ov
    from stackshot.web import publish as _publish, runners as _runners, server, ui as _ui
    from stackshot.web.auth import signin as _signin
    from stackshot.web.tools import anchors as _anchors, route as _route

    _publish._publish = _anchors._publish = _route._publish = lambda: None
    _signin._ui_client_id = lambda: "test-client"
    _signin._auth_mode = lambda: "google"
    _audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
    _ov.card = lambda *a, **k: {"groups": [], "note": ""}
    _runners.enabled = lambda: False
    assert _ui.PREFIX == "/" + BOARD_NAME, _ui.PREFIX
    app = server.mcp.http_app()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    sock.bind(("127.0.0.1", 0))
    sock.listen(100)
    cookie = _signin._ui_sign(json.dumps({"email": PERSON, "exp": time.time() + 3600}))
    print("READY " + json.dumps({"port": sock.getsockname()[1], "cookie": [_signin._UI_COOKIE, cookie]}), flush=True)
    uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])


if __name__ == "__main__":
    assert sys.argv[1] == "--serve"
    serve_board(sys.argv[2], sys.argv[3])
    sys.exit(0)


# ------------------------------------------------------------------ the test (the shell's environment)
import fcntl
import http.client
import signal
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import OFFLINE_ARGS, chromium_binary


def unavailable(why: str) -> None:
    """A skip on a desk; a failure in CI, where a skip would read as a pass."""
    (pytest.fail if os.environ.get("CI") else pytest.skip)(why)


class Proxy:
    """One loopback origin in front of the two servers. `shell` and `board` are ports, set before the first request."""

    def __init__(self):
        outer = self
        self.shell = self.board = 0
        self.bad: list[str] = []

        class H(BaseHTTPRequestHandler):
            def _pass(self):
                path = self.path.split("?", 1)[0]
                to_board = path == "/" + BOARD_NAME or path.startswith("/" + BOARD_NAME + "/")
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
                headers = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "keep-alive", "accept-encoding")}
                conn = http.client.HTTPConnection("127.0.0.1", outer.board if to_board else outer.shell, timeout=60)
                try:
                    conn.request(self.command, self.path, body=body, headers=headers)
                    r = conn.getresponse()
                    if r.status >= 400:
                        outer.bad.append(f"{r.status} {self.command} {path}")
                    self.send_response(r.status)
                    for k, v in r.getheaders():
                        if k.lower() not in ("connection", "keep-alive", "transfer-encoding", "server", "date"):
                            self.send_header(k, v)
                    self.end_headers()
                    while chunk := r.read1(65536):
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (OSError, http.client.HTTPException):
                    pass
                finally:
                    conn.close()

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = _pass

            def log_message(self, *a):
                pass

        ThreadingHTTPServer.daemon_threads = True
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.block_on_close = False
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def world(served, monkeypatch):
    """The proxy, the board server (its own process and environment) and the shell told the board's address."""
    tree = os.environ.get("BOARD_TOUCH_STACKSHOT")
    if not tree:
        unavailable("set BOARD_TOUCH_STACKSHOT to a stackshot source tree")
    with tempfile.TemporaryDirectory(prefix="board-touch-") as tmp:
        lock = os.open(tmp, os.O_RDONLY)      # held while the test runs, so an age-based sweep of /tmp leaves the folder
        proxy = proc = None
        try:
            fcntl.flock(lock, fcntl.LOCK_SH)
            proxy = Proxy()
            proxy.shell = int(served["url"].rsplit(":", 1)[1])
            venv = Path(tmp) / "venv"
            env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(venv), BOARD_TOUCH_STACKSHOT=str(Path(tree).resolve()))
            env.pop("VIRTUAL_ENV", None)
            subprocess.run(["uv", "sync", "--quiet", "--locked", "--project", env["BOARD_TOUCH_STACKSHOT"], "--only-group", "tests"],
                           env=env, check=True, timeout=600)
            # the venv's python itself, not `uv run`: one process, stopped by its own pid
            proc = subprocess.Popen([str(venv / "bin" / "python"), __file__, "--serve", proxy.origin, tmp], env=env, stdout=subprocess.PIPE, text=True)
            watchdog = threading.Timer(120, proc.kill)
            watchdog.start()
            ready = next((line for line in proc.stdout if line.startswith("READY ")), "")
            watchdog.cancel()
            assert ready, "the board server did not start"
            info = json.loads(ready[6:])
            threading.Thread(target=lambda: [print("board:", line, end="") for line in proc.stdout], daemon=True).start()
            proxy.board = info["port"]
            monkeypatch.setenv("SALA_BOARD_URL", proxy.origin + "/" + BOARD_NAME)
            yield {"origin": proxy.origin, "cookie": info["cookie"], "proxy": proxy}
        finally:
            if proc is not None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            if proxy is not None:
                proxy.close()
            os.close(lock)


@pytest.fixture
def phone(world):
    try:
        from playwright import sync_api
    except ImportError:
        unavailable("playwright is not installed: run with --with playwright==1.63.0")
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chromium_binary(), args=OFFLINE_ARGS)      # None: playwright's own download
        try:
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            ctx.add_cookies([{"name": world["cookie"][0], "value": world["cookie"][1], "url": world["origin"]}])
            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)[:200]))
            yield page, errors
        finally:
            browser.close()


# what is at the tap point, and what above the target or above that element takes no touches
AT = """([x, y, sel]) => {
  const name = (n) => n ? n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (typeof n.className === 'string' && n.className ? '.' + n.className.trim().split(/\\s+/).join('.') : '') : null;
  const blocked = (n) => { const out = []; for (; n; n = n.parentElement) { if (n.inert) out.push(name(n) + ' inert'); if (getComputedStyle(n).pointerEvents === 'none') out.push(name(n) + ' pointer-events:none'); } return out; };
  const hit = document.elementFromPoint(x, y), target = document.querySelector(sel);
  return { point: [Math.round(x), Math.round(y)], elementFromPoint: name(hit), aboveTarget: blocked(target), aboveHit: blocked(hit) };
}"""


class Steps:
    def __init__(self, page):
        self.page, self.rows = page, []

    def tap(self, what: str, selector: str, effect: str) -> bool:
        """A finger's tap on the first `selector`; passed only when the JavaScript condition `effect` becomes true."""
        target = self.page.locator(selector).first
        try:
            target.wait_for(state="visible", timeout=8000)
            target.scroll_into_view_if_needed(timeout=3000)
            self.page.wait_for_timeout(400)      # a sheet slides in: its place is read once it rests
            assert not self.page.evaluate(effect), "the effect is true before the tap"
            box = target.bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            seen = self.page.evaluate(AT, [x, y, selector])
            self.page.touchscreen.tap(x, y)
            self.page.wait_for_function(effect, timeout=4000)
            self.rows.append((what, True, seen))
            return True
        except Exception as e:      # noqa: BLE001  — every step is reported, a failed one does not hide the next
            detail = {"error": str(e).splitlines()[0][:200]}
            try:
                box = target.bounding_box(timeout=1000)
                detail.update(self.page.evaluate(AT, [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, selector]))
            except Exception:      # noqa: BLE001
                pass
            self.rows.append((what, False, detail))
            return False

    def report(self, title: str, errors: list, bad: list) -> None:
        print(f"\n== {title}")
        for what, ok, detail in self.rows:
            print(f"{'PASS' if ok else 'FAIL'} {what}: {json.dumps(detail)}")
        print(f"page errors: {errors[:3]}\nanswers of 400 and over: {sorted(set(bad))[:8]}")
        failed = [w for w, ok, _ in self.rows if not ok]
        assert not failed, failed


SHEET_OPEN = "(() => { const s = document.getElementById('brief'); return !!s && !s.hidden && !!s.querySelector('article.bitem') })()"
SHEET_SHUT = "(() => { const s = document.getElementById('brief'); return !s || s.hidden })()"
PICKED = "!!document.querySelector('%s input[name=choice][value=Decline]:checked')"


def test_an_item_opened_in_the_chat_takes_touches(world, phone):
    page, errors = phone
    steps = Steps(page)
    page.goto(world["origin"] + "/chat", wait_until="load")
    home = "document.body.classList.contains('board-fragment') && !!document.querySelector('#board-fragment li.irow a.ir-link')"
    steps.tap("shell: the Board tab draws the board home as a fragment", "#v3-tab-board", home)
    assert page.evaluate("!document.getElementById('board-frame').getAttribute('src')"), "the home was framed, not a fragment"
    ROW = "#board-fragment li.irow a.ir-link"
    if steps.tap("list: a row opens the item", ROW, SHEET_OPEN):
        card = "#brief .acard:has(input[value=Decline])"
        steps.tap("item: an option card is picked", card, PICKED % "#brief")
        first = page.evaluate("document.querySelector('#brief article.bitem').textContent")
        steps.tap("item: the next button shows another item", "#brief [data-bact=next]",
                  f"document.querySelector('#brief article.bitem') && document.querySelector('#brief article.bitem').textContent !== {json.dumps(first)}")
        if steps.tap("item: the close button closes it", "#brief [data-bact=close]", SHEET_SHUT):
            steps.tap("list: after the close a row opens again", ROW, SHEET_OPEN)
    steps.report("the chat shell", errors, world["proxy"].bad)
