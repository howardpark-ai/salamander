"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import subprocess
import urllib.request
from sala_web import sessions as S
from sala_web import transcript as TR

from conftest import CHAT_READY, NAME, transcript_line
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, api_chat
from helpers_v3_bar_ui import open_at

PEERS = [f"peer-{i}" for i in range(1, 10)]

BUSY = {"peer-2", "peer-5", "peer-8"}

UNREAD = 4

# api/sessions as the server answers it, with the front agent's count and role set (what unread.py would send for a session with replies not yet read)
SESSIONS_STUB = """(() => {
  const real = window.fetch.bind(window);
  window.fetch = (u, o) => !String(u).startsWith('api/sessions') ? real(u, o) : real(u, o).then((r) => r.json()).then((d) => {
    for (const sc of d.scopes || []) for (const g of sc.groups || []) for (const s of g.sessions || [])
      if (s.name === %s) { s.role = 'front'; s.unread_count = %d; s.unread = true; }
    return new Response(JSON.stringify(d), { headers: { 'Content-Type': 'application/json' } });
  });
})()""" % (json.dumps(NAME), UNREAD)

SHOWN = "((e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden')"

PROCS: list = []


@pytest.fixture(autouse=True)
def reap():
    """The peers' stand-in processes (one `sleep` each: a session's record needs a live process of its own, and two sessions on one process
    share a thread); ended by the handle that started each, on every exit."""
    try:
        yield
    finally:
        while PROCS:
            p = PROCS.pop()
            try:
                p.terminate()
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=10)
            except OSError:
                pass


def add_peers(served) -> None:
    """Nine more live sessions beside the fake one, each on a process and a thread of its own; three are mid-turn, so the server reads them as busy."""
    claude = served["settings"].claude_dir
    for i, name in enumerate(PEERS, 1):
        proc = subprocess.Popen(["sleep", "600"])
        PROCS.append(proc)
        sid = f"bbbbbbbb-0000-4000-8000-{i:012d}"
        cwd = f"/work/{name}"
        (claude / "sessions" / f"{proc.pid}.json").write_text(json.dumps(
            {"pid": proc.pid, "sessionId": sid, "name": name, "cwd": cwd, "status": "busy" if name in BUSY else "idle", "tmux": f"x:@{i}.%{i}",
             "procStart": S.proc_start(proc.pid)}))
        proj = claude / "projects" / TR.project_slug(cwd)
        proj.mkdir(parents=True, exist_ok=True)
        text = transcript_line("user", [{"type": "text", "text": f"hello from {name}"}], f"{name}-u", human=True)
        if name not in BUSY:
            text += transcript_line("assistant", [{"type": "text", "text": f"I am {name}"}], f"{name}-a", model="claude-opus-5-5")
        (proj / f"{sid}.jsonl").write_text(text)


def save_advanced(served, on: bool) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": on}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def rail_at(browser, served, monkeypatch, size=DESKTOP, scheme="dark", path=None, on=True, ready=CHAT_READY, doc=None) -> None:
    """The page at `path` (default: the front agent's) in `size` and `scheme`, Advanced saved `on`, api/chat answering `doc` (default: api_chat()); waits until the page has its sessions (the chat view reads only its own row, any other view the list of ten) and, with it on, the Advanced look."""
    add_peers(served)
    save_advanced(served, on)
    open_at(browser, served, monkeypatch, path or "/chat", size, scheme, doc=doc or api_chat(), scripts=[SESSIONS_STUB], ready=ready)
    read = "(listWanted() ? state.byName.size === 10 : state.listRead === true)"   # the chat and the board views read no list
    assert wait_for(browser, f"typeof state !== 'undefined' && {read}", 20.0), browser.evaluate("[location.href, state.byName.size]")
    if on:
        assert wait_for(browser, "document.documentElement.hasAttribute('data-v3-advanced') && !!document.getElementById('v3-go-machines')", 20.0)


def press(browser, selector: str) -> None:
    browser.evaluate(f"document.querySelector({json.dumps(selector)}).click(); ''")


def open_account_pop(browser) -> None:
    """The account row's popup (#v3-acc-pop) is open: the theme, language, Notifications, Advanced and the account's own rows are in it."""
    if browser.evaluate("document.getElementById('v3-acc-pop').hidden"):
        press(browser, "#v3-acc-row")
    assert wait_for(browser, "!document.getElementById('v3-acc-pop').hidden", 5.0)


def open_drawer(browser) -> None:
    press(browser, "#v3-rail-open")
    assert wait_for(browser, "document.body.classList.contains('side-open')", 5.0)
    # the slide takes .18 s; a headless page with no frame to draw holds it at its start, so it is finished by hand before anything is measured
    assert wait_for(browser, "(document.getAnimations().forEach((a) => a.finish()), document.getElementById('sidebar').getBoundingClientRect().left === 0)", 5.0)

CONTRAST = """((pairs) => {
  const parse = (s) => { const m = /^rgba?\\(([\\d.]+),\\s*([\\d.]+),\\s*([\\d.]+)(?:,\\s*([\\d.]+))?\\)$/.exec(s) || /^color\\(srgb ([\\d.e-]+) ([\\d.e-]+) ([\\d.e-]+)(?: \\/ ([\\d.]+))?\\)$/.exec(s);
    if (!m) throw new Error('colour ' + s); const k = s.startsWith('color(') ? 1 : 1 / 255; return { c: [+m[1] * k, +m[2] * k, +m[3] * k], a: m[4] === undefined ? 1 : +m[4] }; };
  const lum = ({ c }) => c.map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)).reduce((s, x, i) => s + x * [0.2126, 0.7152, 0.0722][i], 0);
  return pairs.map(([fg, bg]) => { const f = parse(getComputedStyle(document.querySelector(fg)).color), b = parse(getComputedStyle(document.querySelector(bg)).backgroundColor);
    const [hi, lo] = [lum(f), lum(b)].sort((x, y) => y - x); return { fg, bg, ratio: (hi + 0.05) / (lo + 0.05), bgAlpha: b.a }; });
})"""
