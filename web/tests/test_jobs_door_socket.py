"""The socket in front of a second user's job command (job_door.py `--socket` and `send`, web/contrib/sala-job-door*).

No systemd, no sudo, no real unit: systemd is a thread that accepts on a real Unix socket and starts the door with the connection as its standard
input and output, as `Accept=yes` does; `sudo` is a script on PATH that records what it was asked. The page's own command line runs in `sh`.
Both users are this test's account. All names are invented; everything lives in the test's own locked temporary folder.
"""

from __future__ import annotations

import configparser
import fcntl
import os
import pathlib
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

import pytest

from sala_web import job_door as DOOR
from sala_web import jobs as JB

ROOT = pathlib.Path(__file__).resolve().parents[2]
ME = pwd.getpwuid(os.getuid()).pw_name
OWNER = "owner@example.test"
ASK = ["off", "swj", "--by", OWNER]


@pytest.fixture
def box(monkeypatch):
    """A peer machine: `.ask()` is the page's call, `.listen(login)` installs the socket, `.sala()` and `.sudo()` what was run."""
    # not tmp_path: a Unix socket's path has to stay under 108 bytes
    with tempfile.TemporaryDirectory(prefix="jobdoor-", dir="/tmp") as tmp:
        held = os.open(tmp, os.O_RDONLY)
        fcntl.flock(held, fcntl.LOCK_EX)
        d = pathlib.Path(tmp)
        sock, home = str(d / "door.sock"), d / "home"
        src = home / "salamander" / "web" / "src"
        shutil.copytree(ROOT / "web" / "src" / "sala_web", src / "sala_web", ignore=shutil.ignore_patterns("__pycache__", "static"))
        door = src / "sala_web" / "job_door.py"
        text = door.read_text()
        assert f'SOCKET = "{DOOR.SOCKET}"' in text
        door.write_text(text.replace(f'SOCKET = "{DOOR.SOCKET}"', f'SOCKET = "{sock}"'))
        for path, log in ((home / "salamander" / "bin" / "salamander", d / "sala.log"), (d / "fakebin" / "sudo", d / "sudo.log")):
            path.parent.mkdir(parents=True)
            path.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {log}\n')
            path.chmod(0o755)
        driver = d / "service.py"     # the door as systemd would start it, with the second user's home pointed into this folder
        driver.write_text(f"import sys, types\nsys.path.insert(0, {str(src)!r})\nfrom sala_web import job_door as D\n"
                          f"D.pwd.getpwuid = lambda uid: types.SimpleNamespace(pw_dir={str(home)!r}, pw_name='second', pw_uid=uid)\n"
                          "sys.exit(D.main(sys.argv[1:]))\n")
        monkeypatch.setattr(JB.JOB_DOOR, "SOCKET", sock)
        listeners, served = [], []

        class Box:
            def listen(self, login=ME):
                server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                server.bind(sock)
                server.listen()
                server.settimeout(0.05)
                stop = threading.Event()

                def accept():
                    while not stop.is_set():
                        try:
                            conn, _ = server.accept()
                        except TimeoutError:
                            continue
                        with conn:
                            conn.setblocking(True)
                            served.append(subprocess.run([sys.executable, "-I", str(driver), "--socket", login], stdin=conn, stdout=conn,
                                                         stderr=subprocess.PIPE, env={"PATH": "/usr/bin:/bin"}, timeout=30))

                thread = threading.Thread(target=accept)
                thread.start()
                listeners.append((server, stop, thread))

            def ask(self):
                def ssh(argv, timeout):
                    p = subprocess.run(["sh", "-c", argv[-1]], capture_output=True, text=True, timeout=timeout,
                                       env={"HOME": str(home), "PATH": f"{d / 'fakebin'}:/usr/bin:/bin"})
                    return p.returncode, p.stdout

                return JB.peer_act("peer", "off", "swj", OWNER, ssh, "second")

            def sala(self):
                return (d / "sala.log").read_text().splitlines() if (d / "sala.log").exists() else []

            def sudo(self):
                return (d / "sudo.log").read_text().splitlines() if (d / "sudo.log").exists() else []

            def refusals(self):
                for server, stop, thread in listeners:
                    stop.set()
                    thread.join(timeout=30)
                return [p.stderr.decode() for p in served]

        try:
            yield Box()
        finally:
            for server, stop, thread in listeners:
                stop.set()
                thread.join(timeout=30)
                server.close()
            os.close(held)


def test_with_the_socket_the_page_asks_through_it_and_never_calls_sudo(box):
    box.listen()
    state, rc, _ = box.ask()
    assert (state, rc) == ("ok", 0)
    assert box.sala() == [f"job off swj --by {OWNER}"] and box.sudo() == []


