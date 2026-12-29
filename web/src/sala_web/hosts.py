"""The machines whose sessions the page shows: `local` always, plus the remote hosts named in a settings file, reached over ssh.

The file is $SALA_HOSTS_FILE (sala's setting, as `sala_setting` reads it), else `hosts.toml` next to sala's config file:

    [[host]]
    name = "build"                      # shown on the page and carried by every action
    ssh = "build.example"               # ssh destination
    user = "dev"                        # optional
    key = "~/.ssh/build_key"            # optional
    known_hosts = "~/.ssh/known_build"  # optional; the host key must already be in it (or in ssh's own files)

No file means no remote host, and nothing here runs ssh. A remote command goes over one kept-open connection per host
(ssh's ControlMaster). A host that does not answer is left alone for a while (BACKOFF_S), so it costs one timeout, not one
per request."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import shlex
import signal
import subprocess
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .config import config_path, sala_setting

LOCAL = "local"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
FILE_ENV = "SALA_HOSTS_FILE"
CONNECT_TIMEOUT_S = 3
TIMEOUT_S = 6.0
BACKOFF_S = (2.0, 5.0, 15.0, 30.0, 60.0)
SSH_FAILED = 255  # ssh's own exit status: the connection, not the remote command

log = logging.getLogger("sala_web.hosts")


class HostError(RuntimeError):
    """A remote host could not be asked: unknown, unreachable, too slow, or in back-off."""


@dataclass(frozen=True)
class Host:
    name: str
    ssh: str = ""
    user: str = ""
    key: str = ""
    known_hosts: str = ""

    @property
    def is_local(self) -> bool:
        return self.name == LOCAL


LOCAL_HOST = Host(LOCAL)


def hosts_path() -> Path:
    set_to = sala_setting(FILE_ENV).strip()
    return Path(set_to).expanduser() if set_to else Path(config_path()).with_name("hosts.toml")


_cache: tuple[tuple[str, int, int], tuple[Host, ...]] | None = None


def _parse(path: Path) -> tuple[Host, ...]:
    try:
        rows = tomllib.loads(path.read_text(encoding="utf-8")).get("host", [])
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as e:
        log.warning("hosts file not read: %s", type(e).__name__)
        return ()
    out: dict[str, Host] = {}
    for n, row in enumerate(rows if isinstance(rows, list) else []):
        get = {k: str(row.get(k) or "").strip() for k in ("name", "ssh", "user", "key", "known_hosts")} \
            if isinstance(row, dict) else {}
        name, dest = get.get("name", ""), get.get("ssh", "")
        if (not NAME_RE.match(name) or name == LOCAL or name in out or not dest or dest.startswith("-")
                or any(c.isspace() for c in dest) or get["user"].startswith("-")):
            log.warning("hosts file: entry %d skipped (bad or repeated name, or bad ssh destination)", n + 1)
            continue
        out[name] = Host(name, dest, get["user"], get["key"], get["known_hosts"])
    return tuple(out.values())


def hosts() -> tuple[Host, ...]:
    """`local` first, then the configured hosts in the file's order. Read again when the file changes."""
    global _cache
    path = hosts_path()
    try:
        st = path.stat()
    except OSError:
        return (LOCAL_HOST,)
    stamp = (str(path), st.st_mtime_ns, st.st_size)
    if _cache is None or _cache[0] != stamp:
        _cache = (stamp, _parse(path))
    return (LOCAL_HOST, *_cache[1])


def remotes() -> tuple[Host, ...]:
    return hosts()[1:]


def get(name: str | None) -> Host:
    """The host of that name; "" and None are `local`. An unknown name is refused, never taken to be local."""
    if not name or name == LOCAL:
        return LOCAL_HOST
    for h in remotes():
        if h.name == name:
            return h
    raise HostError(f"unknown host {name!r}")


def _control_path() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or ""
    if not base or not os.path.isdir(base):
        base = f"/tmp/sala-ssh-{os.getuid()}"
        os.makedirs(base, mode=0o700, exist_ok=True)
        st = os.lstat(base)
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise HostError("the ssh control folder is not private")
    return os.path.join(base, "sala-ssh-%C")


