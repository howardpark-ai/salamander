"""The whole path against a local stand-in for GitHub: python3 -m unittest discover -s contrib/release-app"""
import contextlib
import io
import json
import os
import re
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import register

SECRET = "PEM-THAT-MUST-NOT-SHOW"


class FakeGitHub(BaseHTTPRequestHandler):
    owner = "acme"

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.dumps({"id": 7, "slug": "rel", "owner": {"login": self.server.owner}, "events": [],
                           "permissions": dict(register.PERMISSIONS, metadata="read"), "pem": SECRET,
                           "client_secret": SECRET, "webhook_secret": SECRET}).encode()
        self.send_response(201)
        self.end_headers()
        self.wfile.write(body)


@contextlib.contextmanager
def serving(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def get(url):
    try:
        with urllib.request.build_opener(NoRedirect).open(url, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.headers.get("Location") or e.read().decode()


class Register(unittest.TestCase):
    def run_setup(self, owner, state=None):
        github = HTTPServer(("127.0.0.1", 0), FakeGitHub)
        github.owner = owner
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as out, serving(github) as api, \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            args = SimpleNamespace(org="acme", name="rel", public_url="https://x.test/setup", out=out, notice="It can <push>.",
                                   web="https://github.test", api=api)
            with serving(register.Setup(("127.0.0.1", 0), args)) as base:
                page = get(base + "/setup/")[1]
                self.assertLess(page.index("<p>It can &lt;push&gt;.</p>"), page.index("<button"))
                self.assertNotIn("submit()", page)  # the person reads it: nothing moves on by itself
                real = re.search(r"new\?state=([\w-]+)", page).group(1)
                status, answer = get(f"{base}/setup/done?code=abc&state={state or real}")
            files = {n: (stat.S_IMODE(os.stat(os.path.join(out, n)).st_mode), open(os.path.join(out, n)).read())
                     for n in os.listdir(out)}
        self.assertNotIn(SECRET, page + answer + output.getvalue())
        return status, files

    def test_key_is_saved_closed_and_shown_nowhere(self):
        status, files = self.run_setup("acme")
        self.assertEqual(status, 303)
        self.assertEqual(files["private-key.pem"], (0o600, SECRET))
        self.assertEqual(json.loads(files["app.json"][1]), {"id": 7, "slug": "rel"})

    def test_wrong_state_saves_nothing(self):
        self.assertEqual(self.run_setup("acme", state="guess"), (403, {}))

    def test_app_of_another_account_is_not_saved(self):
        self.assertEqual(self.run_setup("someone-else"), (409, {}))


if __name__ == "__main__":
    unittest.main()
