"""The jump host's account for the peer forward (contrib/peer-forward.py --sshd-config), tried against an sshd of the
test's own on loopback: the listed address is reached and a shell, a command, sftp, another address, a unix socket
and every listener on that side are refused. It runs unprivileged, so the account is the one running the test.
SALA_TEST_SSHD names a folder with sshd, sshd-session and sshd-auth; else the system's."""

from __future__ import annotations

import contextlib
import getpass
import os
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pytest

from test_peers import forward_module

HERE = os.environ.get("SALA_TEST_SSHD", "")
SSHD = Path(HERE, "sshd") if HERE else Path("/usr/sbin/sshd")
pytestmark = pytest.mark.skipif(not SSHD.is_file(), reason="needs sshd (openssh-server)")
HELLO = b"reached\n"


class Hello(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.sendall(HELLO)


@contextlib.contextmanager
def listening(kind, address):
    server = kind(address, Hello)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address
    finally:
        server.shutdown()
        server.server_close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Jump:
    """An sshd with the key line (`line=False`: the bare key) and, when `block`, the account's generated settings;
    `ssh()` is a client holding the forwarding key."""

    def __init__(self, top: Path, doc: dict, block: bool, line: bool = True):
        forward = forward_module()
        self.top, self.user, self.port = top, getpass.getuser(), free_port()
        for name in ("host", "key"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(top / name)], check=True)
        public = (top / "key.pub").read_text()
        (top / "keys").write_text(forward.authorized_line(doc, public) + "\n" if line else public)
        (top / "known").write_text(f"[127.0.0.1]:{self.port} " + (top / "host.pub").read_text())
        lines = [f"Port {self.port}", "ListenAddress 127.0.0.1", f"HostKey {top}/host",
                 f"PidFile {top}/pid", "UsePAM no",
                 "StrictModes no", "LogLevel VERBOSE", "Subsystem sftp internal-sftp"]  # fmt: skip
        if HERE:
            lines += [f"SshdSessionPath {HERE}/sshd-session", f"SshdAuthPath {HERE}/sshd-auth"]
        if block:
            text = forward.sshd_config(doc, self.user)
            assert forward.KEYS_FILE in text
            lines.append(
                text.replace(forward.KEYS_FILE, str(top / "keys"))
            )  # the one change: the test cannot write /etc
        else:
            lines.append(f"AuthorizedKeysFile {top}/keys")
        (top / "sshd_config").write_text("\n".join(lines) + "\n")

    def __enter__(self):
        self.log = open(self.top / "log", "w")
        self.proc = subprocess.Popen(
            [str(SSHD), "-D", "-e", "-f", str(self.top / "sshd_config")], stdout=self.log, stderr=self.log
        )
        for _ in range(100):
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", self.port), 1):
                return self
            time.sleep(0.05)
        self.__exit__()
        pytest.fail("sshd did not start: " + (self.top / "log").read_text())

    def __exit__(self, *exc):
        self.proc.terminate()
        self.proc.wait(timeout=10)
        self.log.close()

    def argv(self, *args: str, command: tuple = ()) -> list[str]:
        options = ["BatchMode=yes", "IdentitiesOnly=yes", "IdentityAgent=none", "StrictHostKeyChecking=yes",
                   f"UserKnownHostsFile={self.top}/known", "ExitOnForwardFailure=yes", "ConnectTimeout=10"]  # fmt: skip
        return ["ssh", "-F", "/dev/null", "-i", str(self.top / "key"), "-p", str(self.port),
                *(x for o in options for x in ("-o", o)),
                *args, f"{self.user}@127.0.0.1", *command]  # fmt: skip

    def ssh(self, *args: str, command: tuple = (), stdin: str = "") -> subprocess.CompletedProcess:
        done = subprocess.run(self.argv(*args, command=command), input=stdin.encode(), capture_output=True, timeout=30)
        self.skip_locked()
        return done

    def skip_locked(self) -> None:
        if "account is locked" in (self.top / "log").read_text():
            pytest.skip("this account is locked: an unprivileged sshd cannot sign it in")

    def through(self, target: str) -> bytes:
        """What a local forward to `target` (address:port, or a unix socket's path) gives: HELLO when it is let
        through, else nothing."""
        port = free_port()
        client = subprocess.Popen(
            self.argv("-N", "-L", f"127.0.0.1:{port}:{target}"), stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        try:
            for _ in range(200):
                try:
                    with socket.create_connection(("127.0.0.1", port), 10) as s:
                        got = b""
                        with contextlib.suppress(ConnectionResetError):
                            while chunk := s.recv(100):
                                got += chunk
                        return got
                except ConnectionRefusedError:
                    if client.poll() is not None:
                        self.skip_locked()
                        pytest.fail((self.top / "log").read_text())
                    time.sleep(0.05)
            pytest.fail("the forward never listened")
        finally:
            client.terminate()
            client.wait(timeout=10)


@pytest.fixture
def places():
    """(a short folder for sockets, the listed address, another address, a unix socket): three listeners that say
    HELLO."""
    with tempfile.TemporaryDirectory(prefix="pf-", dir="/tmp") as top:  # a unix socket's path is short
        unix = f"{top}/u.sock"
        with listening(socketserver.ThreadingTCPServer, ("127.0.0.1", 0)) as listed:
            with listening(socketserver.ThreadingTCPServer, ("127.0.0.1", 0)) as other:
                with listening(socketserver.ThreadingUnixStreamServer, unix):
                    yield Path(top), f"127.0.0.1:{listed[1]}", f"127.0.0.1:{other[1]}", unix


def doc_for(listed: str) -> dict:
    return {"peers": [{"name": "vm-a", "url": "https://127.0.0.1:18443", "forward": listed}]}


def test_the_account_forwards_to_the_listed_address_and_does_nothing_else(places):
    top, listed, other, unix = places
    ran, made = top / "ran", top / "r.sock"
    with Jump(top, doc_for(listed), block=True) as jump:
        assert jump.ssh("-W", listed).stdout == HELLO, (top / "log").read_text()
        assert jump.through(listed) == HELLO
        for attempt in (
            jump.ssh(command=(f"echo x > {ran}",)),
            jump.ssh("-tt", stdin=f"echo x > {ran}\nexit 0\n"),
            jump.ssh("-s", command=("sftp",)),
        ):
            assert attempt.returncode != 0 and not attempt.stdout.strip(), attempt
        assert not ran.exists()
        assert jump.ssh("-W", other).stdout == b"" and jump.through(other) == b""
        assert jump.through(unix) == b""
        for listener in (f"127.0.0.1:{free_port()}:{listed}", f"{made}:{listed}"):
            done = jump.ssh("-N", "-R", listener)
            assert done.returncode != 0 and b"forwarding failed" in done.stderr, done
        assert not made.exists()


def test_the_key_line_alone_lets_the_key_listen_on_a_unix_socket_there(places):
    """Why the account's block is needed: no authorized_keys option stops a remote unix-socket listener."""
    top, listed, other, unix = places
    made = top / "r.sock"
    with Jump(top, doc_for(listed), block=False) as jump:
        assert jump.through(other) == b""
        client = subprocess.Popen(
            jump.argv("-N", "-R", f"{made}:{listed}"), stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        try:
            for _ in range(100):
                if made.is_socket():
                    break
                time.sleep(0.05)
            assert made.is_socket(), (top / "log").read_text()
        finally:
            client.terminate()
            client.wait(timeout=10)


def test_the_refusals_above_can_see_what_is_let_through(places):
    """A bare key on the same sshd gets a shell, another address and a unix socket."""
    top, listed, other, unix = places
    with Jump(top, doc_for(listed), block=False, line=False) as jump:
        assert jump.ssh(command=("echo ran",)).stdout == b"ran\n", (top / "log").read_text()
        assert jump.through(other) == HELLO
        assert jump.through(unix) == HELLO


@pytest.mark.parametrize("account", ["root", "a b", "x\nPermitOpen any", "*", ""])
def test_the_block_names_one_plain_account(account):
    with pytest.raises(SystemExit):
        forward_module().sshd_config(doc_for("192.0.2.1:8443"), account)
