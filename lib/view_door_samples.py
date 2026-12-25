"""view_door_samples.py: the SAMPLE answers `sala view-door` (view-door.py, which loads this file) gives a headless render in place of what it refuses.

Without them a card whose data the door refuses is blank, hidden or missing under it, and nobody can look at a change to it. These live in the door only:
sala-web never loads this file, so no signed-in page can be sent one. Every value is invented and says SAMPLE where the page draws it; a card whose words
are all the page's own (the login card, the usage-limit card) gets a SAMPLE mark from STYLE. Nothing here is read from this machine, and nothing here
answers a write: the door only asks for a GET or HEAD it would otherwise refuse as `path-not-listed`.

The terminal is never the real one: every terminal frame gets STAND_IN, invented text, and SHELL_DRAWER is a page that opens the Shell drawer and its Paste
box over it, so both can be drawn from an address alone.

Standard library only."""
from __future__ import annotations

import json
import re
import time
from urllib.parse import parse_qs, unquote

SEG = r"[A-Za-z0-9._~%@:+-]{1,200}"
JSON_TYPE = "application/json"
SVG_TYPE = "image/svg+xml"
HTML_TYPE = "text/html; charset=utf-8"
# A picture, drawn where the door refuses the real one (avatars, sent and attached images).
SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="160" viewBox="0 0 240 160">'
       b'<rect width="240" height="160" fill="#8a8f98"/><text x="120" y="92" font-family="sans-serif" font-size="40" text-anchor="middle" fill="#fff">SAMPLE</text></svg>')
# Marks what has no words of its own to carry the mark: the login and usage-limit cards, and with --board the sidebar's open count and Runners entry and the
# Audits link and Audit now button over a board page.
STYLE = (b'<style id="view-door-sample">.q-card.lc-card::after{content:"SAMPLE";display:block;font-weight:700;letter-spacing:.1em;opacity:.75}'
         b'#v3-board-open-count:not(:empty)::after,[id=v3-go-runners]::after,.board-ways a[href$="/audits"]::after,.board-ways button::after'
         b'{content:" SAMPLE";font-weight:700;font-size:.75em}</style>')
# /api/config switches that hide a whole card: the render asks for the card as if this machine had it on.
FLAGS = ("loginCard", "usageCard")

# Every terminal frame of a sample render is pointed at the door's own /tty/, whatever this machine's terminal address is, and gets STAND_IN there. The page
# keeps that address in state.terminalUrl (static/app.js) and writes it from api/config and from its stream, so the property itself is pinned: a config read
# already on its way when this script runs cannot write it either.
OWN_TERMINAL = (b'<script id="view-door-terminal">Object.defineProperty(state, "terminalUrl", { configurable: true, get: () => "tty/?arg=", set() {} });'
                b'</script>')
# ttyd's page as the app's scripts use it (window.term), with no socket, input or script of its own beyond that.
STAND_IN = (b'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>SAMPLE terminal</title>'
            b'<style>html,body{margin:0;background:#000;color:#d0d0d0}pre{margin:0;padding:8px;font:14px/1.4 monospace;white-space:pre-wrap}</style></head>'
            b'<body><pre id="view-door-stand-in">SAMPLE terminal: invented text, not a real shell\n\n'
            b'sample$ sample-command --list\nSAMPLE item one      ready\nSAMPLE item two      waiting\nsample$ _</pre>'
            b'<script>window.term = { paste() {}, input() {}, focus() {} };</script></body></html>')
# The address that draws the Shell drawer with its Paste box open: a page of the shell with this script. A headless render cannot tap. The drawer asks the
# server to make its session with a POST, which the door refuses, so the page answers that one itself and sends nothing. The clipboard is not read: Paste
# then offers its box, as where the page may not read it.
SHELL_DRAWER = "/sample-shell"
OPEN_DRAWER = (b'<script id="view-door-drawer">(() => {\n'
               b'for (const [key, value] of Object.entries({ terminalUrl: "tty/?arg=", shellSession: "sample-shell", host: "SAMPLE" }))\n'
               b'  Object.defineProperty(state, key, { configurable: true, get: () => value, set() {} });\n'
               b'const restore = shellRestore, ask = apiFetch;\n'
               b'apiFetch = (url, ...more) => url === "api/shell/open" ? Promise.resolve(Response.json({ ok: true, session: state.shellSession })) : ask(url, ...more);\n'
               b'shellRestore = () => {\n'
               b'  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { readText: () => Promise.reject(new Error("SAMPLE")) } });\n'
               b'  restore();\n'
               b'  setShell(true, false);\n'
               b'  document.querySelector(\'#shell-keys [data-key="paste"]\').click();\n'
               b'};\n'
               b'})();</script>')

