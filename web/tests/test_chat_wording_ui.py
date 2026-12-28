"""The chat page words a failure itself, in the screen's language, and says what is known.

The wake band and the status line under the composer never show the server's English. A failed "!"
command says why when the server clearly refused it, and "could not confirm" only when the outcome is
unknown. Drawn in a headless Chromium (conftest.py: `served`, `browser`) and skipped without one.
"""

from __future__ import annotations

import json
import re

import pytest

from conftest import CHAT_READY, NAME
from helpers_board_items_ui import wait_for
from helpers_i18n_browser import choose
from helpers_question_card_ui import choice, serve_card
from helpers_sleeper_transcript import open_sleeper, readable  # noqa: F401
from helpers_sleeping_sessions import NAME as SLEEPER, slept, wake  # noqa: F401
from helpers_waiting_ui import msg, opened, show
from test_i18n import KO
from test_image_shrink import start

HANGUL = re.compile("[\uac00-\ud7a3]")
ENGLISH = "zebra quartz words of the server"
STATUS = "document.querySelector('#send-status').textContent"
BAND = "document.querySelector('#sleep-band').textContent"
RETRY_KO = "\ub2e4\uc2dc \uc2dc\ub3c4"
NOT_SENT_KO = "\ubcf4\ub0b4\uc9c0 \ubabb"
CONFIRM_KO = "\uba85\ub839\uc774 \uc2e4\ud589\ub410\ub294\uc9c0 \ud655\uc778\ud558\uc9c0 \ubabb\ud588\uc5b4\uc694."

# requests whose URL holds `part` are answered here: a status and a JSON body, or no answer at all (status 0)
ANSWER = """(() => { const real = window.fetch;
  window.fetch = (u, o) => !String(u).includes(PART) || (ONLY && (o || {}).method !== "POST") ? real(u, o)
    : CODE === 0 ? Promise.reject(new TypeError("Failed to fetch"))
    : Promise.resolve(new Response(BODY, { status: CODE, headers: { "Content-Type": "application/json" } }));
  return true; })()"""


def answering(browser, part: str, status: int, body: dict | str | None = None, post_only: bool = True) -> None:
    raw = body if isinstance(body, str) else json.dumps(body or {})
    script = ANSWER.replace("PART", json.dumps(part)).replace("ONLY", "true" if post_only else "false")
    assert browser.evaluate(script.replace("CODE", str(status)).replace("BODY", json.dumps(raw)))


def worded(text: str) -> None:
    assert HANGUL.search(text) and ENGLISH not in text, text


def ko(key: str, **values: object) -> str:
    """The Korean catalog's line, which must exist."""
    text = KO.get(key, "")
    assert text, key
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


# ── the wake band ───────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("post", [
    (409, {"ok": False, "code": "refused", "error": ENGLISH}),
    (502, {"ok": False, "code": "error", "error": ENGLISH}),
    (0, None),
    "the queued operation fails",
], ids=["refused", "error", "no-answer", "op-failed"])
def test_a_failed_wake_is_worded_by_the_page(readable, wake, browser, post):
    open_sleeper(browser, readable)
    choose(browser, "ko")
    if isinstance(post, str):
        wake.mode("queued")
        wake.op("stuck", ENGLISH)
    else:
        answering(browser, "api/wake", *post)
    browser.evaluate("document.querySelector('#sleep-band .wake-btn').click()")
    assert wait_for(browser, "document.querySelector('#sleep-band').classList.contains('failed')", 20.0)
    korean = browser.evaluate(BAND)
    worded(korean)
    choose(browser, "en")
    assert wait_for(browser, f"{BAND}.includes('Could not wake')", 20.0), browser.evaluate(BAND)
    english = browser.evaluate(BAND)
    assert ENGLISH not in english and not HANGUL.search(english), english


