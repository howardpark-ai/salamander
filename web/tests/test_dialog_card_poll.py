"""When the question card's timer reads api/s/<pid>/dialog (static/dialogcard.js, run in node;
test_remote_dialog_card_ui.py holds the page).

The rule: the timer is silent for a session of this machine while a stream is up, whether or not that stream says
in `carries` that it brings the answer (an older server, a view-door render and the browser tests' NO_STREAM_ANSWERS say
a "dialog" change with no answer, and app.js reads the route on that word). Another machine's session (its row has a
`host`) has a stream of its own that says no such word, while the page's topic stream is up, so it is read by the timer.
A local session with no stream up is read by the timer too. A hidden page, and a page whose session was left, read
nothing.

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
const run = async ({ host, up = true, hidden, left }) => {
  const asked = [], timers = [];
  const session = { pid: __FAR__, name: host ? 'demo@vm-a' : 'demo', status: 'waiting', host };
  const window = { SalaLive: { serving: () => up, carries: () => false } };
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
  far: await run({ host: 'vm-a' }),
  down: await run({ up: false }),
  local: await run({}),
  hidden: await run({ host: 'vm-a', hidden: true }),
  left: await run({ host: 'vm-a', left: true }),
})))();
""".replace("__FAR__", str(FAR))


@needs_node
def test_the_timer_is_silent_only_for_a_local_session_under_a_stream():
    out = subprocess.run([NODE, "-e", PROGRAM, str(STATIC / "dialogcard.js")], capture_output=True, text=True,
                         check=True, timeout=60)
    got = json.loads(out.stdout)
    for read in ("far", "down"):
        assert got[read] == {"opened": 1, "later": [f"api/s/{FAR}/dialog"]}, read
    for quiet in ("local", "hidden", "left"):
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
    movedAway: { listed: nothing },
    setStatus: nothing, refreshSessions: nothing, followRename: nothing, selectSession: nothing,
    paintSleeping: nothing, waking: new Map(), renameAsked: new Set(), SalaWaiting: { tick: nothing },
    movedAway: { listed: nothing },
    SalaHost: { hostOf: () => 'vm-a' }, isAway: () => false, isSleeping: () => false,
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
