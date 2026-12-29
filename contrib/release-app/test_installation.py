"""The gate on where the App is installed, against a local stand-in for GitHub, and the switched-off install into an empty home."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import installation
import register

HERE = Path(__file__).resolve().parent
REPO = "acme/tool"
TOKEN = "installation-token-of-the-test"


class FakeGitHub(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/app/installations"):
            return self.reply(self.server.installs)
        names = self.server.reached
        self.reply({"total_count": len(names), "repositories": [{"full_name": n} for n in names]})

    def do_POST(self):
        self.reply({"token": TOKEN})


def installed(**changes):
    return dict({"id": 3, "account": {"login": "acme"}, "repository_selection": "selected", "suspended_at": None,
                 "permissions": dict(register.PERMISSIONS, metadata="read")}, **changes)


class Gate(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = temp.name
        subprocess.run(["openssl", "genrsa", "-out", f"{self.dir}/{register.KEY_NAME}", "2048"], check=True, capture_output=True)
        Path(self.dir, register.INFO_NAME).write_text('{"id": 7, "slug": "rel"}')
        self.github = HTTPServer(("127.0.0.1", 0), FakeGitHub)
        self.github.installs, self.github.reached = [installed()], [REPO]
        threading.Thread(target=self.github.serve_forever, daemon=True).start()
        self.addCleanup(self.github.server_close)
        self.addCleanup(self.github.shutdown)
        env = mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.dir})
        env.start()
        self.addCleanup(env.stop)

    def run_gate(self, *command, asked=""):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(asked)):
            code = installation.main([*command, "--repo", REPO, "--dir", self.dir,
                                      "--api", f"http://127.0.0.1:{self.github.server_port}"])
        self.assertNotIn(TOKEN, err.getvalue())
        return code, out.getvalue()

    def test_installed_on_the_one_repository_gives_a_token(self):
        self.assertEqual(self.run_gate("check")[0], 0)
        self.assertEqual(self.run_gate("token"), (0, TOKEN + "\n"))
        self.assertEqual(os.stat(f"{self.dir}/release-app.token").st_mode & 0o777, 0o600)

    def test_any_wider_installation_is_refused_and_the_kept_token_dropped(self):
        wider = {
            "a second repository": ([installed()], [REPO, "acme/other"]),
            "another repository": ([installed()], ["acme/other"]),
            "all repositories": ([installed(repository_selection="all")], [REPO]),
            "a second account": ([installed(), installed(id=4, account={"login": "else"})], [REPO]),
            "another account": ([installed(account={"login": "else"})], [REPO]),
            "not installed": ([], [REPO]),
            "more permissions": ([installed(permissions=dict(register.PERMISSIONS, administration="write"))], [REPO]),
        }
        for why, (installs, reached) in wider.items():
            with self.subTest(why):
                self.github.installs, self.github.reached = [installed()], [REPO]
                self.assertEqual(self.run_gate("check")[0], 0)
                self.github.installs, self.github.reached = installs, reached
                self.assertEqual(self.run_gate("check")[0], 1)
                self.assertEqual(self.run_gate("token"), (1, ""))

    def test_git_is_answered_for_the_one_repository_alone(self):
        asked = "protocol=https\nhost=github.com\npath={}\n"
        ours = self.run_gate("git-credential", "get", asked=asked.format(REPO + ".git"))
        self.assertEqual(ours, (0, f"username=x-access-token\npassword={TOKEN}\n"))
        self.assertEqual(self.run_gate("git-credential", "get", asked=asked.format("acme/other")), (0, ""))
        self.github.reached = [REPO, "acme/other"]
        os.unlink(f"{self.dir}/release-app.token")
        self.assertEqual(self.run_gate("git-credential", "get", asked=asked.format(REPO)), (1, "quit=true\n"))


class Install(unittest.TestCase):
    def test_it_installs_everything_switched_off(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        top = Path(temp.name)
        home, stubs = top / "home", top / "bin"
        (home / ".config/sala-member").mkdir(parents=True)
        (home / ".config/sala-member/Caddyfile").write_text(f"import {home}/.config/sala-member/routes/*.caddy\n")
        stubs.mkdir()
        (stubs / "systemctl").write_text(f'#!/bin/sh\necho "$*" >>"{top}/systemctl.log"\n')
        (stubs / "gh").write_text("#!/bin/sh\nexit 0\n")
        for stub in stubs.iterdir():
            stub.chmod(0o755)
        (top / "picker.py").write_text("")
        env = {"HOME": str(home), "PATH": f"{stubs}:{os.environ['PATH']}", "SALA_JOB_SYSTEMCTL": str(stubs / "systemctl")}
        command = [shutil.which("bash"), str(HERE / "install.sh"), "--repo", REPO, "--picker", str(top / "picker.py"), "--unit", "pick-ready"]
        units_dir = home / ".config/systemd/user"
        units_dir.mkdir(parents=True)
        tracked = top / "tracked-unit"  # as a unit that member/install.sh linked into the checkout
        tracked.write_text("tracked\n")
        for name in ("release-daily.service", "release-daily.timer", "pick-ready.service", "app-release-daily.service"):
            (units_dir / name).symlink_to(tracked)
        for _ in range(2):  # a second run gives the same result
            done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
        said = (top / "systemctl.log").read_text().split("\n")
        self.assertFalse([line for line in said if "enable" in line or "--now" in line or " start" in line])
        self.assertEqual(tracked.read_text(), "tracked\n")
        units = {p.name: p.read_text() for p in units_dir.iterdir() if not p.is_symlink()}
        # member/install.sh stops, disables or relinks units by name: none of ours may be one it names
        member = (HERE.parent / "member/install.sh").read_text()
        self.assertFalse([name for name in units if re.search(rf"(?<![\w-]){re.escape(name)}", member)])
        self.assertIn("Environment=PICK_READY_LIVE=no", units["pick-ready.service"])
        self.assertIn(f"installation.py check --repo {REPO}", units["pick-ready.service"])
        self.assertFalse([name for name, text in units.items() if "@" in text.replace("sala-job-failed@%n", "")])
        helper = subprocess.run(["git", "config", "--global", "--get-all", f"credential.https://github.com/{REPO}.helper"],
                                env=env, capture_output=True, text=True).stdout.split("\n")
        self.assertEqual(len(helper), 3)  # the empty reset, ours, and the last line end
        self.assertIn("installation.py", helper[1])

    def test_it_refuses_before_writing_anything(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        top = Path(temp.name)
        caddyfile = top / ".config/sala-member/Caddyfile"
        caddyfile.parent.mkdir(parents=True)
        imports = f"import {top}/.config/sala-member/routes/*.caddy\n"
        for name in ("picker.py", "a&b.py"):
            (top / name).write_text("")
        for why, text, picker in (("routes", "", "picker.py"), ("letters", imports, "a&b.py")):
            with self.subTest(why):
                caddyfile.write_text(text)
                done = subprocess.run([shutil.which("bash"), str(HERE / "install.sh"), "--repo", REPO, "--unit", "pick-ready",
                                       "--picker", str(top / picker)], env={"HOME": str(top), "PATH": os.environ["PATH"]},
                                      capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, 1)
                self.assertIn(why, done.stderr)
                self.assertFalse((top / ".local").exists() or (top / ".config/systemd").exists())


if __name__ == "__main__":
    unittest.main()
