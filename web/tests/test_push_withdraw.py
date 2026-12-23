"""A notice leaves once what it asked for is handled on any device (pushwithdraw.py)."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web import pushwithdraw as PW
from sala_web import unread as UR
from sala_web import webpush as WP
from test_push import CWD, NAME, SID, STATIC, _writer_sends_every_reply, at, item, rig, service  # noqa: F401 - the rig and its fixtures


@pytest.fixture
def app(rig):
    """The rig's receiver is the Android app of a version that takes withdrawals."""
    rig.store.add({**rig.browser.sub, "device": "app", "withdraw": True})
    return rig


def pushes(rig, items=(), boards=("",), later: float = 1.0) -> list[tuple[dict, dict]]:
    """One tick; (headers, decrypted message) of each push."""
    rig.clock += later
    before = len(rig.service.got)
    rig.notifier.tick(None if items is None else list(items), boards)
    return [({k.lower(): v for k, v in headers.items()}, rig.browser.read(body)) for _, headers, body in rig.service.got[before:]]


def when_back_online(*sent: list[tuple[dict, dict]]) -> list[dict]:
    """What a device that was off receives: the push service keeps only the newest message of a topic."""
    held: dict[object, dict] = {}
    for n, (headers, message) in enumerate(m for batch in sent for m in batch):
        held.pop(headers.get("topic"), None)
        held[headers.get("topic") or n] = message
    return list(held.values())


def test_an_item_answered_elsewhere_has_its_notice_withdrawn_even_while_a_page_is_visible(app):
    [(shown, _)] = pushes(app, [item(1)])
    app.presence.beat("pc", True)
    [(headers, message)] = pushes(app, [])
    assert message == {"withdraw": True, "gone": ["sala-item:pier#1"]}
    assert headers["urgency"] == "normal", "it must not wake a sleeping phone"
    assert headers["topic"] == shown["topic"]
    assert pushes(app, []) == [], "once"


def test_a_phone_that_was_off_gets_the_withdrawal_in_place_of_the_notice(app):
    sent = pushes(app, [item(1)])
    gone = pushes(app, [], later=60)
    assert [m.get("title") for m in when_back_online(sent, gone)] == [None]


def test_of_two_notices_only_the_handled_one_is_withdrawn(app):
    first = pushes(app, [item(1), item(2)])
    gone = pushes(app, [item(2)])
    assert [m["gone"] for _, m in gone] == [["sala-item:pier#1"]]
    online = when_back_online(first, gone)
    assert [m.get("tag") for m in online] == ["sala-item:pier#2", None]


@pytest.mark.parametrize("kind", [{}, {"kind": "decision", "askId": "which plan?", "rev": 1}])
def test_an_item_that_comes_back_rings_as_usual(app, kind):
    pushes(app, [{**item(1), **kind}])
    pushes(app, [])
    [(_, message)] = pushes(app, [{**item(1), **kind}], later=600)
    assert message["tag"] == "sala-item:pier#1" and "title" in message and "sala-item:pier#1" not in message.get("gone", [])


def test_an_item_asked_an_earlier_question_again_rings_when_it_comes_back(app):
    first, second = ({**item(1), "kind": "decision", "askId": ask, "rev": rev} for rev, ask in enumerate(("which plan?", "which day?"), 1))
    for row in (first, second, first):
        pushes(app, [row])
    pushes(app, [])
    [(_, message)] = pushes(app, [first], later=600)
    assert message["tag"] == "sala-item:pier#1" and "title" in message


def test_an_item_whose_board_was_not_read_keeps_its_notice(app):
    row = {**item(1), "source": "dock"}
    pushes(app, [], ("", "dock"))
    assert len(pushes(app, [row], ("", "dock"))) == 1
    assert pushes(app, [], ("",)) == []
    assert pushes(app, None) == []
    assert [m["withdraw"] for _, m in pushes(app, [], ("", "dock"))] == [True]


@pytest.mark.parametrize("receiver", [{}, {"device": "app"}, {"device": "browser"}])
def test_a_receiver_that_would_show_it_is_sent_no_withdrawal(rig, receiver):
    rig.store.add({**rig.browser.sub, **receiver})
    [(headers, _)] = pushes(rig, [item(1)])
    assert "topic" not in headers
    assert pushes(rig, []) == []
    [(_, message)] = pushes(rig, [item(2)])
    assert message["gone"] == ["sala-item:pier#1"], "it closes with the next notice"


