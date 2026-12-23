#!/usr/bin/python3 -I
"""The job command of a second user (the one whose jobs the Jobs page reads from a status file): switch or run one job of that user, nothing else.

Installed as root-owned `/usr/local/libexec/sala-job-door` and reached by one sudo rule that lets the login user run it as the second user
(web/readme, *Jobs of a second user*). It takes exactly `on|off|run NAME --by WHO`, refuses everything else, takes no setting from the caller's
environment and runs `sala_web.jobs --act` of the second user's `~/salamander`, where `sala job` resolves NAME against that user's own job list
and writes who and when in that user's job-switch.log, with the account that called through sudo beside WHO. Standard library only.
"""

import os
import pwd
import re
import resource
import sys

ACTIONS = ("on", "off", "run")
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,59}")     # jobs.py NAME_RE, matched in full
WHO_RE = re.compile(r"[A-Za-z0-9._%+@-]{1,100}")       # jobs.py WHO_RE, matched in full
PYTHON = "/usr/bin/python3"


def main(argv):
    if not (len(argv) == 4 and argv[0] in ACTIONS and NAME_RE.fullmatch(argv[1]) and argv[2] == "--by" and WHO_RE.fullmatch(argv[3])):
        print("usage: sala-job-door on|off|run NAME --by WHO", file=sys.stderr)
        return 2
    if os.getuid() == 0:
        print("sala-job-door: not as root: it switches the jobs of an ordinary user", file=sys.stderr)
        return 2
    if resource.getrlimit(resource.RLIMIT_FSIZE)[0] != resource.RLIM_INFINITY:     # the switch would happen and its log line would not
        print("sala-job-door: not under a file-size limit: the log line could be lost", file=sys.stderr)
        return 2
    os.umask(0o022)     # a caller's umask would make a log or folder its own user cannot write again
    me = pwd.getpwuid(os.getuid())
    env = {"HOME": me.pw_dir, "USER": me.pw_name, "LOGNAME": me.pw_name, "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
           "XDG_RUNTIME_DIR": f"/run/user/{me.pw_uid}", "PYTHONDONTWRITEBYTECODE": "1"}
    caller = os.environ.get("SUDO_USER", "")     # set by sudo itself, whatever the caller's environment held
    if WHO_RE.fullmatch(caller):
        env["SUDO_USER"] = caller
    os.chdir(os.path.join(me.pw_dir, "salamander", "web", "src"))
    os.execve(PYTHON, [PYTHON, "-m", "sala_web.jobs", "--act", *argv], env)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
