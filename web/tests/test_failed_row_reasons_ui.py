"""The red line of a failed message is in the screen's language for every reason.

The server names each failure with a `why` code beside its English `error`; the page words the code,
and words one it does not know, or none, without showing the English.
The first tests draw the rows in a headless Chromium (conftest.py: `served`, `browser`) and are
skipped without one; the last one reads the source.
"""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_i18n_browser import choose
from helpers_waiting_ui import msg, opened, show

WEB = Path(__file__).resolve().parents[1] / "src" / "sala_web"
RETRY_KO = "\ub2e4\uc2dc \uc2dc\ub3c4"
HANGUL = re.compile("[\uac00-\ud7a3]")
# (why, the server's English words): every code the server gives, then one the page does not know and one with no code
REASONS = [
    ("unsure", "sala can not tell whether it was sent"),
    ("notTaken", "the pane's input box did not take the message; not sent"),
    ("lost", "the session did not come back, or its pane was not found, for a long while"),
    ("fileMissing", "an uploaded file is missing"),
    ("unknownCommand", "Claude Code read it as a command it does not know and did not take it"),
    ("pulledBack", "the message was pulled back into the terminal's input line and not sent"),
    ("takeBackUnread", "the terminal's input line could not be read whole after the take-back"),
    ("takeBackStillThere", "this was taken back, but it may still be in the terminal's input line"),
    ("takeBackUnconfirmed", "taken back into the input line, which could not be confirmed"),
    ("takeBackStray", "this was in the terminal's input line after the take-back"),
    ("inputBox", "the input box disappeared after it was cleared; nothing typed"),
    ("unmarked", "the chat store could not mark the test line; nothing sent"),
    ("somethingNew", "a reason from a newer server"),
    (None, "a reason with no code"),
]
NOTES = """[...document.querySelectorAll("#chat > .msg.local.failed")].map((n) => ({
  text: n.querySelector(".bubble").textContent, note: n.querySelector(".note.err").textContent,
  buttons: [...n.querySelectorAll(".note-actions button")].map((b) => b.textContent) }))"""

# a POST whose URL passes a test is answered here, with a given body and status, and not sent to the server
ANSWER = """(() => { const real = window.fetch;
  window.fetch = (u, o) => (o && o.method === "POST" && String(u).%s
    ? Promise.resolve(new Response(%s, { status: %d })) : real(u, o));
  return true; })()"""


def answering(browser, test: str, answer: dict) -> None:
    browser.evaluate(ANSWER % (test, json.dumps(json.dumps(answer["body"])), answer["status"]))


def korean(browser, served) -> None:
    opened(browser, served)
    choose(browser, "ko")


def test_every_reason_is_one_korean_line_and_never_the_servers_english(served, browser):
    korean(browser, served)
    rows = [{**msg(i, f"m{i}", "failed", error=error), **({"why": why} if why else {})}
            for i, (why, error) in enumerate(REASONS)]
    show(browser, *rows)
    got = browser.evaluate(NOTES)
    assert len(got) == len(REASONS)
    lines = {}
    for (why, error), row in zip(REASONS, got, strict=True):
        note = row["note"]
        assert HANGUL.search(note) and error not in note, (why, note)
        assert not re.search(r"[A-Za-z]{3,}", note.replace("Claude", "")), (why, note)
        assert len(row["buttons"]) == 3 and row["buttons"][0] == RETRY_KO, (why, row)
        lines[why] = note
    assert lines["somethingNew"] == lines[None]
    assert len(set(lines.values())) == len(REASONS) - 1, lines       # each known reason has its own line
    for why in ("fileMissing", "unknownCommand"):                    # Retry would fail the same way again
        assert RETRY_KO not in lines[why], lines[why]


