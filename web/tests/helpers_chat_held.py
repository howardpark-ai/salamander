"""Helpers that other web test files import, moved here from test_chat_press.py: the chat's world with the press log (`W`, the `w` fixture, `held_world`,
`two_rows_held`, `HELD`) and the clock-shifting and HTTP helpers (`shifted`, `call`). All names are invented."""

from __future__ import annotations

import datetime
import json
import urllib.error
import urllib.request

import pytest

from conftest import NAME
from sala_web import chatcausal as CC
from sala_web import chatthread as CTH
from test_chat_causal import ASK, OTHER, OWNER, World, handed_over, task, two_works_then_another_question
from test_strip_facts import T0, assistant, say, use, user

HELD = "B finished, so that is the whole answer."


class W(World):
    """The chat's world with the press log: the thread is read as the route reads it (with the state directory)."""

    def thread(self):
        doc = CTH.answer(name=NAME, sess=self.sess, projects_dir=self.projects, owner=OWNER, n=50, before=None, around=None, after=None, host="h", cache={},
                         state_dir=self.state)
        return [(m["role"], " ".join(b.get("text", "") for b in m["blocks"] if b["kind"] == "text").strip()) for m in doc["messages"]
                if m["role"] in ("user", "assistant") and m.get("blocks")]

    def queue(self):
        return CC.held(self.path, OWNER, self.state)

    def press_first(self):
        CC.press(self.state, self.queue()[0])


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    CC._MEMO.clear()
    CC._FACTS.clear()
    CC._PRESSED.clear()
    yield W(tmp_path)
    CC._MEMO.clear()
    CC._FACTS.clear()
    CC._PRESSED.clear()


def held_world(w):
    """One row held: its reply (rB) written while the chat's last message is a drawn answer (a3, "Lima.")."""
    w.lines(*two_works_then_another_question())
    w.draw("a3", 22)
    return w


def two_rows_held():
    """Two asks, two works each. Each row's last end digests in a later turn, after another question was answered: two held replies, rA2 first."""
    return [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A1", "Agent", description="one", run_in_background=True), "tool_use"),
            assistant("a1b", 1.5, use("toolu_A2", "Agent", description="two", run_in_background=True), "tool_use"),
            assistant("a2", 3, say("Handed over.")),
            user("h2", 4, "and also check the weekly report"),
            assistant("b1", 5, use("toolu_B1", "Agent", description="three", run_in_background=True), "tool_use"),
            assistant("b1b", 5.5, use("toolu_B2", "Agent", description="four", run_in_background=True), "tool_use"),
            assistant("b2", 6, say("Handed over too.")),
            task("nA1", 10, "toolu_A1"), assistant("rA1", 11, say("One done.")),
            task("nB1", 12, "toolu_B1"), assistant("rB1", 13, say("Three done.")),
            user("h3", 20, OTHER), assistant("a3", 21, say("Lima.")),
            task("nA2", 30, "toolu_A2"), assistant("rA2", 31, say("The first ask is finished.")),
            task("nB2", 40, "toolu_B2"), assistant("rB2", 41, say("The second ask is finished."))]


def iso(sec):
    return datetime.datetime.fromtimestamp(sec, datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def shifted(lines, base):
    """`lines` (made against T0) moved so that second 0 is `base`: the route reads the clock."""
    out = []
    for d in lines:
        d = json.loads(json.dumps(d))
        old = datetime.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
        d["timestamp"] = iso(base + (old - T0))
        out.append(d)
    return out


def call(url, body=None, method="POST", headers=None):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    def parsed(raw):
        try:
            return json.loads(raw or b"null")
        except ValueError:
            return None
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, parsed(r.read())
    except urllib.error.HTTPError as e:
        return e.code, parsed(e.read())
