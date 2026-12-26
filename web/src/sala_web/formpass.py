"""The pass the New session form's calls carry in place of the machine token, and the only thing a tap on a decision card is sent with (docs/stackshot-contracts.md, "A caller's own key").

sala keeps a key of its own for stackshot (`sala stackshot-key enroll`, lib/stackshot_key.py) and trades a signed claim for a pass that lasts ten minutes. The form's calls
(`POST /client/project-agent`, the color combos reads and writes) go with that pass where the machine token went. A tap on a decision card
(`POST /client/answer`, tapanswer.py) goes with a pass or not at all, and to a listed board with that board's own pass (`form-pass --board`).

The signing needs the `cryptography` package, which this app's own environment does not carry, so the pass is asked of lib/stackshot_key.py through the system python3
(`stackshot_key.py form-pass`, its answer read from a pipe: the pass is never on a command line, in a log, in a page or in an error text). The cache that script keeps
(a folder under $XDG_RUNTIME_DIR, mode 700) is shared with the shell side, so a pass traded by `sala spawn` serves this app too, and the other way round.

No key, a key still waiting, a server that says no, a missing script or package, a timeout = None here; the form's calls then use the machine token as they always did.
SALA_STACKSHOT_PASS=off skips the step (what the tests set); SALA_STACKSHOT_KEY_PY names the script (a test's stand-in).

`web=True` asks for a pass of the web server's own key (`--web`, the sender `sala-web`): the sign-in question's alone (signin_check.py). There is no machine token behind it."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

TIMEOUT = 20.0
OFF = ("off", "0", "no", "false")


def _script() -> Path | None:
    v = os.environ.get("SALA_STACKSHOT_KEY_PY")
    cands = [Path(v)] if v else [Path(__file__).resolve().parents[3] / "lib" / "stackshot_key.py", Path.home() / "salamander" / "lib" / "stackshot_key.py"]
    for p in cands:
        if p.is_file():
            return p
    return None


def _run(verb: str, base: str, board: str = "", web: bool = False) -> subprocess.CompletedProcess | None:
    script = _script()
    if script is None:
        return None
    env = dict(os.environ)
    args = ["python3", str(script), verb]
    if board:
        args += ["--board", board]   # the script reads that board's two addresses from boards.toml; STACKSHOT_URL names the home board only
    else:
        env["STACKSHOT_URL"] = base  # the claim's audience is the address this call goes to
    try:
        return subprocess.run([*args, *(["--web"] if web else [])], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=TIMEOUT, env=env, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def form_pass(base: str, board: str = "", web: bool = False) -> str | None:
    """A pass for a call to the server at `base` (the home board, or the listed board named `board`), or None. Blocking: run it where the call is made (a thread)."""
    if os.environ.get("SALA_STACKSHOT_PASS", "").strip().lower() in OFF:
        return None
    p = _run("form-pass", base, board, web)
    if p is None or p.returncode != 0:
        return None
    pw = p.stdout.decode("ascii", "replace").strip()
    return pw if pw.startswith("ssp_") and pw.isprintable() and " " not in pw else None


def forget(base: str, board: str = "", web: bool = False) -> None:
    """The server refused the pass (a restart of the server ends every pass): drop the cached one so the next call trades again."""
    _run("forget-pass", base, board, web)
