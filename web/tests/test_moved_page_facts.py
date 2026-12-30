"""A session moved into a linked VM keeps on the page what it had: its saved place, its unread count,
its draft and held words, and its project group. Never another session's under the same name. All values invented."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import movedaway as MA
from sala_web import peers as PR
from sala_web import routes_reads as RR
from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web import unread as UR
from sala_web import vmhosts as VM
from sala_web.app import create_app
from test_hosts import settings_for

STATIC = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static"
SID = "cafebabe-1111-2222-3333-444444444444"
AGENT = "0a0a0a0a-1111-2222-3333-444444444444"
OTHER = "0b0b0b0b-1111-2222-3333-444444444444"
PEER = PR.Peer("vm", "127.0.0.1", 1, "key", "cert")


def far(**kw) -> dict:
    return {"sessionId": SID, "name": "ada", "pid": 7, "status": "idle", "agentId": AGENT, "aliases": ["old-ada"],
            "project": "projects/demo", "role": "front", "unread_count": 3, **kw}


def shown(monkeypatch, row: dict, send: bool = True, other: str | None = None) -> dict:
    monkeypatch.setattr(VM, "chat_hosts", lambda: [PEER])
    monkeypatch.setattr(VM, "chat_names", lambda: {"vm"})
    monkeypatch.setattr(PR, "send_on", lambda: send)
    c = PR.Collector()
    c._refresh = lambda peer: None
    c._kept[PEER] = (PR.time.monotonic(), [PR.clean_row(row)])
    if other:
        c._other[PEER] = other
    [got] = c.session_rows(PR.Local())
    return got


def test_a_vm_row_carries_its_id_old_names_project_and_unread_count(monkeypatch):
    got = shown(monkeypatch, far())
    assert (got["agentId"], got["aliases"], got["project"]) == (AGENT, ["old-ada"], "projects/demo")
    assert (got["unread"], got["unread_count"]) == (True, 3)


def test_a_vm_row_drops_what_names_another_machine_or_is_no_value():
    got = PR.clean_row(far(aliases=["x@here", "ok", 4, "a\nb"], project="bad key", unread_count=99))
    assert (got["aliases"], got["project"], got["unread_count"]) == (["ok"], None, 0)


@pytest.mark.parametrize("why", [{"send": False}, {"other": "0.0"}, {"row": {"sleeping": "2026-01-01T00:00:00Z"}}])
def test_no_count_where_it_could_not_be_marked_read(monkeypatch, why):
    got = shown(monkeypatch, far(**why.pop("row", {})), **why)
    assert (got["unread"], got["unread_count"]) == (False, 0)


def local(name: str, agent_id: str, aliases: tuple[str, ...] = ()) -> S.Session:
    s = S.Session(pid=1, session_id=OTHER, name=name, cwd="", status="idle", tmux="")
    s.agent_id, s.aliases = agent_id, list(aliases)
    return s


def row(**kw) -> dict:
    return {"sessionId": SID, "name": "ada", "host": "vm", "agentId": AGENT, **kw}


REGISTRY = [{"id": AGENT, "name": "ada", "aliases": ["old-ada"], "state": "retired"}]


def test_a_row_whose_registry_id_this_machine_knows_and_no_longer_runs_is_moved():
    rows = [row()]
    MA.mark_moved(rows, [], REGISTRY)
    assert rows[0]["movedFrom"] == ["ada", "old-ada"]


@pytest.mark.parametrize("rows,here,registry", [
    ([row(agentId=OTHER)], [], REGISTRY),                                   # another session under the same name
    ([row()], [local("ada", AGENT)], REGISTRY),                             # it still runs here
    ([row(), row(host="vm-b", sessionId=OTHER)], [], REGISTRY),             # two rows claim the id
])
def test_a_row_is_not_moved(rows, here, registry):
    MA.mark_moved(rows, here, registry)
    assert not any("movedFrom" in r for r in rows)


@pytest.mark.parametrize("rows,here,registry", [
    ([row()], [local("ada", OTHER)], REGISTRY),                             # the name is another's here
    ([row(), row(agentId=OTHER, sessionId=OTHER, host="vm-b")], [], REGISTRY),   # and on another host
    ([row()], [], [*REGISTRY, {"id": OTHER, "name": "ada", "state": "live"}]),   # and in the registry
])
def test_a_name_another_session_holds_is_not_handed_over(rows, here, registry):
    MA.mark_moved(rows, here, registry)
    assert rows[0]["movedFrom"] == ["old-ada"]


def test_a_vm_row_is_grouped_by_its_project(monkeypatch):
    monkeypatch.setattr(RR.S, "session_scope", lambda name: "other")
    mine = {"sessionId": OTHER, "name": "zed", "role": "back"}
    group = {"key": "projects/demo", "title": "demo", "scope": "other", "sessions": [mine]}
    doc = {"scopes": [{"key": "other", "title": "other", "groups": [group]}], "groups": [group]}
    rows = [row(project="projects/demo", role="front"), row(sessionId=AGENT, project="projects/new"),
            row(sessionId="x", project=None)]
    got = RR.with_remote(doc, rows, {})
    assert [sc["key"] for sc in got["scopes"]] == ["other", "host:vm"]
    by_key = {g["key"]: [s["sessionId"] for s in g["sessions"]] for g in got["groups"]}
    assert by_key == {"projects/demo": [SID, OTHER], "projects/new": [AGENT], "host:vm": ["x"]}
    assert group["sessions"] == [mine]   # the local document is not changed


def test_a_peer_s_read_keeps_the_first_read_marker_so_a_later_reply_counts(tmp_path):
    projects = tmp_path / "projects"
    state = UR.ReadState(tmp_path / "read-state.json", projects, chat=lambda: "", owner=lambda: "o")
    path = projects / TR.project_slug("/tmp/x") / f"{SID}.jsonl"
    path.parent.mkdir(parents=True)

    def say(ts: str) -> None:
        with path.open("a") as f:
            f.write(json.dumps({"type": "assistant", "uuid": ts, "timestamp": ts,
                                "message": {"role": "assistant", "content": [{"type": "text", "text": "new"}]}}) + "\n")
    say("2026-01-01T00:00:00.000Z")

    def count() -> int:
        s = {"name": "ada", "agentId": AGENT, "cwd": "/tmp/x", "sessionId": SID, "role": "front", "status": "idle"}
        state.annotate([{"groups": [{"sessions": [s]}]}], save=False)
        return s["unread_count"]

    assert count() == 0
    assert AGENT in json.loads((tmp_path / "read-state.json").read_text())["sessions"]
    say("2099-01-01T00:00:00.000Z")
    assert count() == 1


NODE = r"""
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const words = src.split('// <moved-words>')[1].split('// </moved-words>')[0];
const { orderKey, carryMoved } =
  new Function(words + 'return { orderKey, carryMoved };')();
