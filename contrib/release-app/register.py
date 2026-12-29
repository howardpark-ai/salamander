#!/usr/bin/env python3
"""Register the release GitHub App from a manifest and keep its private key on this machine.

Run it where the key is to live, as the account that will release:

    python3 register.py --org ORG --name NAME --public-url https://host/release-app --out DIR --notice TEXT

TEXT is what the person reads above the first button: what the App will be able to do, in their own language.

DIR must exist, be owned by this account and be closed to others (mode 700). The script serves three pages on
127.0.0.1; the web server in front forwards --public-url to them behind its sign-in. The person opens
--public-url/, reads TEXT, presses "Continue to GitHub" and then "Create GitHub App" on GitHub, and GitHub sends the browser back with a one-time code,
which is exchanged here for the key. The key is written to DIR/private-key.pem (mode 600). It is never
printed, logged or sent to the browser; the client secret and webhook secret are dropped.
"""
import argparse
import html
import json
import os
import secrets
import stat
import sys
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

PERMISSIONS = {"contents": "write", "pull_requests": "write", "checks": "read", "actions": "read", "statuses": "read"}
KEY_NAME, INFO_NAME = "private-key.pem", "app.json"


def manifest(name, public_url):
    return {"name": name, "url": public_url, "redirect_url": public_url + "/done", "public": False,
            "default_permissions": PERMISSIONS, "default_events": [],
            "hook_attributes": {"url": public_url, "active": False}}


def convert(api, code):
    req = urllib.request.Request(f"{api}/app-manifests/{urllib.parse.quote(code, safe='')}/conversions",
                                 method="POST", headers={"Accept": "application/vnd.github+json",
                                                         "User-Agent": "release-app-setup"})
    with urllib.request.urlopen(req, timeout=30) as answer:
        return json.load(answer)


def refusal(app, org, name):
    """Why this is not the App that was asked for, or None."""
    owner = (app.get("owner") or {}).get("login", "")
    if owner.lower() != org.lower():
        return "the App belongs to another account"
    granted = {k: v for k, v in (app.get("permissions") or {}).items() if k != "metadata"}
    if granted != PERMISSIONS:
        return "the App's permissions differ from the ones asked for"
    if app.get("events"):
        return "the App subscribes to events"
    return None


def create_file(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)


class Setup(HTTPServer):
    def __init__(self, address, args):
        super().__init__(address, Handler)
        self.args, self.state, self.finished = args, secrets.token_urlsafe(32), False


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def log_message(self, *_):
        pass  # the request line carries the one-time code

    def reply(self, status, body):
        data = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                "<body>" + body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        server, args = self.server, self.server.args
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        if url.path.endswith("/done"):
            code, state = query.get("code", [""])[0], query.get("state", [""])[0]
            if not code or not secrets.compare_digest(state.encode(), server.state.encode()):
                return self.reply(403, "This link is not the one this setup started.")
            return self.finish_setup(code)
        if url.path.endswith("/"):
            action = f"{args.web}/organizations/{urllib.parse.quote(args.org)}/settings/apps/new?state={server.state}"
            value = html.escape(json.dumps(manifest(args.name, args.public_url)), quote=True)
            return self.reply(200, f"<p>{html.escape(args.notice)}</p><form method=post action='{html.escape(action, quote=True)}'>"
                                   f"<input type=hidden name=manifest value=\"{value}\">"
                                   "<button style='font-size:1.4em;padding:.6em'>Continue to GitHub</button></form>")
        return self.reply(404, "Not found.")

    def finish_setup(self, code):
        args = self.server.args
        try:
            app = convert(args.api, code)
            why = refusal(app, args.org, args.name)
            if why is None:
                create_file(os.path.join(args.out, KEY_NAME), app["pem"])
                create_file(os.path.join(args.out, INFO_NAME),
                            json.dumps({"id": app["id"], "slug": app["slug"]}) + "\n")
        except Exception as error:  # the answer holds the key: name the kind of failure only
            print(f"setup failed: {type(error).__name__}", file=sys.stderr)
            return self.reply(502, "Setup failed. Nothing was saved. Tell the session the setup failed.")
        if why is not None:
            print(f"setup refused: {why}", file=sys.stderr)
            return self.reply(409, f"Not saved: {html.escape(why)}.")
        self.server.finished = True
        print(f"saved: app id {app['id']}, slug {app['slug']}")
        install = f"{args.web}/apps/{urllib.parse.quote(app['slug'])}/installations/new"
        self.send_response(303)  # straight on to GitHub's install screen: one button less
        self.send_header("Location", install)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--org", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--public-url", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--notice", required=True, help="shown above the first button")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--wait", type=int, default=3600, help="seconds before giving up")
    p.add_argument("--web", default="https://github.com", help="for tests")
    p.add_argument("--api", default="https://api.github.com", help="for tests")
    args = p.parse_args(argv)
    args.public_url = args.public_url.rstrip("/")
    info = os.stat(args.out)
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        sys.exit("--out must be owned by this account with mode 700")
    if any(os.path.exists(os.path.join(args.out, n)) for n in (KEY_NAME, INFO_NAME)):
        sys.exit("--out already holds a key; nothing done")
    with Setup(("127.0.0.1", args.port), args) as server:
        server.timeout = 1
        print(f"open {args.public_url}/", flush=True)
        end = time.monotonic() + args.wait
        while not server.finished and time.monotonic() < end:
            server.handle_request()
        return 0 if server.finished else 1


if __name__ == "__main__":
    sys.exit(main())
