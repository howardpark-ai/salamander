"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import urllib.error
import urllib.request


def scopes_of(*sessions: dict) -> list[dict]:
    return [{"key": "example", "title": "example", "groups": [{"key": "projects/alpha", "title": "alpha", "sessions": list(sessions)}]}]


def call(url: str, method: str, path: str, body=None, ctype: str | None = "application/json", headers: dict | None = None):
    data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url + path, data=data, method=method, headers={**({"Content-Type": ctype} if ctype else {}), **(headers or {})})
    def body_of(raw: bytes):
        try:
            return json.loads(raw or b"null")
        except ValueError:
            return raw.decode(errors="replace")   # e.g. the router's plain "Method Not Allowed"
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, body_of(r.read())
    except urllib.error.HTTPError as e:
        return e.code, body_of(e.read())


def me(served, path="/api/sessions"):
    code, data = call(served["url"], "GET", path)
    assert code == 200
    return next(s for sc in data["scopes"] for g in sc["groups"] for s in g["sessions"] if s["name"] == served["name"])