def argv(host: Host, cmd: list[str], tty: bool = False) -> list[str]:
    """`cmd` as it is for `local`; for a remote host the ssh command line that runs it there, each word quoted for the
    remote shell. `tty` asks for a terminal (tmux attach)."""
    if host.is_local:
        return list(cmd)
    opts = ["ControlMaster=auto", f"ControlPath={_control_path()}", "ControlPersist=600", "BatchMode=yes",
            "StrictHostKeyChecking=yes", f"ConnectTimeout={CONNECT_TIMEOUT_S}", "ServerAliveInterval=5",
            "ServerAliveCountMax=2", "ForwardAgent=no", "ForwardX11=no", "ClearAllForwardings=yes",
            "PermitLocalCommand=no"]
    if host.known_hosts:
        opts.append(f"UserKnownHostsFile={os.path.expanduser(host.known_hosts)}")
    if host.key:
        opts.append("IdentitiesOnly=yes")
    out = ["ssh", "-tt" if tty else "-T"]
    for o in opts:
        out += ["-o", o]
    if host.key:
        out += ["-i", os.path.expanduser(host.key)]
    if host.user:
        out += ["-l", host.user]
    return [*out, "--", host.ssh, shlex.join(cmd)]


_down: dict[str, tuple[int, float]] = {}  # host name -> (failures in a row, monotonic time before which it is not tried)


def is_down(host: Host) -> bool:
    return time.monotonic() < _down.get(host.name, (0, 0.0))[1]


def failed(host: Host) -> None:
    n = _down.get(host.name, (0, 0.0))[0]
    _down[host.name] = (n + 1, time.monotonic() + BACKOFF_S[min(n, len(BACKOFF_S) - 1)])


def answered(host: Host) -> None:
    _down.pop(host.name, None)


def reset() -> None:
    """Forget every back-off and the cached file (tests)."""
    global _cache
    _cache = None
    _down.clear()


def _kill(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)


def _settle(host: Host, returncode: int, err: bytes) -> None:
    if host.is_local:
        return
    if returncode == SSH_FAILED:
        failed(host)
        raise HostError(f"{host.name} did not answer: {err.decode(errors='replace').strip()[-200:]}")
    answered(host)


def _refuse_down(host: Host) -> None:
    if not host.is_local and is_down(host):
        raise HostError(f"{host.name} is not answering")


async def run(host: Host, cmd: list[str], stdin: bytes | None = None, timeout: float = TIMEOUT_S) -> tuple[int, bytes, bytes]:
    """Run `cmd` on the host: (exit status, stdout, stderr). HostError when a remote host is in back-off, cannot be reached
    or takes longer than `timeout`; TimeoutError for a local command that does."""
    _refuse_down(host)
    proc = await asyncio.create_subprocess_exec(
        *argv(host, cmd), stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, start_new_session=not host.is_local)
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    except BaseException as e:
        if not host.is_local:
            _kill(proc.pid)
        else:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
        if isinstance(e, TimeoutError) and not host.is_local:
            failed(host)
            raise HostError(f"{host.name} did not answer in {timeout:g} s") from e
        raise
    _settle(host, proc.returncode, err)
    return proc.returncode, out, err


def run_sync(host: Host, cmd: list[str], stdin: bytes | None = None, timeout: float = TIMEOUT_S) -> tuple[int, bytes, bytes]:
    """`run` for code that is not async (the session listing, which runs in a thread)."""
    _refuse_down(host)
    with subprocess.Popen(argv(host, cmd), stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=not host.is_local) as proc:
        try:
            out, err = proc.communicate(stdin, timeout=timeout)
        except BaseException as e:
            if host.is_local:
                proc.kill()
            else:
                _kill(proc.pid)
            if isinstance(e, subprocess.TimeoutExpired) and not host.is_local:
                failed(host)
                raise HostError(f"{host.name} did not answer in {timeout:g} s") from e
            raise
    _settle(host, proc.returncode, err)
    return proc.returncode, out, err


def note(host: Host, verb: str, who: str) -> None:
    """One log line for a remote command run for a user's action: host, verb, who. Never a message's text."""
    if not host.is_local:
        log.warning("remote host=%s verb=%s who=%s", host.name, verb, re.sub(r"[^\w.@+-]", "_", who or "?")[:80])
