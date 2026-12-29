#!/usr/bin/env python3
"""Run on the machine whose sessions another machine's screen is to show, from this machine's own checkout:

    python3 web/contrib/remote-read-install.py <public key file>

Puts one line for that key in ~/.ssh/authorized_keys: `restrict` and a forced command, so the key can ask
web/src/sala_web/remoteread.py for its two reads and can do nothing else. It makes no key. Run again, it replaces
its own line (a new key, a moved checkout) and leaves every other line as it was."""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

MARK = "sala-remote-read"
SCRIPT = Path(__file__).resolve().parent.parent / "src" / "sala_web" / "remoteread.py"
KEY_RE = re.compile(r"(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)) ([A-Za-z0-9+/]{16,}={0,3})(?: .*)?")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    if sys.version_info < (3, 12):
        print("python3 3.12 or newer is needed", file=sys.stderr)
        return 1
    lines = [x.strip() for x in Path(argv[1]).read_text(encoding="utf-8").splitlines() if x.strip()]
    key = KEY_RE.fullmatch(lines[0]) if len(lines) == 1 else None
    if not key:
        print("the file must hold exactly one public key", file=sys.stderr)
        return 1
    python = "/usr/bin/python3" if os.access("/usr/bin/python3", os.X_OK) else sys.executable
    if not SCRIPT.is_file() or not re.fullmatch(r"[A-Za-z0-9/._+-]+", f"{python}{SCRIPT}"):
        print("the checkout's path (or python's) has a character the forced command cannot hold", file=sys.stderr)
        return 1
    home = Path.home() / ".ssh"
    home.mkdir(mode=0o700, exist_ok=True)
    target = (home / "authorized_keys").resolve()
    old = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    kept = [x for x in old if not x.endswith(" " + MARK)]
    if any(key[2] in x.split() for x in kept if not x.lstrip().startswith("#")):
        # sshd takes the first line that holds a key: another one for it would give it more than these two reads
        print("that key is already authorized by another line; use a key made for this alone", file=sys.stderr)
        return 1
    line = f'restrict,command="{python} -I -X utf8 {SCRIPT}" {key[1]} {key[2]} {MARK}'
    fd, tmp = tempfile.mkstemp(prefix=".authorized_keys.", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("".join(x + "\n" for x in [*kept, line]))
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)
    print("unchanged" if old == [*kept, line] else "written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