const data = { 'd.ada': 'typed', 'd.old-ada': 'older',
  held: JSON.stringify({ bea: { msgs: [] },
    ada: { op: '1', msgs: [{ text: 'held one', images: [{ name: '/u/1.png', fileName: 'a.png' }] }] } }) };
const store = { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = v; },
  removeItem: (k) => { delete data[k]; } };
const moved = { name: 'ada@vm', agentId: 'id1@vm', movedFrom: ['ada', 'old-ada'] };
const rows = new Map([[moved.name, moved]]);
const run = (selected, taken) => carryMoved(rows, store, { held: 'held', draft: (n) => 'd.' + n, max: 100,
  take: () => taken || [], lost: (names) => '[gone: ' + names.join(', ') + ']', selected });
const open = run('ada');
const afterOpen = { ...data };
const got = run(null);
console.log(JSON.stringify({ open, afterOpen, got, data,
  keys: [orderKey(moved), orderKey({ name: 'bea@vm', agentId: 'id2@vm' }), orderKey({ name: 'cy' })] }));
"""


def test_the_page_s_saved_place_and_words_follow_a_moved_row():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    run = [node, "-e", NODE, str(STATIC / "shared.js")]
    out = subprocess.run(run, capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    assert got["keys"] == ["id1", "id2@vm", "cy"]
    # the composer still belongs to the old name: its draft stays, its held words become a draft of the new one
    assert got["afterOpen"]["d.ada"] == "typed" and got["afterOpen"]["d.ada@vm"] == "held one\n[gone: a.png]\nolder"
    assert got["data"]["d.ada@vm"] == "held one\n[gone: a.png]\nolder\ntyped"
    assert "d.ada" not in got["data"] and "d.old-ada" not in got["data"]
    assert json.loads(got["data"]["held"]) == {"bea": {"msgs": []}}
    assert got["open"] == ["ada@vm"] and got["got"] == ["ada@vm"]


CARRY = r"""
const fs = require('fs');
const [shared, app] = [process.argv[1], process.argv[2]].map((f) => fs.readFileSync(f, 'utf8'));
const words = shared.split('// <moved-words>')[1].split('// </moved-words>')[0];
const carryMoved = new Function(words + 'return carryMoved;')();
const here = 'const carryHere' + app.split('const carryHere')[1].split('// a read of the sessions is taken in')[0];
const held = (...texts) => JSON.stringify({ ada: { msgs: texts.map((text) => ({ text })) } });
function kept(start) {   // a storage in which the writes named in `full` throw
  const data = { ...start }, full = new Set();
  const write = (k, f) => { if (full.has(k)) throw new Error('QuotaExceededError'); f(); };
  return { data, full, getItem: (k) => (k in data ? data[k] : null),
    setItem: (k, v) => write(k, () => { data[k] = v; }),
    removeItem: (k) => write('rm ' + k, () => { delete data[k]; }) };
}
const rows = new Map([['ada@vm', { name: 'ada@vm', movedFrom: ['ada'] }]]);
const run = (store, max) => carryMoved(rows, store, { held: 'held', draft: (n) => 'd.' + n, max, take: () => [],
  lost: () => '', selected: null });
