#!/usr/bin/env python3
"""tests/fake-canvas-import.py: a stand-in for stackshot's `POST /client/canvas-import`, for tests/mockup.sh. It answers as the real route's documented table does
(added, unchanged, updated, replaced, 409, 400, 401) and as the route does while its setting is off (403). Standard library only; it listens on 127.0.0.1 only.

  python3 fake-canvas-import.py DIR TOKEN        DIR holds the files the test reads and writes:
    port        written when the server listens (the test waits for it)
    off         while this file exists the route answers 403, as when [canvas] import is false
    bad-sha     while this file exists the answer's sha256 is wrong (a store that kept other bytes)
    store.json  what the fake holds: {"<number>": {"current": {...}|null, "versions": {"<id>": {...}}}, "counter": N}
    slow        holds seconds (a number): the next call waits that long before it answers, and the file is removed; `inflight` is written when it starts to wait
    redirect    holds "CODE URL": every call is answered with that redirect (Location: URL) and is not handled
    hits        one line per request of any kind: "<method> <path> auth=<yes|no>" (never the token): proves what a redirect did or did not reach
    calls       one line per call: "<number> <version|current> <status> <result|error>"
The token must arrive as `Authorization: Bearer TOKEN`; anything else is 401. Never prints a token."""
import base64
import hashlib
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

DIR, TOKEN = sys.argv[1], sys.argv[2]
STORE = os.path.join(DIR, "store.json")
KEYS = {"number", "version", "content", "bytes", "sha256", "modified", "title", "item", "session", "counter"}


def load():
    try:
        with open(STORE, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {"counter": 0}


def save(s):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(s, f)


def log_to(name, line):
    with open(os.path.join(DIR, name), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def log(line):
    log_to("calls", line)


def handle(body):
    if os.path.exists(os.path.join(DIR, "off")):
        return 403, {"error": "refused: the canvas import is off ([canvas] import = false). The operator turns it on to move pages in and off after"}
    extra = sorted(set(body) - KEYS)
    if extra:
        return 400, {"error": "unknown: " + ", ".join(extra)}
    n, v = body.get("number"), body.get("version")
    if not isinstance(n, int) or n < 1 or "version" not in body:
        return 400, {"error": "number or version"}
    try:
        data = base64.b64decode(body["content"].encode("ascii"), validate=True)
    except Exception:
        return 400, {"error": "content is not base64"}
    digest = hashlib.sha256(data).hexdigest()
    if not data or b"\0" in data or body.get("bytes") != len(data) or body.get("sha256") != digest:
        return 400, {"error": "the page does not match its size or hash, or is empty or has a NUL"}
    if not isinstance(body.get("modified"), (int, float)):
        return 400, {"error": "modified"}
    entry = {"sha256": digest, "bytes": len(data), "modified": body["modified"]}
    s = load()
    rec = s.setdefault(str(n), {"current": None, "versions": {}})
    if v is None:
        old = rec["current"]
        if old is None:
            result = "added"
        elif entry["modified"] > old["modified"]:
            result = "updated" if old["sha256"] == digest else "replaced"
        elif old["sha256"] == digest:
            result = "unchanged"
        else:
            return 409, {"error": "canvas %d holds a different page that is as new or newer: not replaced" % n}
        if result != "unchanged":
            rec["current"] = entry
    else:
        old = rec["versions"].get(v)
        if old is None:
            result = "added"
            rec["versions"][v] = entry
        elif old["sha256"] == digest:
            result = "unchanged"
        else:
            return 409, {"error": "a version never changes"}
    s["counter"] = max(s.get("counter", 0), n, body.get("counter") or 0)
    save(s)
    answer = digest if not os.path.exists(os.path.join(DIR, "bad-sha")) else "0" * 64
    return 200, {"ok": True, "number": n, "version": v, "result": result, "sha256": answer}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def hit(self):
        log_to("hits", "%s %s auth=%s" % (self.command, self.path, "yes" if self.headers.get("Authorization") else "no"))

    def do_GET(self):
        self.hit()
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        self.hit()
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        red = os.path.join(DIR, "redirect")
        if os.path.exists(red):
            code, target = open(red, encoding="utf-8").read().split()
            self.send_response(int(code))
            self.send_header("Location", target)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        slow = os.path.join(DIR, "slow")
        if os.path.exists(slow):
            secs = float(open(slow, encoding="utf-8").read().strip() or 0)
            os.remove(slow)
            open(os.path.join(DIR, "inflight"), "w").close()
            time.sleep(secs)
        if self.path != "/client/canvas-import":
            status, out = 404, {"error": "no such write"}
        elif self.headers.get("Authorization") != "Bearer " + TOKEN:
            status, out = 401, {"error": "no machine token"}
        else:
            body = None
            try:
                body = json.loads(raw)
                status, out = handle(body) if isinstance(body, dict) else (400, {"error": "not an object"})
            except ValueError:
                status, out = 400, {"error": "not JSON"}
            if isinstance(body, dict):
                log("%s %s %d %s" % (body.get("number"), body.get("version") or "current", status, out.get("result") or out.get("error", "")[:60]))
        data = json.dumps(out).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


srv = HTTPServer(("127.0.0.1", 0), H)
with open(os.path.join(DIR, "port.tmp"), "w") as f:
    f.write(str(srv.server_address[1]))
os.replace(os.path.join(DIR, "port.tmp"), os.path.join(DIR, "port"))
srv.serve_forever()
