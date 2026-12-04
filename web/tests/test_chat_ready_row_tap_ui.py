"""A tap on a "Reply ready" row asks the session again, in a headless Chromium at 390 x 844 (runs when one is installed, else is skipped).

The rule: the session finished the work and wrote no answer ahead; a tap sends it a NEW user turn through the outbox ("[ready-tap] <time> ready · <line>", then English
sentences for the model, no Hangul) and it answers then, from live reads, at the bottom of the chat. The turn is the page's instruction, not the owner's words: it is never
drawn as it is: only as a short muted bubble of the owner's side ("↩ <ref> <line>"), sent or waiting. When the session is busy the turn queues: the row says Waiting and carries the Cancel itself. Once the session has read the turn the row
is gone (the server removes the line); a cancel brings the row back.
Held here, with the outbox answered in the page (the server's own side is test_chat_ready_tap.py), the other calls real:
  - one tap posts exactly one turn of that shape, to the chat session, and the page stays on the chat view (no jump, no hash change);
  - the bubble: after the tap the chat holds one short muted bubble ("↩ <line>") and nothing of the raw turn, and a tap's turn in the transcript (the new shape and the old one)
    is drawn the same way, while a message that only mentions the tag mid-text is drawn as written; with a board item the id in the bubble is a link, at 390 and 1280 px;
  - queued: the row says Waiting with a Cancel on the row, is no button and a second tap posts nothing;
  - Cancel on the row: the row is a plain "Reply ready" row again;
  - read by the session: the row leaves In progress and the count with it.
What a wrong answer costs: a tap that does nothing visible, a second turn sent for one tap, a bubble of words the owner did not write, or a row that stays after its question
was answered. All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import transcript_file
from sala_web.outbox import READY_HINT
from helpers_board_items_ui import wait_for
from test_chat_motion_done import filler_line, write_motion
from helpers_chat_onit_ui import ONIT_TAB
from test_chat_onit_ui import SPY_POST, open_states
from test_chat_onit_ui import ROW as ONIT_ROW
from test_chat_reply_ready_chat_view_ui import WHERE, open_chat_view

ROW_TEXT = "Ready line"
ROWS = "[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')]"
ROW = f"{ROWS}.find((x) => x.textContent.includes('{ROW_TEXT}'))"
PRESS = f"(() => {{ const r = {ROW}; if (!r) return false; r.click(); return true; }})()"
ROW_STATE = f"(() => {{ const r = {ROW}; return r ? [r.querySelector('.back-state').textContent, r.className.includes('tapped'), r.getAttribute('role'), r.getAttribute('tabindex')] : null; }})()"
# the page's own bubbles of a tap (the short muted one, ".bubble.ready-tap") and the chat's nodes that hold the raw turn (the tag or the model's sentences)
DRAWN = """(() => ({ local: document.querySelectorAll('#chat > .msg.local').length,
  bubbles: [...document.querySelectorAll('#chat .msg.user .bubble.ready-tap')].map((n) => n.innerText),
  raw: [...document.querySelectorAll('#chat *')].filter((n) => /ready-tap\\]|The owner tapped this ready row/.test(n.textContent) && !n.querySelector('*')).length }))()"""
ROW_CANCEL = f"(() => {{ const r = {ROW}; const b = r && r.querySelector('.tap-cancel'); return b ? b.textContent : null; }})()"

# the outbox and the strip's read answered in the page: a POST is queued (a busy session), a cancel waits for `__answer`, the row says what the "server" would
STUB = """(() => { window.__posts = []; window.__box = []; window.__tapped = false; window.__read = false; const real = window.fetch;
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = (u, o) => {
    const url = String(u);
    if (url === "api/chat") return real(u, o).then(async (r) => {
      const d = await r.json();
      d.motion = (d.motion || []).filter((m) => !(window.__read && m.text === "Ready line")).map((m) => (window.__tapped && m.text === "Ready line" ? { ...m, tapped: true } : m));
      return json(d);
    });
    if (!url.startsWith("api/outbox/")) return real(u, o);
    if (!o || o.method !== "POST") return Promise.resolve(json({ ok: true, messages: __box }));
    const body = JSON.parse(o.body);
    __posts.push({ url, body });
    if (url.endsWith("/cancel")) return new Promise((res) => { window.__answer = (status, answer) => { if (answer.messages) __box = answer.messages; window.__tapped = false; res(json(answer, status)); }; });
    const now = Date.now(), m = { id: "p" + __posts.length, cid: body.cid, text: body.text, uploads: body.uploads || [], state: "queued", reason: null, detail: "", error: "", created: now, updated: now, reply: body.reply };
    __box = [...__box, m];
    window.__tapped = true;
    return Promise.resolve(json({ ok: true, message: m, messages: __box }));
  };
  return true; })()"""


def stage(served, many: int = 40) -> None:
    now = int(time.time())
    ms = lambda ago: (now - ago) * 1000   # noqa: E731
    transcript_file(served).write_text("".join(filler_line(f"u-{i}", ms(3000 - i * 20)) for i in range(many)))
    write_motion(served["settings"].motion_dir, served["name"], [{"text": ROW_TEXT, "at": now - 300, "ready": now - 50}, {"text": "Working line", "at": now - 200}])


def tapped_page(browser, served, monkeypatch) -> None:
    open_chat_view(browser, served, monkeypatch, ONIT_TAB)
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Reply ready'", 15.0)
    assert browser.evaluate(STUB)


def test_one_tap_posts_one_new_turn_of_the_shape_the_server_checks_and_stays_on_the_chat_view(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    where = browser.evaluate(WHERE)
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, "window.__posts.length >= 1", 10.0)
    time.sleep(0.5)
    posts = browser.evaluate("window.__posts")
    assert len(posts) == 1 and posts[0]["url"] == f"api/outbox/{served['name']}", posts
    text = posts[0]["body"]["text"]
    lines = text.split("\n")
    assert len(lines) == 2 and lines[0].startswith("[ready-tap] ") and lines[0].endswith(f" ready · {ROW_TEXT}"), lines
    assert lines[1].startswith("The owner tapped this ready row.") and "relative to now" in lines[1], lines
    assert all(ord(c) < 0x1100 for c in text), "no Hangul in the turn"
    assert browser.evaluate(WHERE) == where, "no jump to a place in the thread"


def test_a_tap_draws_the_short_bubble_of_its_line_and_never_the_raw_turn(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    browser.evaluate("document.querySelector('#chat').lastElementChild.scrollIntoView(); ''")
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, "window.__posts.length >= 1", 10.0)
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Waiting'", 10.0), "the busy case keeps the row's waiting state"
    time.sleep(0.5)
    got = browser.evaluate(DRAWN)
    assert got["bubbles"] == [f"↩ {ROW_TEXT}"] and got["raw"] == 0, got


def test_a_busy_session_queues_the_turn_the_row_says_waiting_and_carries_the_cancel_and_a_second_tap_posts_nothing(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Waiting'", 10.0), browser.evaluate(ROW_STATE)
    assert browser.evaluate(ROW_STATE) == ["Waiting", True, None, None], "no longer a button"
    assert wait_for(browser, f"{ROW_CANCEL} === 'Cancel'", 10.0), "the Cancel is on the row"
    got = browser.evaluate(DRAWN)
    assert got["bubbles"] == [f"\u21a9 {ROW_TEXT}"] and got["raw"] == 0, got   # the waiting turn is the short bubble, never the raw turn
    browser.evaluate(PRESS)
    time.sleep(0.5)
    assert len(browser.evaluate("window.__posts")) == 1, "a second tap while the turn waits sends nothing"


def test_the_rows_cancel_takes_the_turn_back_and_the_row_is_a_plain_ready_row_again(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, f"{ROW_CANCEL} === 'Cancel'", 10.0)
    browser.evaluate(f"({ROW}).querySelector('.tap-cancel').click(); ''")
    assert wait_for(browser, "typeof window.__answer === 'function'", 10.0)
    gone = {"ok": True, "messages": []}
    browser.evaluate(f"__answer(200, {json.dumps(gone)}); ''")
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Reply ready'", 10.0), browser.evaluate(ROW_STATE)
    assert browser.evaluate(ROW_STATE) == ["Reply ready", False, "button", "0"]
    assert browser.evaluate(ROW_CANCEL) is None
    assert browser.evaluate(DRAWN)["local"] == 0


def test_once_the_session_has_read_the_turn_the_row_leaves_in_progress(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    before = browser.evaluate(f"{ROWS}.length")
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Waiting'", 10.0)
    browser.evaluate("window.__read = true; loadChatMarks(); ''")
    assert wait_for(browser, f"{ROW} === undefined", 10.0)
    assert browser.evaluate(f"{ROWS}.length") == before - 1


def test_a_tap_on_a_derived_ready_row_posts_the_turn_with_the_row_as_its_reference(served, browser, monkeypatch):
    now = int(time.time())
    iso = lambda sec: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(sec))   # noqa: E731
    reply = "Derived ready line"
    asst = lambda text, sec, uuid: json.dumps({"type": "assistant", "uuid": uuid, "timestamp": iso(sec), "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}) + "\n"   # noqa: E731
    note = json.dumps({"type": "user", "uuid": "n-1", "timestamp": iso(now - 20), "origin": {"kind": "task-notification"}, "message": {"role": "user", "content": "<task-notification>done</task-notification>"}}) + "\n"
    transcript_file(served).write_text("".join(filler_line(f"u-{i}", (now - 3000 + i * 20) * 1000) for i in range(40)) + asst("On it.", now - 30, "r-1") + note + asst(reply, now - 10, "r-2"))
    write_motion(served["settings"].motion_dir, served["name"], [])
    open_chat_view(browser, served, monkeypatch, ONIT_TAB)
    row = f"{ROWS}.find((x) => x.textContent.includes('{reply}'))"
    assert wait_for(browser, f"({row})?.querySelector('.back-state')?.textContent === 'Reply ready'", 15.0), browser.evaluate(f"({ROWS}).map((x) => x.textContent)")
    assert browser.evaluate(STUB)
    assert browser.evaluate(f"(() => {{ ({row}).click(); return true; }})()") is True
    assert wait_for(browser, "window.__posts.length >= 1", 10.0)
    time.sleep(0.5)
    posts = browser.evaluate("window.__posts")
    body = posts[0]["body"]
    assert len(posts) == 1 and body["text"].split("\n")[0].endswith(f" ready · {reply}"), posts
    assert body["reply"]["text"] == reply and body["reply"]["ready"] == body["reply"]["at"] and body["reply"]["ready"] > now - 60, body["reply"]


def tap_turns_in_the_transcript(served, now: int) -> None:
    iso = lambda sec: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(sec))   # noqa: E731
    user = lambda text, sec, uuid: json.dumps({"type": "user", "uuid": uuid, "timestamp": iso(sec), "origin": {"kind": "human"}, "promptSource": "typed", "message": {"role": "user", "content": text}}) + "\n"   # noqa: E731
    asst = lambda text, sec, uuid: json.dumps({"type": "assistant", "uuid": uuid, "timestamp": iso(sec), "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}) + "\n"   # noqa: E731
    new = f"[ready-tap] 09:05 KST ready \u00b7 Ready line\n{READY_HINT}"
    old = "[ready-tap] 09:05 KST \uc900\ube44\ub428 \u00b7 Ready line\n\uc544\uae4c \uadf8\uac74 \uc5b4\ub5bb\uac8c \ub410\uc5b4?\nAnswer now from live state, with every time relative to now."
    transcript_file(served).write_text("".join(filler_line(f"u-{i}", (now - 3000 + i * 20) * 1000) for i in range(40))
                                       + user(old, now - 90, "t-old") + asst("Answer to the old turn.", now - 80, "a-old")
                                       + user(new, now - 60, "t-new") + asst("Answer to the new turn.", now - 50, "a-new")
                                       + user("please look at the [ready-tap] marker in this note", now - 40, "t-mid") + asst("Answer to the plain note.", now - 30, "a-mid"))


def test_a_tap_turn_in_the_transcript_is_drawn_short_in_either_shape_and_a_message_that_only_mentions_the_tag_as_written(served, browser, monkeypatch):
    now = int(time.time())
    tap_turns_in_the_transcript(served, now)
    write_motion(served["settings"].motion_dir, served["name"], [])   # no open ready line: the session's replies are not held
    open_chat_view(browser, served, monkeypatch, ONIT_TAB)
    assert wait_for(browser, "document.querySelector('#chat')?.innerText.includes('Answer to the plain note.')", 15.0), browser.evaluate("document.querySelector('#chat')?.innerText")
    shown = browser.evaluate("[...document.querySelectorAll('#chat .msg.user .bubble')].map((n) => n.innerText).filter((t) => !t.startsWith('x'))")
    assert shown == ["↩ Ready line", "↩ Ready line", "please look at the [ready-tap] marker in this note"], shown
    text = browser.evaluate("document.querySelector('#chat').innerText")
    assert "The owner tapped" not in text and "Answer now" not in text and "[ready-tap] 09" not in text, "the model's sentences and the tag are not drawn"
    assert "Answer to the old turn." in text and "Answer to the new turn." in text, "the replies stay"


LINK_STATE = """(() => { const b = document.querySelector('#chat .msg.user .bubble.ready-tap'), a = b && b.querySelector('a');
  const box = b && b.getBoundingClientRect(), doc = document.documentElement;
  return { text: b ? b.innerText : null, href: a ? a.getAttribute('href') : null, anchor: a ? a.innerText : null, colour: b ? getComputedStyle(b).color : null,
           inside: !!b && box.left >= 0 && box.right <= doc.clientWidth, raw: /ready-tap\\]/.test(document.querySelector('#chat').innerText) }; })()"""


@pytest.mark.old_page   # the strip and its list are the old page's (the helpers it borrows from test_chat_onit_ui open it there)
@pytest.mark.parametrize("width", [390, 1280])
def test_a_tap_on_a_row_with_an_item_draws_a_muted_bubble_that_starts_with_the_arrow_and_links_the_board_id(served, browser, monkeypatch, width):
    open_states(browser, served, monkeypatch, (width, 844))
    browser.evaluate(SPY_POST)
    browser.evaluate("window.__keep = true; ''")   # the outbox keeps the turn (queued) as the server does: the page's refresh after the post finds it
    browser.evaluate((ONIT_ROW % json.dumps("Item line")) + ".click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 5.0)
    assert wait_for(browser, "!!document.querySelector('#chat .msg.user .bubble.ready-tap')", 5.0)
    got = browser.evaluate(LINK_STATE)
    assert got["text"] == "↩ demo#7 Item line", got
    assert got["anchor"] == "demo#7" and got["href"], got
    assert got["raw"] is False and got["inside"] is True, got
