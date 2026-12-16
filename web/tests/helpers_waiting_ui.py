"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time

from conftest import CHAT_READY, NAME

# JS: the outbox answered in the page. `__box` is the server's list (a GET), `__posts` every POST; a cancel waits for `__answer(status, body)`
STUB = """(() => { window.__box = []; window.__posts = []; window.__netDown = false; const real = window.fetch;
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = (u, o) => {
    const url = String(u);
    if (!url.startsWith("api/outbox/")) return real(u, o);
    if (!o || o.method !== "POST") return Promise.resolve(json({ ok: true, messages: __box }));
    const body = JSON.parse(o.body);
    __posts.push({ url, body });
    if (window.__netDown) return Promise.reject(new TypeError("Failed to fetch"));
    if (url.endsWith("/cancel")) return new Promise((res) => { window.__answer = (status, answer) => { if (answer.messages) __box = answer.messages; res(json(answer, status)); }; });
    const now = Date.now(), m = { id: "p" + __posts.length, cid: body.cid, text: body.text, uploads: body.uploads, state: "queued", reason: null, error: "", created: now, updated: now };
    __box = [...__box, m];
    return Promise.resolve(json({ ok: true, message: m, messages: __box }));
  };
  return true; })()"""

STATUS = "document.querySelector('#send-status').textContent"


def msg(i: int, text: str, state: str = "queued", reason: str | None = None, uploads: tuple = (), error: str = "", age: int = 0) -> dict:
    now = int(time.time() * 1000) - age
    return {"id": f"m{i}", "cid": f"c{i}", "text": text, "uploads": list(uploads), "state": state, "reason": reason, "detail": "", "error": error,
            "created": now + i, "updated": now + i}


def opened(browser, served, stub: bool = True) -> None:
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(CHAT_READY)
    if stub:
        assert browser.evaluate(STUB)


def show(browser, *messages: dict) -> None:
    """The server's list is now `messages`, and the page is told."""
    browser.evaluate(f"window.__box = {json.dumps(list(messages))}; SalaWaiting.sync({json.dumps(NAME)}, __box, true); ''")


def settle(browser):
    """A headless Chromium without media codecs stalls the page for about a minute when a `<video>` first loads (nothing of ours: a bare
    page does it too); each call that waits out the 30 s is answered late, and the next one is matched by its id. Wait until it answers."""
    for _ in range(5):
        try:
            return browser.evaluate("1")
        except RuntimeError as e:
            if "did not answer" not in str(e):
                raise
    raise AssertionError("the page did not answer for 150 s")