# The pages the door refuses. Each is the same HTML sala-web serves for every view; the door fetches it at /overview (a listed page), never at the refused
# address, and the page's script draws the view its address names.
PAGES = tuple(re.compile(p) for p in (r"/(?:machines|harness|new|side|search|find)", r"/lane/" + SEG, r"/jobs/" + SEG, r"/jobs/" + SEG + r"/on/" + SEG, SHELL_DRAWER))
SHELL = "/overview"


def is_page(path: str) -> bool:
    return any(p.fullmatch(path) for p in PAGES)


def shell_at(html: bytes, path: str) -> bytes:
    """The shell served at `path`: its relative <base> climbs as far as the address is deep (routes_pages.py does the same)."""
    up = path.count("/") - 1
    if path == SHELL_DRAWER:
        html = _at_end(html, OPEN_DRAWER)
    return re.sub(rb'(<base href=")(?:\./|(?:\.\./)+)(")', lambda m: m.group(1) + (b"../" * up if up else b"./") + m.group(2), html, count=1)


def _at_end(html: bytes, script: bytes) -> bytes:
    """`script` before the last </body>, so it runs after the page's own scripts."""
    head, tag, tail = html.rpartition(b"</body>")
    return head + script + tag + tail if tag else html


def marked(html: bytes) -> bytes:
    html = html.replace(b"</head>", STYLE + b"</head>", 1)
    return _at_end(html, OWN_TERMINAL) if b"static/app.js" in html else html


def flagged(raw: bytes) -> bytes | None:
    """/api/config with the FLAGS on, or None when there is nothing to change."""
    try:
        doc = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(doc, dict) or all(doc.get(k) is True for k in FLAGS if k in doc):
        return None
    doc.update({k: True for k in FLAGS if k in doc})
    return json.dumps(doc, ensure_ascii=False).encode()


def _when(epoch: int) -> dict:
    """A run's time as the page reads it (schedules.zone_time's shape), in UTC."""
    t = time.gmtime(epoch)
    hm = time.strftime("%H:%M", t)
    return {"epoch": epoch, "iso": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", t), "text": time.strftime("%a %b %d ", t) + hm + " UTC",
            "when": time.strftime("%a %b %d ", t) + hm}


def _bedrock(now: int) -> dict:
    def use(scale: int) -> dict:
        return {"in": 1_200_000 * scale, "out": 90_000 * scale, "cacheRead": 4_000_000 * scale, "cacheWrite": 300_000 * scale, "usd": 1.25 * scale}

    periods = ("today", "week", "lastWeek", "month", "lastMonth")
    scales = dict(zip(periods, (1, 4, 6, 12, 20)))
    day = 86400
    return {"on": True, "label": "SAMPLE key", "line": 2_000_000, "region": "sample-region-1", "pricesAsOf": "2026-01-01",
            "today": time.strftime("%Y-%m-%d", time.gmtime(now)), "since": "2026-01-01", "fetchedAt": now * 1000, "refreshing": False, "state": "ok",
            "models": [{"model": f"SAMPLE model {x.upper()}", "name": f"SAMPLE model {x.upper()}", **{p: use(scales[p]) for p in periods}} for x in ("a", "b")],
            "total": {p: {**use(2 * scales[p]), "partial": False} for p in periods},
            "weekStart": now - 3 * day, "lastWeekStart": now - 10 * day, "monthStart": now - 20 * day, "lastMonthStart": now - 50 * day, "weekStartKnown": True}


def _dialog() -> dict:
    options = [{"n": n, "label": f"SAMPLE option {n}", "description": "SAMPLE: an invented choice", "checked": False} for n in (1, 2, 3)]
    return {"card": {"kind": "choice", "text": "SAMPLE question", "title": "SAMPLE question: which invented option?", "options": options, "focus": 1,
                     "preview": False}}


def _outbox(now: int) -> dict:
    return {"ok": True, "version": 1, "messages": [{
        "id": "sample-message", "cid": "sample-message", "text": "SAMPLE: a waiting message nobody sent", "uploads": [], "state": "held", "reason": "",
        "detail": "", "error": "", "created": (now - 60) * 1000, "updated": (now - 60) * 1000, "sentAt": None, "attempts": 0, "resent": False}]}


