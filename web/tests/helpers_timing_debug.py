"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time
import urllib.request


def parse_log(text: str) -> list[dict]:
    """The records in the served log text; a last line that does not parse is a half-written record and is left out.

    The server reads the file while a post may still be writing it, and it ends every line it serves with a newline,
    a half-written one included, so a newline cannot tell the two apart. The next read has the record whole.
    A line that does not parse anywhere else is real corruption and raises.
    (Split on "\n" only, as the server does: a record's strings may hold other line breaks.)
    """
    lines = [ln for ln in text.split("\n") if ln]
    recs = []
    for i, ln in enumerate(lines):
        try:
            recs.append(json.loads(ln))
        except json.JSONDecodeError:
            if i != len(lines) - 1:
                raise
    return recs


def log_records(served) -> list[dict]:
    with urllib.request.urlopen(f"{served['url']}/api/debug/timing?raw=1&n=2000", timeout=5) as r:
        return parse_log(r.read().decode())


def wait_log(served, pred, timeout: float = 8.0) -> list[dict]:
    t0 = time.monotonic()
    while True:
        recs = log_records(served)
        if pred(recs) or time.monotonic() - t0 > timeout:
            return recs
        time.sleep(0.1)