# ── the status line under the composer ──────────────────────────────────────────────────────────────────────
def test_a_send_now_refusal_the_page_has_no_words_for(served, browser):
    opened(browser, served)
    choose(browser, "ko")
    show(browser, msg(1, "one more thing", "queued"))
    answering(browser, "/send-now", 409, {"ok": False, "code": "notYetKnown", "error": ENGLISH})
    browser.evaluate("document.querySelector('#chat button.send-now').click()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    worded(browser.evaluate(STATUS))


@pytest.mark.parametrize("status", [404, 409, 502, 0])
def test_a_question_cards_answer_that_did_not_go(served, browser, status):
    serve_card(browser, choice())
    opened(browser, served, stub=False)
    choose(browser, "ko")
    assert wait_for(browser, "!!document.querySelector('.q-card button.q-opt')", 20.0)
    answering(browser, "/dialog", status, {"ok": False, "error": ENGLISH})
    browser.evaluate("document.querySelector('.q-card button.q-opt').click()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    line = browser.evaluate(STATUS)
    worded(line)
    assert not re.search(r"[A-Za-z]{4,}", line), line


@pytest.mark.parametrize("status", [413, 415, 507, 500])
def test_an_image_the_server_refuses(served, browser, status):
    start(served, browser)
    choose(browser, "ko")
    answering(browser, "api/upload", status, {"ok": False, "error": ENGLISH})
    browser.evaluate("(async () => feed(await makeImage(40, 40, 'gradient', 'image/png', 'a.png')))()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    worded(browser.evaluate(STATUS))


@pytest.mark.parametrize("status", [413, 507])
def test_a_file_the_server_refuses(served, browser, status):
    start(served, browser)
    choose(browser, "ko")
    # a file goes up in an XMLHttpRequest, for its progress
    browser.evaluate("""window.XMLHttpRequest = class {
      upload = {}; open() {} setRequestHeader() {} abort() {}
      send() { this.status = CODE; this.responseText = BODY; setTimeout(() => this.onload(), 0); } }; ''"""
                     .replace("CODE", str(status))
                     .replace("BODY", json.dumps(json.dumps({"ok": False, "error": ENGLISH}))))
    browser.evaluate("(async () => feed(new File(['x'], 'a.txt', { type: 'text/plain' })))()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    worded(browser.evaluate(STATUS))
    worded(browser.evaluate("document.querySelector('#chips .chip').textContent"))


# ── a "!" command that failed ───────────────────────────────────────────────────────────────────────────────
def failed_bang(browser, status: int, body: dict | str | None) -> dict:
    """The failed bubble of a "!" command whose send got this answer."""
    answering(browser, "/send", status, body)
    name = json.dumps(NAME)
    browser.evaluate(f"{{ const p = {{ id: ++pendingSeq, session: {name}, text: '! ls', status: 'sending', "
                     "sentAt: Date.now(), images: [] }; state.pending.push(p); redrawPending(p); "
                     "document.querySelector('#chat').append(p.node); deliver(p); window.__p = p; } ''")
    assert wait_for(browser, "__p.status === 'failed'", 10.0)
    return browser.evaluate("({ note: __p.node.querySelector('.note.err').textContent, "
                            "buttons: [...__p.node.querySelectorAll('.note-actions button')]"
                            ".map((b) => b.textContent) })")


REFUSED = [(404, "notLive"), (409, "noPane"), (409, "dialog"), (409, "noInput"), (409, "inputBox"), (409, "notTaken"),
           (400, "fileMissing"), (401, None)]


def test_a_refused_bang_command_says_why_and_offers_no_retry(served, browser):
    opened(browser, served)
    choose(browser, "ko")
    notes = {}
    for status, why in REFUSED:
        got = failed_bang(browser, status, {"ok": False, "error": ENGLISH, **({"why": why} if why else {})})
        worded(got["note"])
        assert CONFIRM_KO not in got["note"] and RETRY_KO not in got["note"] and len(got["buttons"]) == 2, (why, got)
        notes[why] = got["note"]
    assert len(set(notes.values())) == len(REFUSED), notes


@pytest.mark.parametrize("answer", [
    (502, {"ok": False, "error": ENGLISH, "why": "tmux"}),
    (502, "<html>bad gateway</html>"),
    (500, {"ok": False, "error": ENGLISH}),
    (0, None),
], ids=["tmux", "proxy", "server-error", "no-answer"])
def test_a_bang_command_with_an_unknown_outcome_says_it_could_not_confirm(served, browser, answer):
    opened(browser, served)
    choose(browser, "ko")
    got = failed_bang(browser, *answer)
    assert got["note"].startswith(CONFIRM_KO), got


# ── two Korean lines ────────────────────────────────────────────────────────────────────────────────────────
def test_two_failed_row_lines_read_as_not_sent_and_without_a_gap(served, browser):
    opened(browser, served)
    note = "document.querySelector('#chat > .msg.local.failed .note.err').textContent"
    for lang in ("en", "ko"):
        choose(browser, lang)
        # a row from the server's list carries no status code
        show(browser, {**msg(1, "hello", "failed", error=ENGLISH), "why": "noReason"})
        line = browser.evaluate(note)
        assert "  " not in line, line
    assert line.count("\ubcf4\ub0b4") == 1 and NOT_SENT_KO in line, line   # "send" once
    show(browser, {**msg(1, "hello", "failed", error=ENGLISH), "why": "takeBackUnread", "updated": 99})
    assert NOT_SENT_KO in browser.evaluate(note)


# ── the reason the server's code names, and its number ──────────────────────────────────────────────────────
@pytest.mark.parametrize("answer, key", [
    ({"why": "noConversation"}, "noConversation"),
    ({"why": "otherMachine", "machine": "demo-box"}, "otherMachine"),
    ("the queued operation fails", "notResumed"),
], ids=["refused", "other-machine", "op-failed"])
def test_a_failed_wake_keeps_the_servers_reason(readable, wake, browser, answer, key):
    open_sleeper(browser, readable)
    choose(browser, "ko")
    if isinstance(answer, str):
        wake.mode("queued")
        wake.op("stuck", "salamander wake demo-sleeper exited 1: marker off, not resumed")
    else:
        answering(browser, "api/wake", 409, {"ok": False, "code": "refused", "error": ENGLISH, **answer})
    browser.evaluate("document.querySelector('#sleep-band .wake-btn').click()")
    assert wait_for(browser, "document.querySelector('#sleep-band').classList.contains('failed')", 20.0)
    assert ko("app.sleeping.why." + key, machine="demo-box") in browser.evaluate(BAND), browser.evaluate(BAND)


def test_a_refused_image_says_the_limit(served, browser):
    start(served, browser)
    choose(browser, "ko")
    answering(browser, "api/upload", 413, {"ok": False, "error": ENGLISH, "code": "imageTooBig",
              "limit": 2 * 1024 * 1024})
    browser.evaluate("(async () => feed(await makeImage(40, 40, 'gradient', 'image/png', 'a.png')))()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    line = browser.evaluate(STATUS)
    assert ko("app.up.server.imageLimit", limit="2 MB") in line, line


def test_a_refused_file_says_the_limit(served, browser):
    start(served, browser)
    choose(browser, "ko")
    body = json.dumps({"ok": False, "error": ENGLISH, "code": "fileTooBig", "limit": 3 * 1024 * 1024})
    browser.evaluate("""window.XMLHttpRequest = class {
      upload = {}; open() {} setRequestHeader() {} abort() {}
      send() { this.status = 413; this.responseText = BODY;
              setTimeout(() => this.onload(), 0); } }; ''""".replace("BODY", json.dumps(body)))
    browser.evaluate("(async () => feed(new File(['x'], 'a.txt', { type: 'text/plain' })))()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    line = browser.evaluate(STATUS)
    assert ko("app.up.server.fileLimit", limit="3 MB") in line, line


def test_a_question_cards_refusal_keeps_the_servers_reason(served, browser):
    serve_card(browser, choice())
    opened(browser, served, stub=False)
    choose(browser, "ko")
    assert wait_for(browser, "!!document.querySelector('.q-card button.q-opt')", 20.0)
    answering(browser, "/dialog", 409, {"ok": False, "error": ENGLISH, "code": "noQuestion"})
    browser.evaluate("document.querySelector('.q-card button.q-opt').click()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    assert browser.evaluate(STATUS) == ko("app.st.cardFail", why=ko("app.st.card.why.noQuestion"))


# ── the Stop note of a running "!" command ──────────────────────────────────────────────────────────────────
NOTE = "document.querySelector('#live-bang .live-note').textContent"


@pytest.mark.parametrize("status, code, key", [
    (409, "notRunning", "app.live.why.notRunning"),
    (502, "tmux", "app.live.why.tmux"),
    (500, None, "app.live.failed"),
    (0, None, "app.live.unreachable"),
], ids=["not-running", "tmux", "unknown", "no-answer"])
def test_a_stop_that_did_not_go(served, browser, status, code, key):
    opened(browser, served)
    choose(browser, "ko")
    answering(browser, "/stop", status, {"ok": False, "error": ENGLISH, **({"code": code} if code else {})})
    browser.evaluate("applyLive({ running: true, text: 'x', command: 'sleep 9' }); "
                     "document.querySelector('#live-bang .live-stop').click(); ''")
    stopping = ko("app.live.stopping")
    assert wait_for(browser, f"{NOTE} !== '' && {NOTE} !== {json.dumps(stopping)}", 10.0)
    line = browser.evaluate(NOTE)
    assert line == ko(key, status=status) and "Failed to fetch" not in line, line


def test_an_image_upload_that_loses_the_connection_is_said_in_the_pages_words(served, browser):
    start(served, browser)
    choose(browser, "ko")
    answering(browser, "api/upload", 0)
    browser.evaluate("(async () => feed(await makeImage(40, 40, 'gradient', 'image/png', 'a.png')))()")
    assert wait_for(browser, f"{STATUS} !== ''", 10.0)
    line = browser.evaluate(STATUS)
    assert line == ko("app.up.imgFailed", msg=ko("app.up.lost")) and "Failed to fetch" not in line, line


# ── messages held behind one that failed ────────────────────────────────────────────────────────────────────
def test_a_message_held_behind_a_failed_one_says_it_was_not_sent(served, browser):
    opened(browser, served)
    choose(browser, "ko")
    answering(browser, "/send", 502, {"ok": False, "error": ENGLISH, "why": "tmux"})
    name = json.dumps(NAME)
    browser.evaluate(f"""{{ window.__held = ['first', '! ls', 'third'].map((text) => {{
        const p = {{ id: ++pendingSeq, session: {name}, text, status: 'held', sentAt: Date.now(), images: [] }};
        state.pending.push(p); redrawPending(p); document.querySelector('#chat').append(p.node); return p; }});
      releaseHeld({name}); }} ''""")
    assert wait_for(browser, "__held.every((p) => p.status === 'failed')", 20.0)
    notes = browser.evaluate("__held.map((p) => p.node.querySelector('.note.err').textContent)")
    assert notes[0] == ko("app.pend.why.tmux"), notes
    assert CONFIRM_KO not in notes[1], notes     # it was never sent, so nothing about it is in doubt
    assert notes[1] == ko("app.pend.why.bang.behind"), notes
    assert notes[2] == notes[0], notes     # an ordinary held message shows the reason of the one it waited on


# ── a held message that was being sent when the page was reloaded ───────────────────────────────────────────
def test_a_held_message_in_flight_at_a_reload_is_never_said_to_be_unsent(served, browser):
    opened(browser, served)
    choose(browser, "ko")
    browser.evaluate("""{ for (const [text, status] of [['! in flight', 'sending'], ['in flight', 'sending'],
                                  ['! waiting', 'held'], ['waiting', 'held']])
        state.pending.push({ id: ++pendingSeq, session: 'demo-gone', text, status, hold: true,
                             sentAt: Date.now(), images: [] });
      const drawn = state.pending.splice(0);
      state.pending = drawn; persistHeld(); state.pending = [];
      restoreHeld(new Set()); persistHeld(); state.pending = [];      // a second reload keeps what the first one knew
      restoreHeld(); } ''""")
    assert wait_for(browser, "state.pending.length === 4 && state.pending.every((p) => p.status === 'failed')", 20.0)
    notes = browser.evaluate(
        "state.pending.map((p) => [p.text, p.node.querySelector('.note.err').textContent])")
    assert dict(notes) == {"! in flight": ko("app.pend.why.bang"), "in flight": ko("app.pend.unsure"),
                           "! waiting": ko("app.pend.why.bang.notLive"), "waiting": ko("app.pend.why.notLive")}, notes


# ── a held message across a real reload: what the new page sends ────────────────────────────────────────────
# the page's POSTs to the send route are recorded and answered here: a status and a JSON body, or never (status 0)
SENDS = """(() => { window.__posts = []; const real = window.fetch;
  window.fetch = (u, o) => !String(u).endsWith("/send") || (o || {}).method !== "POST" ? real(u, o)
    : (__posts.push(JSON.parse(o.body).text), CODE === 0 ? new Promise(() => {})
      : Promise.resolve(new Response(BODY, { status: CODE, headers: { "Content-Type": "application/json" } })));
  return true; })()"""
FAILED = "state.pending.length > 0 && state.pending.every((p) => p.status === 'failed')"
NOTES = "state.pending.map((p) => p.node.querySelector('.note.err').textContent)"


def sends(status: int, body: dict | None = None) -> str:
    return SENDS.replace("CODE", str(status)).replace("BODY", json.dumps(json.dumps(body or {})))


def release_then_reload(served, browser, texts: list[str], first: str, after: str) -> None:
    """Hold `texts` for the live session, let the first one go out (answered by `first`), and reload.
    The new page's sends are answered by `after`."""
    opened(browser, served, stub=False)
    assert browser.evaluate(first)
    browser.evaluate(f"""{{ for (const text of {json.dumps(texts)}) {{
        const p = {{ id: ++pendingSeq, session: {json.dumps(NAME)}, text, status: 'held', hold: true,
                     sentAt: Date.now(), images: [] }};
        state.pending.push(p); redrawPending(p); }}
      persistHeld(); releaseHeld({json.dumps(NAME)}); }} ''""")
    assert wait_for(browser, "__posts.length === 1", 20.0)
    browser.evaluate("new Promise((r) => setTimeout(r, 500))")     # an answer, when there is one, has been taken
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": after})
    browser.reload(CHAT_READY)


def test_a_shell_command_in_flight_at_a_reload_is_not_sent_again(served, browser):
    release_then_reload(served, browser, ["! touch made", "! ls", "then this"], sends(0), sends(200, {"ok": True}))
    assert wait_for(browser, f"__posts.length > 0 || ({FAILED})", 30.0)
    assert browser.evaluate("__posts") == []
    keys = ["app.pend.why.bang", "app.pend.why.bang.behind", "app.pend.why.other"]
    assert browser.evaluate(NOTES) == browser.evaluate(f"{json.dumps(keys)}.map((k) => tl(k))")


def test_a_shell_command_out_at_a_reload_is_unconfirmed_while_its_session_sleeps(readable, wake, browser):
    open_sleeper(browser, readable)
    kept = [{"text": "! touch made", "at": 0, "images": [], "tried": True}, {"text": "! ls", "at": 0, "images": []}]
    stored = json.dumps({SLEEPER: {"op": "", "msgs": kept}})
    browser.evaluate(f"localStorage.setItem('salaweb.held', {json.dumps(stored)}); ''")
    browser.reload()
    assert wait_for(browser, FAILED, 30.0), browser.evaluate("state.pending.map((p) => [p.text, p.status])")
    keys = ["app.pend.why.bang", "app.pend.why.bang.behind"]
    assert wait_for(browser, "state.pending.every((p) => p.node.isConnected)", 20.0)
    assert browser.evaluate(NOTES) == browser.evaluate(f"{json.dumps(keys)}.map((k) => tl(k))")


def test_a_command_still_waiting_for_the_input_box_at_a_reload_is_sent(served, browser):
    not_ready = sends(409, {"ok": False, "noInputBox": True, "why": "noInput"})
    release_then_reload(served, browser, ["! once"], not_ready, sends(200, {"ok": True}))
    assert wait_for(browser, "__posts.length > 0", 30.0), browser.evaluate("state.pending.map((p) => p.status)")
    assert browser.evaluate("__posts") == ["! once"]


def test_a_resend_refused_for_a_full_box_does_not_say_nothing_was_sent(served, browser):
    full = sends(409, {"ok": False, "error": ENGLISH, "boxText": "left over"})
    release_then_reload(served, browser, ["in flight"], sends(0), full)
    assert wait_for(browser, FAILED, 30.0)
    assert browser.evaluate(NOTES) == [browser.evaluate("tl('app.pend.unsureBox')")]
    assert browser.evaluate("document.querySelector('#chat .msg.local .box-text').textContent") == "left over"
    assert browser.evaluate("!!document.querySelector('#chat .msg.local .replace-btn')")


# ── a chat image that does not load ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(("code", "key"), [("imgNotFound", "app.img.why.notFound"), ("imgTooBig", "app.img.why.tooBig"),
                                           ("imgNotNamed", "app.img.noName"), (None, "app.img.loadFail")])
def test_an_image_that_does_not_load_is_said_in_the_pages_words(served, browser, code, key):
    opened(browser, served)
    choose(browser, "ko")
    answering(browser, "md-image", 404, {"error": ENGLISH, **({"code": code} if code else {})}, post_only=False)
    browser.evaluate("""{ const img = document.createElement('img');
      document.querySelector('#chat').append(localImage(img, 'api/md-image/none/none/0/0')); } ''""")
    assert wait_for(browser, "!!document.querySelector('#chat .md-local-missing')", 20.0)
    line = browser.evaluate("document.querySelector('#chat .md-local-missing').textContent")
    assert line == ko("app.img.notShown", why=ko(key)), line