def test_the_notice_sent_when_quiet_hours_end_is_withdrawn_when_all_it_holds_is_handled(app):
    app.set(quiet="13:00-14:00")
    app.clock = at(13, 30)
    assert pushes(app, [item(1), item(2)]) == []
    app.clock = at(14, 1)
    assert [m["tag"] for _, m in pushes(app, [item(1), item(2)])] == ["sala-quiet"]
    assert pushes(app, [item(2)]) == []
    assert [m["gone"] for _, m in pushes(app, [])] == [["sala-quiet"]]


def test_only_four_notices_at_a_time_take_a_topic(app):
    items = [item(n) for n in range(1, 7)]
    topics = [h.get("topic") for h, _ in pushes(app, items)]
    assert topics == ["sala0", "sala1", "sala2", "sala3", None, None]
    assert [h.get("topic") for h, _ in pushes(app, items[1:])] == ["sala0"]
    assert [h.get("topic") for h, _ in pushes(app, items[1:] + [item(7)])] == ["sala0"], "a freed slot"


def test_a_notice_older_than_the_push_service_keeps_it_frees_its_slot(app):
    pushes(app, [item(n) for n in range(1, 5)])
    [(headers, _)] = pushes(app, [item(n) for n in range(1, 6)], later=WP.TTL_S + 1)
    assert headers["topic"] == "sala0"


def test_what_is_remembered_is_bounded(monkeypatch):
    monkeypatch.setattr(PW, "SHOWN_MAX", 3)
    monkeypatch.setattr(PW, "GONE_MAX", 4)
    state: dict = {}
    for n in range(9):
        PW.note_shown(state, f"t{n}", [], 0, 10)
    assert list(state["shown"]) == ["t6", "t7", "t8"]
    state["gone"] = ["a", "b", "c"]
    PW.take_back(state, lambda part: True)
    assert state["gone"] == ["c", "t6", "t7", "t8"]


def test_the_route_lists_what_was_withdrawn(app):
    pushes(app, [item(1)])
    pushes(app, [])
    assert app.notifier.gone() == ["sala-item:pier#1"]


