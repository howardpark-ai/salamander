"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import re


def _blocks(css: str):
    """(selector, body) of each style rule in `css`, the ones inside @media included, @keyframes left out."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    i, out = 0, []
    while i < len(css):
        j = css.find("{", i)
        if j < 0:
            break
        head = css[i:j].strip()
        depth, k = 1, j + 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        body = css[j + 1:k - 1]
        if head.startswith("@media"):
            out += _blocks(body)
        elif not head.startswith("@"):
            out.append((head, body))
        i = k
    return out


def set_status(served, browser, status: str) -> None:
    """The session's file says `status`, and the page reads it now."""
    for f in (served["settings"].claude_dir / "sessions").glob("*.json"):
        d = json.loads(f.read_text())
        d["status"] = status
        f.write_text(json.dumps(d))
    browser.evaluate("loadSessions().then(() => 1)")
