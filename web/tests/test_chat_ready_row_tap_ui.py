"""A tap on a "Reply ready" row asks the session again, in a headless Chromium at 390 x 844 (runs when one is installed, else is skipped).

The rule: the session finished the work and wrote no answer ahead; a tap sends it a NEW user turn through the outbox ("[ready-tap] <time> ... · <line>", the question
"how did that go" (a fixed Korean sentence) under it, one English sentence for the model) and it answers then, from where things stand now, at the bottom of the chat. The turn shows as a
bubble whose first line is the row's title as the muted quote, the question under it, the English sentence not shown. When the session is busy the turn queues: the
bubble has Cancel and no Edit, and the row says Waiting. Once the session has read the turn the row is gone (the server removes the line); a cancel brings the row back.
Held here, with the outbox answered in the page (the server's own side is test_chat_ready_tap.py), the other calls real:
  - one tap posts exactly one turn of that shape, to the chat session, and the page stays on the chat view (no jump, no hash change);
  - the bubble: the title as the quote, the question, the English sentence in the page but hidden; it lands in view at the chat's bottom with no scrolling;
  - queued: Cancel only, the row says Waiting, is no button and a second tap posts nothing;
  - Cancel: the row is a plain "Reply ready" row again and the bubble is gone;
  - read by the session: the row leaves In progress and the count with it.
What a wrong answer costs: a tap that does nothing visible, a second turn sent for one tap, or a row that stays after its question was answered. All names are invented."""

from __future__ import annotations

import json
import time

from conftest import transcript_file
from test_board_items_ui import wait_for
from test_chat_motion_done import filler_line, write_motion
from test_chat_onit_ui import ONIT_TAB
from test_chat_reply_ready_chat_view_ui import WHERE, open_chat_view

ROW_TEXT = "Ready line"
ROWS = "[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')]"
ROW = f"{ROWS}.find((x) => x.textContent.includes('{ROW_TEXT}'))"
PRESS = f"(() => {{ const r = {ROW}; if (!r) return false; r.click(); return true; }})()"
ROW_STATE = f"(() => {{ const r = {ROW}; return r ? [r.querySelector('.back-state').textContent, r.className.includes('tapped'), r.getAttribute('role'), r.getAttribute('tabindex')] : null; }})()"
BUBBLE = """(() => { const all = [...document.querySelectorAll('#chat > .msg.local')], n = all[all.length - 1];
  if (!n) return null;
  const b = n.querySelector('.bubble'), q = n.querySelector('.cl-answer-q'), ask = n.querySelector('.ready-ask'), hint = n.querySelector('.ready-hint'), box = n.getBoundingClientRect();
  return { count: all.length, quote: q ? q.textContent : null, ask: ask ? ask.textContent : null, hint: hint ? hint.textContent : null,
           hintShown: hint ? hint.getClientRects().length > 0 : null, shownText: b.innerText, cls: n.className,
           line: n.querySelector('.waiting-line .st span')?.textContent || '', buttons: [...n.querySelectorAll('.note-actions button:not(.send-now-help)')].map((x) => x.textContent),
           inView: box.top >= 0 && box.bottom <= innerHeight + 0.5, lastInChat: n === document.querySelector('#chat').lastElementChild }; })()"""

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
    lines = posts[0]["body"]["text"].split("\n")
    assert len(lines) == 3 and lines[0].startswith("[ready-tap] ") and lines[0].endswith(f" \uc900\ube44\ub428 · {ROW_TEXT}"), lines
    assert lines[1] == "\uc544\uae4c \uadf8\uac74 \uc5b4\ub5bb\uac8c \ub410\uc5b4?" and lines[2].startswith("Answer now from live state"), lines
    assert browser.evaluate(WHERE) == where, "no jump to a place in the thread"


def test_the_bubble_quotes_the_title_asks_the_question_hides_the_english_and_lands_in_view_at_the_bottom(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    browser.evaluate("document.querySelector('#chat').lastElementChild.scrollIntoView(); ''")
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, f"({BUBBLE}) && ({BUBBLE}).quote === '{ROW_TEXT}'", 10.0)
    got = browser.evaluate(BUBBLE)
    assert got["ask"] == "\uc544\uae4c \uadf8\uac74 \uc5b4\ub5bb\uac8c \ub410\uc5b4?" and got["hint"].startswith("Answer now") and got["hintShown"] is False, got
    assert "Answer now" not in got["shownText"] and "[ready-tap]" not in got["shownText"] and got["shownText"].startswith(ROW_TEXT), got
    assert got["lastInChat"] is True and got["inView"] is True, got


def test_a_busy_session_queues_the_turn_cancel_only_no_edit_the_row_says_waiting_and_a_second_tap_posts_nothing(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Waiting'", 10.0), browser.evaluate(ROW_STATE)
    state = browser.evaluate(ROW_STATE)
    assert state == ["Waiting", True, None, None], "no longer a button"
    got = browser.evaluate(BUBBLE)
    assert got["line"] == "Waiting" and got["buttons"] == ["Cancel"], got
    browser.evaluate(PRESS)
    time.sleep(0.5)
    assert len(browser.evaluate("window.__posts")) == 1, "a second tap while the turn waits sends nothing"


def test_cancel_takes_the_turn_back_and_the_row_is_a_plain_ready_row_again(served, browser, monkeypatch):
    stage(served)
    tapped_page(browser, served, monkeypatch)
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Waiting'", 10.0)
    browser.evaluate("([...document.querySelectorAll('#chat > .msg.local')].pop().querySelector('.note-actions button')).click(); ''")
    assert wait_for(browser, "typeof window.__answer === 'function'", 10.0)
    gone = {"ok": True, "messages": []}
    browser.evaluate(f"__answer(200, {json.dumps(gone)}); ''")
    assert wait_for(browser, f"{ROW_STATE}?.[0] === 'Reply ready'", 10.0), browser.evaluate(ROW_STATE)
    assert browser.evaluate(ROW_STATE) == ["Reply ready", False, "button", "0"]
    assert wait_for(browser, "document.querySelectorAll('#chat > .msg.local').length === 0", 10.0)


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
    assert len(posts) == 1 and body["text"].split("\n")[0].endswith(f" \uc900\ube44\ub428 · {reply}"), posts
    assert body["reply"]["text"] == reply and body["reply"]["ready"] == body["reply"]["at"] and body["reply"]["ready"] > now - 60, body["reply"]
