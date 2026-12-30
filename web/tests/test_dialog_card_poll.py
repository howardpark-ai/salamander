"""When the question card's timer reads api/s/<pid>/dialog (static/dialogcard.js, run in node;
test_remote_dialog_card_ui.py holds the page).

The rule: the timer is silent only while an open stream carries the "dialog" topic (SalaLive.carries). A session of
another machine has a stream of its own that carries no such topic, while the page's topic stream is up, so it is read
by the timer. A hidden page, and a page whose session was left, read nothing.

What a wrong answer costs: a question of a session in a VM that never shows. Names are invented."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web.app import STATIC

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
FAR = 2**32 + 7

PROGRAM = r"""
const vm = require('vm'), code = require('fs').readFileSync(process.argv[1], 'utf8');
const run = async ({ carries, hidden, left }) => {
  const asked = [], timers = [];
  const session = { pid: __FAR__, name: 'demo@vm-a', status: 'waiting' };
  const window = { SalaLive: { serving: () => true, carries: (topic) => carries && topic === 'dialog' } };
  const context = {
    window, state: { current: session }, Event: class {},
    document: { hidden: false, getElementById: () => null, dispatchEvent() {} },
    setInterval: (fn) => timers.push(fn), clearInterval() {},
    fetch: async (url) => { asked.push(url); return { ok: true, status: 200, json: async () => ({ card: null }) }; },
  };
  vm.runInNewContext(code, context);
  const settle = () => new Promise((done) => setImmediate(done));
  window.SalaQuestionCard.sync(session);
  await settle();
  const opened = asked.length;
  context.document.hidden = hidden;
  if (left) context.state.current = null;
  for (const fn of timers) fn();
  await settle();
  return { opened, later: asked.slice(opened) };
};
(async () => console.log(JSON.stringify({
  far: await run({ carries: false }),
  pushed: await run({ carries: true }),
  hidden: await run({ carries: false, hidden: true }),
  left: await run({ carries: false, left: true }),
})))();
""".replace("__FAR__", str(FAR))


@needs_node
def test_the_timer_reads_unless_an_open_stream_carries_the_dialog():
    out = subprocess.run([NODE, "-e", PROGRAM, str(STATIC / "dialogcard.js")], capture_output=True, text=True,
                         check=True, timeout=60)
    got = json.loads(out.stdout)
    assert got["far"] == {"opened": 1, "later": [f"api/s/{FAR}/dialog"]}
    for quiet in ("pushed", "hidden", "left"):
        assert got[quiet] == {"opened": 1, "later": []}, quiet


# The session ends under an open page. The real code of app.js (its "gone" listener, sessionsRead) is run against the
# real dialogcard.js, with a card drawn first.
ENDING = r"""
const vm = require('vm'), read = (f) => require('fs').readFileSync(f, 'utf8');
const card = read(process.argv[1]), app = read(process.argv[2]);
const cut = (from, to) => app.slice(app.indexOf(from), app.indexOf(to, app.indexOf(from)) + to.length);
const goneListener = cut('es.addEventListener("gone"', '\n  });\n');
const sessionsRead = cut('function sessionsRead(', '\n}\n');
const run = async (how) => {
  const asked = [], timers = new Map();
  let next = 0, gone = null;
  const node = () => ({ className: '', classList: { add() {} }, append() {}, addEventListener() {}, setAttribute() {},
    querySelectorAll: () => [], parentNode: null, remove() { chat.lastElementChild = null; } });
  const chat = { lastElementChild: null, append(n) { this.lastElementChild = n; n.parentNode = this; } };
  const row = () => ({ pid: __FAR__, name: 'demo@vm-a', status: 'waiting', host: 'vm-a' });
  const nothing = () => {};
  const state = { selected: 'demo@vm-a', current: row(), byName: new Map(), tab: 'chat', chatOpen: false };
  const window = { SalaLive: { serving: () => true, carries: () => false } };
  const es = { addEventListener: (_, fn) => { gone = fn; }, close: nothing };
  state.es = es;
  const context = {
    window, state, es, s: state.current, Event: class {}, chatScroll: { pinned: false }, tl: (key) => key,
    document: { hidden: false, getElementById: () => chat, createElement: node, dispatchEvent: nothing },
    setInterval: (fn) => { timers.set(++next, fn); return next; }, clearInterval: (id) => timers.delete(id),
    fetch: async (url) => {
      asked.push(url);
      return { ok: true, status: 200, json: async () => ({ card: { kind: 'choice', text: 'q', options: [] } }) };
    },
    renderSidebar: nothing, chatSync: nothing, nsOwnSeen: nothing, sdOwnSeen: nothing, perfMark: nothing,
    markRead: nothing, persistHeld: nothing, settleHeld: nothing, setConn: nothing, liveSoon: nothing,
    setStatus: nothing, refreshSessions: nothing, followRename: nothing, selectSession: nothing,
    paintSleeping: nothing, waking: new Map(), renameAsked: new Set(), SalaWaiting: { tick: nothing },
    SalaHost: { hostOf: () => 'vm-a' }, listedByRef: () => null, isAway: () => false, isSleeping: () => false,
    updateHeader: (s) => { state.current = s; window.SalaQuestionCard.sync(s); },
  };
  vm.createContext(context);
  vm.runInContext(card + sessionsRead, context);
  const settle = () => new Promise((done) => setImmediate(done));
  const tick = async () => { const n = asked.length; for (const fn of timers.values()) fn(); await settle();
    return asked.length - n; };
  window.SalaQuestionCard.sync(state.current);
  await settle();
  const drawn = !!chat.lastElementChild;
  if (how === 'gone') vm.runInContext(goneListener, context);
  if (how === 'gone') gone(); else context.sessionsRead([], null);
  const after = { drawn, left: !!chat.lastElementChild, reads: await tick() };
  context.sessionsRead([row()], null);   // listed again: it is asked about again
  await settle();
  return { ...after, back: !!chat.lastElementChild };
};
(async () => console.log(JSON.stringify({ gone: await run('gone'), vanished: await run('vanished') })))();
""".replace("__FAR__", str(FAR))


@needs_node
def test_a_session_that_ended_or_left_the_list_loses_its_card_and_is_not_asked_about():
    out = subprocess.run([NODE, "-e", ENDING, str(STATIC / "dialogcard.js"), str(STATIC / "app.js")],
                         capture_output=True, text=True, check=True, timeout=60)
    got = json.loads(out.stdout)
    for how in ("gone", "vanished"):
        assert (got[how]["drawn"], got[how]["left"], got[how]["reads"]) == (True, False, 0), how
    assert got["vanished"]["back"] is True