def _lane(lane: str) -> dict:
    record = {k: f"SAMPLE {k}" for k in ("provider", "client", "org", "project", "billing", "payment", "plan", "account", "credential", "region")}
    return {"lane": lane, "record": record, "state": {"state": "active"}, "error": None}


def _machines(now: int) -> dict:
    def card(name: str, online: bool, alerts: list) -> dict:
        state, word = ("update", "→ 2.0.0") if alerts else ("latest", "latest ✓")
        return {"name": name, "retired": False, "online": online, "alert": bool(alerts), "alerts": alerts,
                "rows": [{"package": "SAMPLE package", "version": "1.0.0", "state": state, "text": word}],
                "follow": {"kind": "self", "text": "SAMPLE: follows nothing", "tip": ""}}

    failed = [{"kind": "update", "detail": "SAMPLE package 2.0.0", "tip": "SAMPLE: an invented failure"}]
    cards = [card("SAMPLE box-one", True, []), card("SAMPLE box-two", False, failed)]
    return {"generated": now, "tzLabel": "UTC", "updated": now - 60, "machines": {"ok": True, "reason": "", "ts": now - 60, "cards": cards}}


def _harness() -> dict:
    def row(n: int, strength: str, code: bool) -> dict:
        return {"harness": f"SAMPLE/harness-{n}", "rule": f"SAMPLE rule {n}: an invented rule.", "rule_ko": None, "kind": "SAMPLE kind", "is_code": code,
                "lead": "SAMPLE lead", "where": f"SAMPLE/where-{n}", "strength": strength, "last_fired": "2026-01-01T00:00:00Z", "misfire_count": 0,
                "owner": "SAMPLE owner", "enforced_by": [f"SAMPLE-{n}"], "link_evidence": {f"SAMPLE-{n}": "SAMPLE evidence"},
                "virtues": {k: "SAMPLE" for k in ("strength", "token", "speed", "compute", "availability", "coherence")}}

    return {"ok": True, "path": "SAMPLE/catalog.json", "generated_at": "2026-01-01T00:00:00Z", "skipped": 0,
            "rows": [row(1, "block", True), row(2, "notify", True), row(3, "text-only", False)]}


def _replies(now: int) -> dict:
    t = time.gmtime(now)
    day, at = time.strftime("%Y-%m-%d", t), time.strftime("%Y-%m-%dT%H:%M:%S", t)
    rows = [[at, day, "sample-lane", "sample-model", "SAMPLE project", "SAMPLE agent", "SAMPLE folder", 0.5 * n] for n in (1, 2)]
    return {"week": day, "generated": now, "tz": "UTC", "tzLabel": "UTC", "fields": ["time", "day", "lane", "model", "project", "agent", "folder", "usd"],
            "total": 2, "usd": 1.5, "shown": 2, "capped": False, "cap": 200, "rows": rows}


def _runs(job: str, now: int) -> dict:
    def run(ago: int, result: str) -> dict:
        start = now - ago
        return {"start": _when(start), "end": _when(start + 42), "seconds": 42, "result": result, "exit": 0 if result == "ok" else 1,
                "summary": "SAMPLE: an invented run", "reason": "SAMPLE: an invented failure" if result == "failed" else "", "item": "", "source": "record"}

    return {"job": job, "state": "ok", "source": "record", "runs": [run(3600, "ok"), run(90000, "failed")]}


def _search(q: str, now: int) -> dict:
    def hit(n: int, role: str, kind: str) -> dict:
        return {"agent": role, "name": f"SAMPLE agent {n}", "role": role, "sub": False, "kind": kind, "tool": "Bash" if kind == "tools" else "",
                "session": f"sample-session-{n}", "uuid": f"sample-entry-{n}", "ts": (now - 600 * n) * 1000, "when": _when(now - 600 * n)["when"],
                "snippet": [["SAMPLE: an invented line that holds ", 0], [q or "SAMPLE", 1]], "pos": None, "target": ""}

    return {"query": q, "words": False, "from": now - 86400, "to": now, "fromText": _when(now - 86400)["text"], "toText": _when(now)["text"],
            "matches": 2, "shown": 2, "cap": 300, "capped": False, "timedOut": False, "deadlineS": 10, "files": {"scanned": 2, "inRange": 2, "all": 2},
            "counts": {"agents": {"front": 1, "back": 1, "sub": 0, "unknown": 0}, "content": {"messages": 1, "tools": 1, "output": 0, "thinking": 0}},
            "elapsedMs": 1, "results": [hit(1, "front", "messages"), hit(2, "back", "tools")]}