def test_without_the_socket_the_page_calls_sudo_as_before(box):
    box.ask()
    assert box.sudo() == [f"-n -u second {JB.DOOR} off swj --by {OWNER}"] and box.sala() == []


def test_the_socket_takes_nothing_from_another_account(box):
    other = "nobody" if ME != "nobody" else "root"
    box.listen(other)       # the unit names `other` as the login user; this account is the one connecting
    state, _, _ = box.ask()
    assert state == "older" and box.sala() == [] and box.sudo() == []
    assert box.refusals() == [f"sala-job-door: uid {os.getuid()} is not {other}\n"]


def one_request(monkeypatch, raw, login=ME):
    """serve() on a socketpair holding `raw`; (its status, what it would exec)."""
    ran = []
    monkeypatch.delenv("SUDO_USER", raising=False)
    monkeypatch.setattr(DOOR.os, "chdir", lambda path: None)
    monkeypatch.setattr(DOOR.os, "execve", lambda exe, args, env: ran.append((args, env)))
    ours, theirs = socket.socketpair()
    with ours, theirs:
        ours.sendall(raw)
        ours.shutdown(socket.SHUT_WR)
        kept = os.dup(0)
        before = os.umask(0o022)
        try:
            os.dup2(theirs.fileno(), 0)
            return DOOR.main(["--socket", login]), ran
        finally:
            os.umask(before)
            os.dup2(kept, 0)
            os.close(kept)


def test_a_request_on_the_socket_runs_the_job_command_and_names_who_connected(monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/somewhere")
    _, ran = one_request(monkeypatch, (" ".join(ASK) + "\n").encode())
    [(args, env)] = ran
    assert args[1:] == ["-m", "sala_web.jobs", "--act", *ASK]
    assert env["SUDO_USER"] == ME and "PYTHONPATH" not in env


@pytest.mark.parametrize("raw", [
    b"", b"\n", b"off swj --by x", b"off swj --by x\n\n", b"off swj --by x\noff swj --by y\n", b"off swj --by x more\n", b"off  swj --by x\n",
    b"off swj --by x \n", b"off swj --by x\r\n", b"restart swj --by x\n", b"off ../x --by x\n", b"off swj --as x\n", b"off swj --by x;id\n",
    b"off swj --by \xff\n", b"-c id\n", b"--socket root\n", b"send off swj --by x\n", b'["off", "swj", "--by", "x"]\n',
    b"PATH=/x off swj --by x\n", b"off swj --by " + b"x" * 300 + b"\n"])
def test_the_socket_refuses_anything_else_and_runs_nothing(monkeypatch, raw):
    assert one_request(monkeypatch, raw) == (2, [])


def test_the_socket_refuses_a_login_name_that_is_no_account(monkeypatch):
    assert one_request(monkeypatch, b"off swj --by x\n", login="no-such-account-here") == (2, [])


def test_the_socket_mode_is_closed_to_the_sudo_rule(monkeypatch):
    monkeypatch.setenv("SUDO_USER", ME)
    monkeypatch.setattr(DOOR.os, "execve", lambda *a: pytest.fail("ran " + repr(a)))
    assert DOOR.main(["--socket", ME]) == 2


def test_the_socket_mode_needs_a_socket_on_standard_input():
    p = subprocess.run([str(ROOT / "web" / "src" / "sala_web" / "job_door.py"), "--socket", ME], input="off swj --by x\n",
                       capture_output=True, text=True, timeout=30, env={})
    assert p.returncode == 2 and p.stdout == "" and "no request taken" in p.stderr


def test_the_client_sends_nothing_the_door_would_refuse(monkeypatch):
    monkeypatch.setattr(DOOR.socket, "socket", lambda *a, **k: pytest.fail("connected"))
    assert DOOR.main(["send", "off", "swj", "--by", "x\n"]) == 2
    assert DOOR.main(["send", "--socket", "root"]) == 2


def unit(name):
    ini = configparser.ConfigParser(interpolation=None)
    ini.optionxform = str
    ini.read_string((ROOT / "web" / "contrib" / name).read_text())
    return ini


def test_the_units_let_only_the_login_user_in_and_run_the_door_as_the_second():
    sock, service = unit("sala-job-door.socket")["Socket"], unit("sala-job-door@.service")["Service"]
    assert (sock["ListenStream"], sock["SocketUser"], sock["SocketGroup"], sock["SocketMode"]) == (DOOR.SOCKET, "@LOGIN_USER@", "root", "0600")
    assert (sock["Accept"], sock["RemoveOnStop"]) == ("yes", "yes")
    assert service["User"] == "@SECOND_USER@" and service["ExecStart"] == f"{JB.DOOR} --socket @LOGIN_USER@"
    assert (service["StandardInput"], service["StandardOutput"], service["StandardError"]) == ("socket", "socket", "journal")
    assert not {"Environment", "EnvironmentFile", "PassEnvironment"} & set(service)
