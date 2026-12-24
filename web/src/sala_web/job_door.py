#!/usr/bin/python3 -I
"""The job command of a second user (the one whose jobs the Jobs page reads from a status file): switch or run one job of that user, nothing else.

Installed as root-owned `/usr/local/libexec/sala-job-door` and reached in one of two ways (web/readme, *Jobs of a second user*):

    the socket   web/contrib/sala-job-door.socket, which only the login user can open. systemd starts sala-job-door@.service as the second
                 user for each connection, with the connection as standard input and output: `sala-job-door --socket LOGIN`.
    a sudo rule  that lets the login user run it as the second user (the older way, for a machine without the socket).

Either way it takes exactly `on|off|run NAME --by WHO`, refuses everything else, takes no setting from the caller's environment and runs
`sala_web.jobs --act` of the second user's `~/salamander`, where `sala job` resolves NAME against that user's own job list and writes who and
when in that user's job-switch.log, with the account that called beside WHO. `send` is the login user's end of the socket. Standard library only.
"""

import os
import pwd
import re
import resource
import socket
import struct
import sys
import time

ACTIONS = ("on", "off", "run")
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,59}")     # jobs.py NAME_RE, matched in full
WHO_RE = re.compile(r"[A-Za-z0-9._%+@-]{1,100}")       # jobs.py WHO_RE, matched in full
PYTHON = "/usr/bin/python3"
SOCKET = "/run/sala-job-door.sock"     # sala-job-door.socket's ListenStream=
USAGE = "usage: sala-job-door on|off|run NAME --by WHO"
REQUEST_MAX = 256       # bytes: the longest request the checks allow is under 200
ANSWER_MAX = 65536
READ_SECONDS = 10       # for the whole request
SEND_SECONDS = 70       # jobs.py SWITCH_TIMEOUT and some


def refuse(why):
    print(why, file=sys.stderr)
    return 2


def allowed(argv):
    return len(argv) == 4 and argv[0] in ACTIONS and NAME_RE.fullmatch(argv[1]) and argv[2] == "--by" and WHO_RE.fullmatch(argv[3])


def act(argv, caller):
    """Become `sala_web.jobs --act`, in an environment made here. `caller` is the account that asked, for the log."""
    if not allowed(argv):
        return refuse(USAGE)
    if os.getuid() == 0:
        return refuse("sala-job-door: not as root: it switches the jobs of an ordinary user")
    if resource.getrlimit(resource.RLIMIT_FSIZE)[0] != resource.RLIM_INFINITY:     # the switch would happen and its log line would not
        return refuse("sala-job-door: not under a file-size limit: the log line could be lost")
    os.umask(0o022)     # a caller's umask would make a log or folder its own user cannot write again
    me = pwd.getpwuid(os.getuid())
    env = {"HOME": me.pw_dir, "USER": me.pw_name, "LOGNAME": me.pw_name, "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
           "XDG_RUNTIME_DIR": f"/run/user/{me.pw_uid}", "PYTHONDONTWRITEBYTECODE": "1"}
    if WHO_RE.fullmatch(caller):
        env["SUDO_USER"] = caller       # the name lib/unitjob.py logs as `caller`, whichever way it came in
    os.chdir(os.path.join(me.pw_dir, "salamander", "web", "src"))
    os.execve(PYTHON, [PYTHON, "-m", "sala_web.jobs", "--act", *argv], env)


def serve(login):
    """One connection of the socket, on standard input: act for it only when the kernel says `login` opened it."""
    if "SUDO_USER" in os.environ:       # the sudo rule grants the four arguments and nothing more
        return refuse("sala-job-door: --socket is for the socket's service, not for sudo")
    try:
        uid = pwd.getpwnam(login).pw_uid
        with socket.socket(fileno=os.dup(0)) as conn:
            if conn.family != socket.AF_UNIX:
                return refuse("sala-job-door: standard input is not the socket")
            peer = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))[1]
            if peer != uid:
                return refuse(f"sala-job-door: uid {peer} is not {login}")
            data, end = b"", time.monotonic() + READ_SECONDS
            while len(data) <= REQUEST_MAX:
                conn.settimeout(max(end - time.monotonic(), 0.001))
                got = conn.recv(REQUEST_MAX + 1)
                if not got:
                    break
                data += got
            conn.settimeout(None)       # the answer is written to this same connection
    except (OSError, KeyError) as e:
        return refuse(f"sala-job-door: {type(e).__name__}: no request taken")
    if len(data) > REQUEST_MAX or not data.endswith(b"\n"):
        return refuse(USAGE)
    return act(data[:-1].decode("ascii", "replace").split(" "), login)


def send(argv):
    """The login user's end: one request down the socket, the door's answer on standard output; 1 when there is none."""
    if not allowed(argv):
        return refuse(USAGE)
    answer = b""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(SEND_SECONDS)
            s.connect(SOCKET)
            s.sendall((" ".join(argv) + "\n").encode("ascii"))
            s.shutdown(socket.SHUT_WR)
            while len(answer) < ANSWER_MAX and (got := s.recv(ANSWER_MAX)):
                answer += got
    except OSError as e:
        print(f"sala-job-door: {SOCKET}: {type(e).__name__}", file=sys.stderr)
        return 1
    sys.stdout.write(answer.decode("utf-8", "replace"))
    return 0 if answer else 1


def main(argv):
    if len(argv) == 2 and argv[0] == "--socket":
        return serve(argv[1])
    if argv[:1] == ["send"]:
        return send(argv[1:])
    return act(argv, os.environ.get("SUDO_USER", ""))     # set by sudo itself, whatever the caller's environment held


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