@pytest.mark.parametrize("in_app, said, kept", [("app", True, True), ("app", None, False), ("app", "yes", False), ("browser", True, False)])
def test_only_the_app_that_says_so_is_recorded_as_taking_withdrawals(rig, in_app, said, kept):
    sub = rig.browser.sub
    doc = {"endpoint": "https://push.example.test/x", "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}
    assert ("withdraw" in WP.parse_subscription(doc, "en", in_app, said)) is kept


# ── a chat reply ─────────────────────────────────────────────────────────────
@pytest.fixture
def reader(app):
    """The server's read markers, as api/read moves them."""
    marks = UR.ReadState(app.settings.state_dir / UR.FILE_NAME, app.settings.projects_dir, store_root=app.settings.sala_state_dir)
    app.notifier.opened_upto = marks.opened_upto
    return lambda: marks.mark_read(NAME, CWD, SID)


def replied(rig, text="[answer] Two things are left.") -> list[tuple[dict, dict]]:
    rig.typed()
    rig.reply(text)
    return pushes(rig)


def test_a_reply_read_on_another_device_has_its_notice_withdrawn(app, reader):
    [(headers, shown)] = replied(app)
    assert pushes(app) == [], "unread: the notice stays"
    reader()
    [(gone_headers, message)] = pushes(app)
    assert message == {"withdraw": True, "gone": [shown["tag"]]} and gone_headers["topic"] == headers["topic"]


def test_a_reply_that_comes_after_the_conversation_was_read_keeps_its_notice(app, reader):
    reader()
    assert len(replied(app)) == 1
    assert pushes(app) == []
    reader()
    pushes(app)
    [(_, message)] = replied(app, "[answer] One more thing is left.")
    assert "title" in message
    assert pushes(app) == []


def test_the_quiet_hours_notice_waits_for_both_the_item_and_the_reply(app, reader):
    app.set(quiet="13:00-14:00")
    app.clock = at(13, 30)
    app.typed()
    app.reply("[answer] Two things are left.")
    assert pushes(app, [item(1)]) == []
    app.clock = at(14, 1)
    assert [m["tag"] for _, m in pushes(app, [item(1)])] == ["sala-quiet"]
    assert pushes(app, []) == [], "the reply is unread"
    reader()
    assert [m["gone"] for _, m in pushes(app, [])] == [["sala-quiet"]]


# ── in a browser: nothing of its own, only with a push that shows a notice, or while a page is open ──
WORKER = r"""
const handlers = {}, closed = [];
const notice = (tag) => ({ tag, close: () => closed.push(tag) });
globalThis.self = {
  addEventListener: (name, f) => { handlers[name] = f; },
  skipWaiting: () => {},
  registration: { showNotification: async () => {}, getNotifications: async () => ["a", "b", "new"].map(notice) },
  clients: { claim: async () => {} },
};
require(process.argv[1]);
(async () => {
  let p;
  handlers.push({ data: { json: () => ({ title: "T", tag: "new", gone: ["a", "new"] }) }, waitUntil: (x) => { p = x; } });
  await p;
  console.log(JSON.stringify(closed));
})();
"""

PAGE = r"""
const closed = [], asked = [];
const notice = (tag) => ({ tag, close: () => closed.push(tag) });
const reg = { getNotifications: async () => ["sala-item:x", "sala-item:y"].map(notice) };
globalThis.window = { PushManager: 1, Notification: 1, addEventListener: () => {} };
Object.defineProperty(globalThis, "navigator", { value: { serviceWorker: { getRegistration: async () => reg } }, configurable: true });
globalThis.PushManager = globalThis.Notification = 1;
globalThis.document = { documentElement: { dataset: {} }, hidden: false, addEventListener: () => {} };
globalThis.setInterval = () => {};
globalThis.fetch = async (path) => { asked.push(path); return { ok: true, json: async () => ({ gone: ["sala-item:x"] }) }; };
require(process.argv[1]);
setTimeout(() => console.log(JSON.stringify({ closed, asked })), 20);
"""

# the same page left open: the number of times it has asked what was handled, after each thing that happens to it
OPEN_PAGE = r"""
let now = 1e12;
Date.now = () => now;
const ticks = [], shown = [], asked = [];
const reg = { getNotifications: async () => [{ tag: "sala-item:x", close: () => {} }] };
globalThis.window = { PushManager: 1, Notification: 1, addEventListener: () => {} };
Object.defineProperty(globalThis, "navigator", { value: { serviceWorker: { getRegistration: async () => reg } }, configurable: true });
globalThis.PushManager = globalThis.Notification = 1;
globalThis.document = { documentElement: { dataset: {} }, hidden: false, addEventListener: (name, f) => { if (name === "visibilitychange") shown.push(f); } };
globalThis.setInterval = (f) => { ticks.push(f); };
globalThis.fetch = async (path) => { asked.push(path); return { ok: true, json: async () => ({ gone: [] }) }; };
require(process.argv[1]);
const seen = [];
const after = async (seconds, fs) => { now += seconds * 1000; fs.forEach((f) => f()); await new Promise((r) => setTimeout(r, 10)); seen.push(asked.filter((p) => p === "api/push/gone").length); };
(async () => {
  await after(0, []);                                        // as it opens
  await after(10, ticks);                                    // within the minute
  await after(50, ticks);                                    // a minute on
  document.hidden = true; await after(120, [...ticks, ...shown]);   // out of view
  document.hidden = false; await after(1, shown);            // back in view
  console.log(JSON.stringify(seen));
})();
"""


def node(script: str, name: str):
    return json.loads(subprocess.run(["node", "-e", script, str(STATIC / name)], capture_output=True, text=True, timeout=30, check=True).stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_service_worker_closes_what_was_handled_but_not_what_it_just_showed():
    assert node(WORKER, "sw.js") == ["a"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_an_open_page_closes_the_handled_notices_of_its_browser():
    got = node(PAGE, "v3-push.js")
    assert got["closed"] == ["sala-item:x"] and "api/push/gone" in got["asked"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_an_open_page_looks_again_each_minute_and_when_it_comes_back_into_view():
    assert node(OPEN_PAGE, "v3-push.js") == [1, 1, 2, 2, 3]