@pytest.mark.parametrize("answer", [
    {"status": 400, "body": {"ok": False, "error": "an uploaded file is missing", "why": "fileMissing"}},
    {"status": 502, "body": {"ok": False, "error": "tmux failed: no server", "why": "tmux"}},
    {"status": 409, "body": {"ok": False, "error": "words of a refusal with no code"}},
], ids=["missing-file", "tmux", "no-code"])
def test_a_refused_send_is_said_in_korean_and_again_in_english_after_the_language_changes(served, browser, answer):
    korean(browser, served)
    answering(browser, 'startsWith("api/outbox/")', answer)
    name = json.dumps(NAME)
    browser.evaluate(f"const p = {{ id: ++pendingSeq, session: {name}, ob: true, cid: 'c9', text: 'hello', "
                     "status: 'sending', sentAt: Date.now(), images: [] }; state.pending.push(p); redrawPending(p); "
                     "document.querySelector('#chat').append(p.node); SalaWaiting.post(p); window.__p = p; ''")
    assert wait_for(browser, "__p.status === 'failed'", 10.0)
    note = browser.evaluate("__p.node.querySelector('.note.err').textContent")
    assert HANGUL.search(note) and answer["body"]["error"] not in note and not re.search(r"[A-Za-z]{3,}", note), note
    choose(browser, "en")
    browser.evaluate("redrawPending(__p); ''")
    english = browser.evaluate("__p.node.querySelector('.note.err').textContent")
    assert english.startswith("Not sent") and answer["body"]["error"] not in english, english


@pytest.mark.parametrize("answer", [
    {"status": 400, "body": {"ok": False, "error": "an uploaded file is missing", "why": "fileMissing"}},
    {"status": 409, "body": {"ok": False}},
], ids=["missing-file", "no-reason"])
def test_the_held_messages_behind_a_refused_one_show_the_same_reason(served, browser, answer):
    korean(browser, served)
    answering(browser, 'endsWith("/send")', answer)
    name = json.dumps(NAME)
    browser.evaluate(f"for (const text of ['first', 'second', 'third']) {{ "
                     f"const p = {{ id: ++pendingSeq, session: {name}, text, status: 'held', hold: true, "
                     "sentAt: Date.now(), images: [] }; state.pending.push(p); redrawPending(p); "
                     f"document.querySelector('#chat').append(p.node); }} releaseHeld({name}); ''")
    assert wait_for(browser, "state.pending.length === 3 && state.pending.every((p) => p.status === 'failed')", 20.0)
    notes = browser.evaluate("state.pending.map((p) => p.node.querySelector('.note.err').textContent)")
    assert len(set(notes)) == 1 and HANGUL.search(notes[0]), notes


def test_a_failed_row_is_drawn_again_when_its_reason_changes(served, browser):
    korean(browser, served)
    first = {**msg(1, "hello", "failed", error="x"), "why": "unsure"}
    show(browser, first)
    before = browser.evaluate(NOTES)[0]["note"]
    show(browser, {**first, "why": "fileMissing", "updated": first["updated"] + 1})
    assert browser.evaluate(NOTES)[0]["note"] != before


def test_the_failed_row_fits_a_390_px_korean_screen(served, browser):
    opened(browser, served)
    phone = {"width": 390, "height": 760, "deviceScaleFactor": 2, "mobile": True}
    browser.send("Emulation.setDeviceMetricsOverride", phone)
    assert wait_for(browser, "document.documentElement.clientWidth === 390", 10.0)
    choose(browser, "ko")
    first = {**msg(1, "please look at the report", "failed", error="an uploaded file is missing"), "why": "fileMissing"}
    show(browser, first, {**msg(2, "and the second one", "failed", error="x"), "why": "takeBackStillThere"})
    browser.settle("document.querySelector('#chat')")
    assert browser.evaluate("document.documentElement.scrollWidth") <= 390
    if shot := os.environ.get("FAILED_ROW_SHOT"):
        Path(shot).write_bytes(base64.b64decode(browser.send("Page.captureScreenshot", {"format": "png"})["data"]))


def test_every_failure_the_server_writes_has_a_code_the_page_has_words_for():
    page = (WEB / "static" / "app.js").read_text(encoding="utf-8")
    worded = set(re.findall(r"(\w+):", page.split("const PEND_WHY = {", 1)[1].split("};", 1)[0]))
    codes = set()
    for f in ("outbox.py", "outboxcore.py", "routes_outbox.py", "routes_send.py", "sendcore.py"):
        src = (WEB / f).read_text(encoding="utf-8")
        codes |= set(re.findall(r"""(?:why=|"why": )"(\w+)\"""", src))
        for m in re.finditer(r"(?:state=|settle\(\w+, )(?:OB\.)?FAILED\b", src):
            call = src[m.start():src.index("\n", src.index("error=", m.start()))]
            assert "why=" in call, (f, src.count("\n", 0, m.start()) + 1)
    assert codes - worded == set()
