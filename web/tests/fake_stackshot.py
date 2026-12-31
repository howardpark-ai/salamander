"""A stand-in for stackshot's client API (the project calls and the color combos calls), for the New session form's tests: a real HTTP server on
127.0.0.1 that answers `GET /client/projects` and `POST /client/project | project-list | project-agent` the way stackshot's
route does (the shapes in stackshot's client API), keeps what it was asked, and can be told to be slow or to
refuse. Nothing here reaches the real stackshot, a gbrain or the network: the app under test gets its token and address
from two files in a temporary directory (the files board.py reads) and the server only ever answers a bearer token it made
up. `FakeStackshot.requests` holds method, path, query and JSON body of every call, never the token."""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

SCOPES = ["beta", "gamma", "example"]
COMBO_KEYS = ("bg", "card", "fg", "mut", "line", "ibd", "link", "solid", "onsolid", "labbg", "labfg", "labbd", "disbg", "disfg")
COMBOS_MAX = 50


def row(key: str, title: str, scope: str, *, listed: bool = True, type_: str = "project", agents: dict | None = None, keeper: str = "", **extra) -> dict:
    """`extra`: fields stackshot may add to a row (`retired`, `status`)."""
    agents = agents or {}
    main = next((n for n, a in sorted(agents.items()) if a.get("front") and n.endswith("-main")), "")
    return {**extra, "id": "prj_" + secrets.token_hex(4), "key": key, "title": title, "name": title, "scope": scope, "listed": listed, "hidden": not listed,
            "listed_by": "agents" if agents else ("on_purpose" if listed else ""), "type": type_, "hub": "", "keeper": keeper, "main": main,
            "agents": agents, "items_30d": 0}


def agent(front: bool = True, role: str = "main", line: str = "the project's main agent") -> dict:
    return {"front": front, "role": role, "mandate_line": line}


def default_rows() -> list[dict]:
    return [
        row("projects/beta-web", "BETA web", "beta", agents={"beta-web-main": agent()}, keeper="beta-web-main"),
        row("projects/beta-docs", "BETA docs", "beta"),
        row("projects/gamma-harbor", "Harbor planning", "gamma", agents={"gamma-harbor-main": agent()}, keeper="gamma-harbor-main"),
        row("projects/gamma-pantry", "Pantry", "gamma"),
        row("projects/stackshot", "stackshot", "example", agents={"board-main": agent(), "demo-builder": agent(False, "engineer", "builds")}),
        row("projects/demo", "demo", "example", agents={"demo-main": agent()}, keeper="demo-main"),
        # hidden: the scope's pages that are listed only when a query matches them
        row("projects/gamma-old-kayak", "Old kayak planning", "gamma", listed=False),
        row("projects/gamma-kayak-notes", "Kayak notes", "gamma", listed=False, type_="note"),
        row("projects/gamma-pantry-2019", "Pantry 2019", "gamma", listed=False),
        row("projects/beta-api", "BETA api", "beta", listed=False),
        row("projects/old-box", "An old box", "example", listed=False),
    ]


def retired_rows() -> list[dict]:
    """Retired projects as stackshot lists them today (`listed_by: items`), and with the marks it may add: the form must not
    offer any of them (projects/widget and projects/bench-blog are `status: archived`)."""
    unmarked = row("projects/gamma-widget", "Widget", "gamma")            # no mark yet: stackshot still lists it, and so does the form
    unmarked["listed_by"] = "items"
    return [unmarked,
            row("projects/gamma-bench-blog", "Bench blog", "gamma", status="archived"),
            row("projects/beta-old-web", "Old web", "beta", status="Retired"),
            row("projects/example-gone", "Gone", "example", retired=True),
            row("projects/gamma-hidden-gone", "Hidden and gone", "gamma", listed=False, status="archived")]