function twice(start, full, max = 100) {
  const store = kept(start);
  full.forEach((k) => store.full.add(k));
  const got = [run(store, max), run(store, max)];
  const stuck = { ...store.data };
  store.full.clear();
  run(store, max);
  return { got, stuck, then: store.data };
}
function page(full) {   // app.js's carryHere over a message the page holds
  const store = kept({ held: held('words') });
  full.forEach((k) => store.full.add(k));
  const message = { session: 'ada', status: 'held', text: 'words', images: [] };
  const state = { byName: rows, selected: null, pending: [message] };
  const dropPending = (p) => { state.pending = state.pending.filter((x) => x !== p); store.removeItem('held'); };
  new Function('state', 'localStorage', 'dropPending', 'carryMoved', `const draftTimer = null, waking = new Map();
    const HELD_KEY = 'held', draftKey = (n) => 'd.' + n, DRAFT_MAX = 100, tl = () => '';
    ${here} carryHere();`)(state, store, dropPending, carryMoved);
  return { pending: state.pending.length, data: store.data };
}
const both = { 'd.ada': 'typed', held: held('one', 'one') };
console.log(JSON.stringify({
  over: twice({ ...both, 'd.ada@vm': 'x'.repeat(10) }, [], 20),
  full: twice(both, ['d.ada@vm']),
  draftStays: twice(both, ['rm d.ada']),
  heldStays: twice(both, ['held']),
  sent: twice({ 'd.ada@vm': 'note\ntyped', 'd.ada': 'typed' }, []),
  part: twice({ 'd.ada@vm': 'another', 'd.ada': 'other' }, []),
  pageFull: page(['d.ada@vm']), page: page([]) }));
