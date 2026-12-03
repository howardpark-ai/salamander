"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time
import urllib.request


def log_records(served) -> list[dict]:
    with urllib.request.urlopen(f"{served['url']}/api/debug/timing?raw=1&n=2000", timeout=5) as r:
        return [json.loads(ln) for ln in r.read().decode().splitlines() if ln]


def wait_log(served, pred, timeout: float = 8.0) -> list[dict]:
    t0 = time.monotonic()
    while True:
        recs = log_records(served)
        if pred(recs) or time.monotonic() - t0 > timeout:
            return recs
        time.sleep(0.1)