class FakeStackshot:
    def __init__(self, cfg_dir: Path):
        self.token = "fake-" + secrets.token_hex(12)
        self.rows = default_rows()
        self.requests: list[dict] = []
        self.new_delay = 0.0
        self.new_reply: tuple[int, dict] | None = None      # a forced answer for `post project`
        self.list_reply: tuple[int, dict] | None = None
        self.agent_reply: tuple[int, dict] | None = None
        self.pending_names: set[str] = set()   # names held by a pending entry from another sender
        self.projects_reply: tuple[int, object] | None = None
        self.agent_page_owed = True
        # Side conversations: `GET /client/item-facts?ids=<store id,…>` as the client API answers it; an unknown id is left out
        self.item_facts = {"g38": {"status": "open", "shown": "board#38", "owner": "demo-builder", "mine": False, "agent": False, "project": "projects/demo"},
                           "s9": {"status": "open", "shown": "s9", "owner": "", "mine": False, "agent": False, "project": "projects/gamma-harbor"},
                           "l3": {"status": "closed", "shown": "board-tmp-box#3", "owner": "Alex Rivera", "mine": False, "agent": False, "project": "projects/beta-web"}}
        # saved color combinations (the color tool): the one list, a forced answer, a 413 switch and the "saved" clock
        self.combos: list[dict] = []
        self.combos_reply: tuple[int, object] | None = None
        self.combos_too_big = False
        self.combo_clock = 1792800000
        # the owner's whole Your move group (`GET /client/your-move`: {"items": [{shown, subject, url, ask, updated}]}, in the page's order) and a forced answer
        self.your_move: list[dict] = []
        self.your_move_reply: tuple[int, object] | None = None
        self.your_move_group: object = None     # the answer's "group" ({"en", "ko"}), whatever a test puts there; None leaves the key out (an older stackshot)
        # the items a hand-off message filed (`GET /client/requests?done_hours=<n>`: {"items": [{board, number, shown, url, title, requested_by, asked_at, mover, state,
        # done_at, outcome, progress, progress_at, message_id, from_request}]}), a forced answer (an older server answers 404) and the done_hours each read asked for
        self.request_items: list[dict] = []
        self.request_items_reply: tuple[int, object] | None = None
        # the answer verb (`POST /client/answer`, a tap on a decision card): a forced answer; with none it takes the answer ({"sent": "decision"})
        self.answer_reply: tuple[int, object] | None = None
        # like the real board, the answer verb takes a pass of sala's key and nothing else: the machine token is 403, any other bearer 401
        self.answer_pass = "ssp_standin-answer-pass"
        self.answer_headers: list[dict] = []   # the headers of every POST /client/answer, names in lower case
        # one board item (`GET /client/items/<key>`, bodies keyed by the number as text), a forced answer and a delay; an unknown key is a 404
        self.items: dict[str, object] = {}
        self.item_reply: tuple[int, object] | None = None
        self.item_delay = 0.0
        # answers by (path, locale) of a GET, locale "en" when the call carries none: {("/client/items/7", "ko"): body}; checked before every other GET answer
        self.by_locale: dict[tuple[str, str], object] = {}
        # one canvas (`GET /client/canvases/<n>`, bodies keyed by the number as text: {number, title, html}), a forced answer and a delay; an unknown number is a 404
        self.canvases: dict[str, object] = {}
        self.canvas_reply: tuple[int, object] | None = None
        self.canvas_delay = 0.0
        self.refused: list[str] = []          # what each refused call of the answer verb carried
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silence
                pass

            def _send(self, status: int, body: object) -> None:
                raw = body.encode() if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/plain" if isinstance(body, str) else "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _auth(self) -> bool:
                if self.headers.get("Authorization") != f"Bearer {outer.token}":
                    self._send(401, "unauthorized")
                    return False
                return True

            def do_GET(self):
                u = urlsplit(self.path)
                if not self._auth():
                    return
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                outer.requests.append({"method": "GET", "path": u.path, "query": q})
                got = outer.by_locale.get((u.path, q.get("locale", "en")))
                if got is not None:   # a read whose answer depends on the `locale` it asked for
                    return self._send(200, got)
                if u.path == "/client/your-move":
                    if outer.your_move_reply:
                        return self._send(*outer.your_move_reply)
                    with outer._lock:
                        body = {"items": list(outer.your_move)}
                        if outer.your_move_group is not None:
                            body["group"] = outer.your_move_group
                        return self._send(200, body)
                if u.path == "/client/requests":
                    if outer.request_items_reply:
                        return self._send(*outer.request_items_reply)
                    with outer._lock:
                        return self._send(200, {"items": list(outer.request_items)})
                if u.path.startswith("/client/items/") and u.path.count("/") == 3:
                    if outer.item_delay:
                        time.sleep(outer.item_delay)
                    if outer.item_reply:
                        return self._send(*outer.item_reply)
                    key = unquote(u.path.rsplit("/", 1)[1])
                    if key not in outer.items:
                        return self._send(404, {"error": f"no item {key}"})
                    return self._send(200, outer.items[key])
                if u.path.startswith("/client/canvases/") and u.path.count("/") == 3:
                    if outer.canvas_delay:
                        time.sleep(outer.canvas_delay)
                    if outer.canvas_reply:
                        return self._send(*outer.canvas_reply)
                    n = unquote(u.path.rsplit("/", 1)[1])
                    if n not in outer.canvases:
                        return self._send(404, {"error": f"no canvas {n}"})
                    return self._send(200, outer.canvases[n])
                if u.path == "/client/item-facts":
                    ids = [i for i in q.get("ids", "").split(",") if i]
                    return self._send(200, {"items": {i: outer.item_facts[i] for i in ids if i in outer.item_facts}})
                if u.path == "/client/colors/combos":
                    with outer._lock:
                        return self._send(*outer._combos_reply(None))
                if u.path != "/client/projects":
                    return self._send(404, "no such read")
                if outer.projects_reply:
                    return self._send(*outer.projects_reply)
                scope, text = q.get("scope", ""), q.get("q", "").lower()
                if scope not in SCOPES + ["all"]:
                    return self._send(400, "scope = beta | gamma | example | all")
                with outer._lock:
                    rows = [r for r in outer.rows if scope == "all" or r["scope"] == scope]
                    shown = sorted((r for r in rows if r["listed"]), key=lambda r: r["key"])
                    hidden = sorted((r for r in rows if not r["listed"] and text and any(text in x.lower() for x in (r["key"], r["name"], r["title"]))), key=lambda r: r["key"])
                self._send(200, {"scope": scope, "q": q.get("q", ""), "generated": "2026-10-24T00:00:00Z", "scopes": SCOPES, "projects": shown + hidden})

            def do_POST(self):
                u = urlsplit(self.path)
                if u.path == "/client/answer":
                    outer.answer_headers.append({k.lower(): v for k, v in self.headers.items()})
                    bearer = self.headers.get("Authorization")
                    if bearer != f"Bearer {outer.answer_pass}":
                        outer.refused.append("machine token" if bearer == f"Bearer {outer.token}" else "other")
                        return self._send(403 if bearer == f"Bearer {outer.token}" else 401, {"error": "refused: only sala's own key may answer"})
                elif not self._auth():
                    return
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                outer.requests.append({"method": "POST", "path": u.path, "body": body})
                with outer._lock:
                    status, out = outer._post(u.path, body)
                if u.path == "/client/project" and outer.new_delay:
                    time.sleep(outer.new_delay)
                self._send(status, out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        cfg_dir.mkdir(parents=True, exist_ok=True)
        self.token_file, self.url_file = cfg_dir / "client.token", cfg_dir / "client.url"
        self.token_file.write_text(self.token + "\n")
        self.url_file.write_text(self.url + "\n")

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def find(self, ref: str) -> dict | None:
        return next((r for r in self.rows if ref in (r["id"], r["key"], r["key"].rsplit("/", 1)[-1])), None)

    def calls(self, path: str) -> list[dict]:
        return [r for r in self.requests if r["path"] == path]

    def _post(self, path: str, b: dict) -> tuple[int, dict]:
        path = unquote(path)
        if path == "/client/answer":
            return self.answer_reply or (200, {"sent": "decision"})
        if path in ("/client/colors/combos", "/client/colors/combos/delete"):
            return self._combos_reply(b, path.endswith("/delete"))
        if path == "/client/project":
            if self.new_reply:
                return self.new_reply
            key = b.get("key", "")
            if self.find(key):
                return 409, {"error": f"{key} already exists: list it again with `client.py post project-list --key {key}`"}
            r = row(key, b.get("title") or key.rsplit("/", 1)[-1].capitalize(), b["scope"])
            r["_marked"] = b.get("sender") == "sala-web"
            self.rows.append(r)
            return 200, {"project": r, "created": True, "page": {"key": key, "state": "ok", "display_name": "x"}, "page_yaml": "",
                         "note": f"Made {key} ({r['id']}) in scope {b['scope']}"}
        if path == "/client/project-list":
            if self.list_reply:
                return self.list_reply
            r = self.find(b.get("key", ""))
            if not r:
                return 404, {"error": f"no project {b.get('key')!r}"}
            if r["type"] == "note":
                return 400, {"error": f"{r['key']} is a `type: note` page, and a note is never listed"}
            changed = not r["listed"]
            r["_marked"] = b.get("sender") == "sala-web"
            r["listed"], r["hidden"] = True, False
            return 200, {"project": r, "changed": changed, "note": "listed"}
        if path == "/client/project-agent":
            if self.agent_reply:
                return self.agent_reply
            r = self.find(b.get("project", ""))
            if not r:
                return 404, {"error": f"no project {b.get('project')!r}"}
            # stackshot: sala-web may add an agent to ANY listed project, one with agents already included; 403 a retired or
            # hidden project, 409 a name that another project's agent holds or that is pending from another sender
            if r.get("retired") or not r["listed"] or str(r.get("status", "")).lower() in ("archived", "retired"):
                return 403, {"error": f"{r['key']} is retired or hidden: list it again first"}
            if any(b["name"] in o["agents"] for o in self.rows if o is not r) or b["name"] in self.pending_names:
                return 409, {"error": f"{b['name']} is already taken (another project's agent, or pending from another sender)"}
            had_agents = bool(r["agents"])
            r["agents"][b["name"]] = {"front": b["front"], "role": b["role"], "mandate_line": b["mandate"], "page_owed": True}
            # stackshot: entries only, no `agents:` header, when the page has an agents map already (the note says which)
            if had_agents:
                page_yaml, how = f"  {b['name']}: {b['mandate']}\n", "Add these entries under the page's existing agents: map."
            else:
                page_yaml, how = f"agents:\n  {b['name']}: {b['mandate']}\n", "The page has no agents: map yet; add this block."
            return 200, {"project": r["id"], "key": r["key"], "agent": {b["name"]: r["agents"][b["name"]]}, "page_owed": self.agent_page_owed,
                         "page_yaml": page_yaml, "note": "Recorded in stackshot's record only: the page line is still owed. " + how}
        return 404, {"error": "no such write"}

    # ── saved color combinations: stackshot's three routes the color tool uses ───────────
    def _combos_out(self) -> tuple[int, object]:
        return 200, {"combos": [dict(c) if isinstance(c, dict) else c for c in self.combos], "max": COMBOS_MAX}

    def _combos_reply(self, b: dict | None, delete: bool = False) -> tuple[int, object]:
        """GET (b None) / POST save / POST delete, as stackshot answers them: 200 {combos, max}, or {error, field} with 400 (bad name,
        value or key set), 403 (sender not sala-web), 409 (list full), 413 (over 4 KB, set by `combos_too_big`), 503 (`combos_reply`
        forces any answer). A save under an existing name (case ignored) replaces it in place; an unknown id on delete is a 200."""
        if self.combos_reply:
            return self.combos_reply
        if b is None:
            return self._combos_out()
        if self.combos_too_big:
            return 413, {"error": "That request is over 4 KB.", "field": None}
        if b.get("sender") != "sala-web":
            return 403, {"error": f"The sender {b.get('sender')!r} may not change the saved list from here.", "field": "sender"}
        if delete:
            cid = b.get("id")
            if not isinstance(cid, str) or not cid:
                return 400, {"error": "id is the saved combination's id.", "field": "id"}
            self.combos = [c for c in self.combos if c["id"] != cid]
            return self._combos_out()
        name, vals = b.get("name"), b.get("values")
        if not isinstance(name, str) or not 1 <= len(name) <= 40 or any(ord(ch) < 32 for ch in name):
            return 400, {"error": "The name is 1 to 40 characters.", "field": "name"}
        if not isinstance(vals, dict) or set(vals) != set(COMBO_KEYS):
            return 400, {"error": "values holds exactly the 14 colors.", "field": "values"}
        for k in COMBO_KEYS:
            if not isinstance(vals[k], str) or not re.fullmatch(r"#[0-9a-f]{6}", vals[k]):
                return 400, {"error": f"{k} is a color written #rrggbb in lowercase.", "field": k}
        same = next((c for c in self.combos if c["name"].casefold() == name.casefold()), None)
        if same:
            same.update(name=name, values=dict(vals), saved=self.combo_clock, via="sala-web")
        elif len(self.combos) >= COMBOS_MAX:
            return 409, {"error": f"The list is full ({COMBOS_MAX}): delete one first.", "field": None}
        else:
            self.combos.append({"id": "c" + secrets.token_hex(4), "name": name, "values": dict(vals), "saved": self.combo_clock, "via": "sala-web"})
        self.combo_clock += 1
        return self._combos_out()