def _spawn_projects(q: str, scope: str) -> dict:
    rows = [{"id": "", "key": f"projects/sample-{x}", "title": f"SAMPLE project {x}", "name": f"sample-{x}", "type": "project", "scope": "",
             "listed": True, "hidden": False, "keeper": "", "main": "", "agents": {}} for x in ("one", "two")]
    return {"ok": True, "scope": scope, "q": q, "scopes": [], "projects": rows}


OPTIONS = {"projects": [{"key": "projects/sample-one", "title": "SAMPLE project one"}], "dirs": ["projects"], "lanes": ["sample-lane"],
           "efforts": ["low", "high"], "models": ["sample-model"], "defaults": {"lane": "sample-lane", "model": "sample-model", "effort": "high"},
           "nameMax": 48, "mandateMax": 2000, "error": None}
PROFILE = {"name": "SAMPLE name", "nameMax": 40, "defaultName": "SAMPLE default", "canBack": True, "removable": True, "custom": True}
COMBOS = {"combos": [{"id": "sample-one", "name": "SAMPLE combo one", "values": {}}, {"id": "sample-two", "name": "SAMPLE combo two", "values": {}}], "max": 50}

# path -> fn(match, query, now) -> the document
DATA = tuple((re.compile(p), fn) for p, fn in (
    (r"/api/bedrock-key", lambda m, q, now: _bedrock(now)),
    (r"/api/s/\d{1,9}/dialog", lambda m, q, now: _dialog()),
    (r"/api/s/\d{1,9}/logincard", lambda m, q, now: {"card": {"state": "open"}}),
    (r"/api/s/\d{1,9}/usagecard", lambda m, q, now: {"card": {"state": "limit", "limit": "week", "resetsAt": now + 86400, "passed": False}}),
    (r"/api/outbox/" + SEG, lambda m, q, now: _outbox(now)),
    (r"/api/lanes/(" + SEG + ")", lambda m, q, now: _lane(unquote(m[1]))),
    (r"/api/machines", lambda m, q, now: _machines(now)),
    (r"/api/harness", lambda m, q, now: _harness()),
    (r"/api/usage/replies", lambda m, q, now: _replies(now)),
    (r"/api/(?:schedules|jobs)/(" + SEG + ")/runs", lambda m, q, now: _runs(unquote(m[1]), now)),
    (r"/api/search", lambda m, q, now: _search(q.get("q", ""), now)),
    (r"/api/profile", lambda m, q, now: PROFILE),
    (r"/api/colors/combos", lambda m, q, now: COMBOS),
    (r"/api/spawn/options", lambda m, q, now: OPTIONS),
    (r"/api/spawn/projects", lambda m, q, now: _spawn_projects(q.get("q", ""), q.get("scope", ""))),
    (r"/api/spawn/suggest", lambda m, q, now: {"name": "sample-agent-side-1" if q.get("side") else "sample-agent"}),
    # with --board: what the shell's own chips read from the board (the door asks for these only when the board is on)
    (r"/_board/open-counts\.json", lambda m, q, now: {"mine": 7}),
    (r"/_board/runners\.json", lambda m, q, now: {"runners": []}),
    (r"/_board/audit/status", lambda m, q, now: {"enabled": True, "running": False}),
    (r"/api/spawn/item", lambda m, q, now: {"ok": True, "item": "sample#1", "project": "projects/sample-one", "owner": "", "status": "open"}),
))
IMAGES = tuple(re.compile(p) for p in (
    r"/api/avatar/" + SEG,
    r"/api/upload-image/" + SEG,
    r"/api/upload/" + SEG + "/" + SEG + r"\.(?i:png|jpe?g|gif|webp)",
    r"/api/(?:file|md)-image/[0-9A-Fa-f-]{8,64}/[0-9A-Fa-f-]{8,64}/\d{1,9}/\d{1,9}",
))


def answer(path: str, query: str, now: float | None = None) -> tuple[str, bytes] | None:
    """(content type, body) of the sample for a GET of `path`, or None: the door then refuses it as before."""
    if path == "/tty/":   # the page only: no socket, token or other ttyd path
        return HTML_TYPE, STAND_IN
    if any(p.fullmatch(path) for p in IMAGES):
        return SVG_TYPE, SVG
    for pattern, fn in DATA:
        if m := pattern.fullmatch(path):
            q = {k: v[0][:200] for k, v in parse_qs(query).items()}
            return JSON_TYPE, json.dumps(fn(m, q, int(time.time() if now is None else now)), ensure_ascii=False).encode()
    return None
