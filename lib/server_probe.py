#!/usr/bin/env python3
"""The watch on the web server from another machine (docs/web-server.md). A timer runs it.

Two reads of the status address: without the key it must answer 401 (the app is up and asks for one), with the key the status
must be fresh and healthy. Anything else, silence included, is raised with `salamander alert` (SALA_NOTIFY_CMD), once for each
new problem: the problem last raised is kept in a state file until the server is healthy again.

Settings, from the environment:
  SALA_PROBE_URL       the status address, https:// (http:// for this machine only)
  SALA_PROBE_KEY_FILE  the file that holds the read key
  SALA_PROBE_STATE     the state file (default ~/.local/state/salamander/server-probe.json)
  SALA_PROBE_MAX_AGE   seconds after which a status is stale (default 900)
  SALA_PROBE_TIMEOUT   seconds for one whole request, however slowly it is answered (default 30)
  SALA_PROBE_WAIT      seconds between the three looks a problem must survive, a restart taking a few (default 15)

Exit: 0 healthy, or unhealthy and raised; 1 the alert could not be sent (the next run sends it); 2 a setting is wrong.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LOOKS = 3
RESULT = re.compile(r"[a-z-]{1,30}")
UNIT = re.compile(r"(\*|[A-Za-z0-9_][A-Za-z0-9_.-]{0,60}@?)\.(service|socket|timer|target|path|mount|automount|swap|device|scope|slice)")
SALA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "bin", "salamander")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a redirect would carry the key to wherever it points
        return None


OPENER = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))  # no proxy sees the key


def _late(*_):
    raise TimeoutError


def get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
    """(status, body); status 0 is silence."""
    signal.signal(signal.SIGALRM, _late)
    # the whole request's deadline: a socket timeout starts again with every byte
    signal.setitimer(signal.ITIMER_REAL, float(os.environ.get("SALA_PROBE_TIMEOUT") or 30))
    try:
        with OPENER.open(urllib.request.Request(url, headers=headers), timeout=20) as r:
            return r.status, r.read(65536)
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, b""
    except Exception:  # whatever stops the read is silence: a reply that is no HTTP raises none of the usual ones
        return 0, b""
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def problems(url: str, key_file: str, max_age: float) -> list[str] | None:
    """What is wrong, in words that hold no value of this setup; [] is healthy. None is a deploy in progress with nothing else
    wrong: it says nothing about the problem raised before it."""
    code, _ = get(url, {})
    if code == 0:
        return ["no answer"]
    if code != 401:
        return [f"a request with no key was answered {code}, not 401"]
    try:
        with open(key_file, encoding="utf-8") as f:
            key = f.read().strip()
    except (OSError, UnicodeDecodeError):
        key = ""
    if not key:
        return ["the watching machine has no usable key file"]
    code, body = get(url, {"X-Sala-Status-Key": key})
    if code != 200:
        return ["no answer to the keyed read" if code == 0 else f"the keyed read was answered {code}"]
    try:
        doc = json.loads(body)
        checked = doc["checked"]
        if type(checked) is not int:
            raise TypeError("checked")
        age = time.time() - checked
        result, units = str(doc["result"]), [str(u) for u in doc["units_failed"]]
    except Exception:
        return ["the keyed read gave no status"]
    found = []
    if abs(age) > max_age:
        found.append("the status is stale: the update timer is not running")
    if result not in ("ok", "updating"):
        found.append("last update: " + clean(result, RESULT))
    if units:
        found.append("failed units: " + ", ".join(sorted(clean(u, UNIT) for u in units)[:10]))
    return None if not found and result == "updating" else found


def clean(word: str, shape: re.Pattern) -> str:
    """The server's text is posted only in the shape it should have: anything else, markup and addresses included, is one
    word."""
    return word if shape.fullmatch(word) else "unknown"


def main() -> int:
    url, key_file = os.environ.get("SALA_PROBE_URL", ""), os.environ.get("SALA_PROBE_KEY_FILE", "")
    parts = urllib.parse.urlsplit(url)
    local = parts.hostname in ("127.0.0.1", "::1", "localhost")
    if not key_file or not parts.hostname or not (parts.scheme == "https" or parts.scheme == "http" and local):
        print("server probe: SALA_PROBE_URL (https://) and SALA_PROBE_KEY_FILE must be set", file=sys.stderr)
        return 2
    state = os.path.expanduser(os.environ.get("SALA_PROBE_STATE") or "~/.local/state/salamander/server-probe.json")
    max_age = float(os.environ.get("SALA_PROBE_MAX_AGE") or 900)
    wait = float(os.environ.get("SALA_PROBE_WAIT") or 15)
    for look in range(LOOKS):
        try:
            found = problems(url, key_file, max_age)
        except Exception as e:  # a watch that dies raises nothing: any failure to read is a problem to raise
            print(f"server probe: {type(e).__name__}", file=sys.stderr)
            found = ["the server could not be read"]
        if not found:
            break
        if look < LOOKS - 1:
            time.sleep(wait)
    try:
        with open(state, encoding="utf-8") as f:
            raised = json.load(f)
    except (OSError, ValueError):
        raised = []
    if found is None:
        print("server probe: a deploy is in progress")
        return 0
    print("server probe: " + ("; ".join(found) or "healthy"))
    if found == raised:
        return 0
    if not found:
        os.remove(state)
        return 0
    if subprocess.run([SALA, "alert", "The web server is not healthy", *found], timeout=120).returncode:
        return 1
    os.makedirs(os.path.dirname(state) or ".", exist_ok=True)
    with open(state, "w", encoding="utf-8") as f:
        json.dump(found, f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