"""


def test_words_under_an_old_name_go_only_once_the_row_s_draft_holds_them_all():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    run = [node, "-e", CARRY, str(STATIC / "shared.js"), str(STATIC / "app.js")]
    got = json.loads(subprocess.run(run, capture_output=True, text=True, check=True).stdout)
    before = {"d.ada": "typed", "held": json.dumps({"ada": {"msgs": [{"text": "one"}] * 2}}, separators=(",", ":"))}
    moved = {"d.ada@vm": "one\none\ntyped", "held": "{}"}
    # over the limit, and a write that throws: nothing is cut and nothing goes
    assert got["over"]["then"] == {**before, "d.ada@vm": "x" * 10} and got["over"]["got"] == [[], []]
    assert got["full"]["stuck"] == before and got["full"]["then"] == moved
    # an original that could not be removed is not added again
    for case in ("draftStays", "heldStays"):
        assert got[case]["stuck"]["d.ada@vm"] == "one\none\ntyped" and got[case]["got"] == [["ada@vm"], []]
        assert got[case]["then"] == moved
    assert got["sent"]["then"] == {"d.ada@vm": "note\ntyped"}
    assert got["part"]["then"] == {"d.ada@vm": "another\nother"}   # inside another word is not in the draft
    assert got["pageFull"] == {"pending": 1, "data": {"held": json.dumps({"ada": {"msgs": [{"text": "words"}]}},
                                                                        separators=(",", ":"))}}
    assert got["page"] == {"pending": 0, "data": {"d.ada@vm": "words"}}


def test_the_chat_view_s_row_read_has_the_vm_row_a_held_message_waits_on(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
    (settings.sala_state_dir / "sessions.json").write_text(json.dumps({"sessions": {AGENT: REGISTRY[0]}}))
    monkeypatch.setattr(PR, "may_see", lambda owners, request: True)
    listed = [row(), row(name="bea", sessionId=OTHER, agentId=OTHER), row(name="cy", sessionId="c", agentId="c")]
    monkeypatch.setattr(PR.Collector, "session_rows", lambda self, local: [dict(r) for r in listed])
    page = TestClient(create_app(settings))

    def read(query: str) -> list[str]:
        return [r["name"] for r in page.get("/api/chat/session" + query).json()["sessions"]]

    assert read("?also=old-ada&also=bea") == ["ada", "bea"]
    assert read("") == []


HELD = r"""
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const cut = (from, to) => from + src.split(from)[1].split(to)[0];
const code = cut('const HELD_KEY', 'function redrawHeld') + cut('function settleHeld', 'async function releaseHeld');
const data = { 'salaweb.held': JSON.stringify({ ada: { msgs: [{ text: 'words', at: 1 }] } }) };
const localStorage = { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = v; },
  removeItem: (k) => { delete data[k]; } };
const released = [];
function load(listed) {   // one load of the page
  const state = { pending: [], byName: new Map(listed.map((n) => [n, {}])) };
  new Function('state', 'localStorage', 'released', `let pendingSeq = 0; const waking = new Map();
    const SalaWaiting = { active: () => false }, redrawPending = () => {}, wakeSleeper = () => {};
    const isSleeping = () => false, isBang = () => false, releaseHeld = (n) => released.push(n);
    ${code} restoreHeld(new Set(['ada']));`)(state, localStorage, released);
  return state.pending.map((p) => [p.text, p.status, p.why]);
}
console.log(JSON.stringify({ loads: [load([]), load([]), load(['ada'])], released }));
"""


def test_a_held_message_told_as_not_sent_outlives_a_reload_and_never_goes_by_itself():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    run = [node, "-e", HELD, str(STATIC / "app.js")]
    got = json.loads(subprocess.run(run, capture_output=True, text=True, check=True).stdout)
    assert got == {"loads": [[["words", "failed", "notLive"]]] * 3, "released": []}
