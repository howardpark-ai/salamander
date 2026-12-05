"""A stored "On it" line that names the peer it asked, "(peer-b)", goes by itself when the chat shows that peer's turn's reply (chatanswer.py).

What is held:
  - the real case, rebuilt from a transcript and a stored file (fixtures/answered-peer-*): a turn that a peer's message started, a reply that opens with the
    owner's mark, a line added during the turn that nobody ended: the line goes, from the page and from the file, and motion.log says so;
  - a reply in another session's turn, in a turn the owner started, or in an earlier turn of that peer clears nothing;
  - a line whose answer is not visible stays: the reply is hidden (no mark, only the mark), the turn still works, or no reply is there yet;
  - a line with an item clears by the same rule; a ready line, a row of a file from before that is marked done and a line with no trailing "(name)" keep
    today's behavior;
  - the CLI's help, docs/subcommands, the sala guide and the web README say the same rule.
All names are invented."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatpage as CP
from sala_web import motion as MO

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SID = "00000000-0000-4000-8000-0000000000aa"
OWNER = "Rowan"
NOW_MS = 1_796_373_439_000 + 3600 * 1000   # an hour after the line was added in the real case


class Sess:
    cwd, session_id, sleeping = "/w", SID, None

    def __init__(self, status="idle"):
        self.status = status


def _t(sec: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(sec))


def _peer(uuid, sec, who, text="Here is what I found."):
    return {"type": "user", "uuid": uuid, "timestamp": _t(sec), "isMeta": True, "origin": {"kind": "peer"},
            "message": {"role": "user", "content": [{"type": "text", "text": f"Another Claude session sent a message:\nfrom: {who}\n{text}\n"}]}}


def _human(uuid, sec, text):
    return {"type": "user", "uuid": uuid, "timestamp": _t(sec), "origin": {"kind": "human"}, "promptSource": "typed",
            "message": {"role": "user", "content": text}}


def _say(uuid, sec, text, stop="end_turn"):
    return {"type": "assistant", "uuid": uuid, "timestamp": _t(sec),
            "message": {"role": "assistant", "model": "m", "stop_reason": stop, "content": [{"type": "text", "text": text}]}}


class World:
    """A temporary state folder: projects/<slug>/<sid>.jsonl, motion/<session>.json and motion.log beside it."""

    def __init__(self, base: Path):
        self.base = base
        self.proj = base / "projects"
        (self.proj / "-w").mkdir(parents=True)
        self.motion = base / "state" / "motion"
        self.motion.mkdir(parents=True)
        self.cache: dict = {}

    def transcript(self, lines) -> None:
        (self.proj / "-w" / f"{SID}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")

    def store(self, rows) -> None:
        (self.motion / "chat-a.json").write_text(json.dumps({"v": 1, "lines": rows}))

    def stored(self) -> list[dict]:
        return json.loads((self.motion / "chat-a.json").read_text())["lines"]

    def log(self) -> list[list[str]]:
        p = self.base / "state" / "motion.log"
        return [ln.split("\t") for ln in p.read_text().splitlines()] if p.exists() else []

    def poll(self, status="idle") -> list[dict]:
        """The strip's stored rows (the derived ones, chatpending.py, are not these)."""
        return [m for m in self.assemble(status)["motion"] if "derived" not in m]

    def assemble(self, status="idle") -> dict:
        return CP.assemble(name="chat-a", display="A", owner=OWNER, sess=Sess(status), projects_dir=self.proj, zone=ZoneInfo("UTC"), now_ms=NOW_MS,
                           motion_dir=self.motion, board_doc={"sessions": {}}, cache=self.cache)


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    try:
        yield w
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


AT = 1_796_373_439
ROW = {"text": "Why the finish page is only a link (peer-b)", "at": AT}


def _real(world: World) -> None:
    shutil.copy(HERE / "fixtures" / "answered-peer-turn.jsonl", world.proj / "-w" / f"{SID}.jsonl")
    shutil.copy(HERE / "fixtures" / "answered-peer-motion.json", world.motion / "chat-a.json")


# ---------- 1. the real case ----------

def test_the_real_case_a_peer_started_turn_with_a_shown_reply_clears_the_row(world):
    _real(world)
    before = world.stored()
    assert len(before) == 1 and before[0]["text"].endswith("(peer-b)") and "item" not in before[0]
    assert world.poll() == []
    assert world.stored() == []
    rows = world.log()
    assert len(rows) == 1 and rows[0][1] == "answered" and rows[0][2] == "chat-a" and rows[0][3] == "-" and rows[0][5] == "web"
    assert world.poll() == []          # the next poll finds nothing to remove and logs nothing more
    assert len(world.log()) == 1


def test_a_peer_turn_that_starts_after_the_line_clears_it_too(world):
    world.store([ROW])
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])
    assert world.poll() == [] and world.stored() == []


# ---------- 2. an unrelated reply clears nothing ----------

@pytest.mark.parametrize("lines", [
    pytest.param([_peer("p-1", AT + 30, "peer-c"), _say("r-1", AT + 90, "[for Rowan]\nAbout something else.")], id="another session's turn"),
    pytest.param([_human("h-1", AT + 30, "And the deck?"), _say("r-1", AT + 90, "The deck is done.")], id="a turn the owner started"),
    pytest.param([_peer("p-1", AT - 600, "peer-b"), _say("r-1", AT - 500, "[for Rowan]\nAn older answer.")], id="an earlier turn of that peer"),
    pytest.param([{"type": "user", "uuid": "t-1", "timestamp": _t(AT + 30), "origin": {"kind": "task-notification"},
                   "message": {"role": "user", "content": "<task-notification>done peer-b</task-notification>"}},
                  _say("r-1", AT + 90, "[for Rowan]\nThe build passed.")], id="a task notice"),
    pytest.param([_peer("p-1", AT + 30, "peer-b"), _human("h-1", AT + 40, "wait, also this"), _say("r-1", AT + 90, "[for Rowan]\nBoth.")],
                 id="a peer turn the owner then took over"),
])
def test_a_reply_that_is_not_from_the_named_peers_turn_clears_nothing(world, lines):
    world.store([ROW])
    world.transcript(lines)
    assert [m["text"] for m in world.poll()] == [ROW["text"]]
    assert world.stored() == [ROW] and world.log() == []


# ---------- 3. a row with no visible answer stays ----------

@pytest.mark.parametrize("lines,status", [
    pytest.param([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "No mark, so the chat keeps it back.")], "idle", id="a hidden reply"),
    pytest.param([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]")], "idle", id="only the mark"),
    pytest.param([_peer("p-1", AT + 30, "peer-b")], "busy", id="no reply yet"),
    pytest.param([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 60, "Reading it.", stop="tool_use")], "busy", id="narration on the way to a tool"),
    pytest.param([_peer("p-1", AT - 60, "peer-b"), _say("r-1", AT - 30, "[for Rowan]\nBefore the line was added.")], "idle", id="a reply before the line"),
])
def test_a_row_whose_answer_is_not_visible_yet_stays(world, lines, status):
    world.store([ROW])
    world.transcript(lines)
    assert [m["text"] for m in world.poll(status)] == [ROW["text"]]
    assert world.stored() == [ROW]


def test_a_ready_row_keeps_today_s_behavior(world):
    world.store([{**ROW, "ready": AT + 5}])
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])
    assert [m["text"] for m in world.poll()] == [ROW["text"]]       # a ready row waits for the owner's tap
    assert world.stored() == [{**ROW, "ready": AT + 5}] and world.log() == []


def test_a_row_a_file_from_before_marks_done_is_shown_nowhere_and_not_touched(world):
    world.store([{**ROW, "done": AT + 5}])
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])
    got = world.assemble()
    assert [m["text"] for m in got["motion"] if "derived" not in m] == [] and "mine" not in got
    assert world.stored() == [{**ROW, "done": AT + 5}] and world.log() == []


ITEM_ROW = {**ROW, "item": "demo#12"}


def test_a_row_with_an_item_clears_by_the_same_rule(world):
    world.store([ITEM_ROW])
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])
    assert world.poll() == [] and world.stored() == []
    rows = world.log()
    assert len(rows) == 1 and rows[0][1] == "answered" and rows[0][3] == "demo#12" and rows[0][5] == "web"


@pytest.mark.parametrize("lines,status", [
    pytest.param([_peer("p-1", AT + 30, "peer-c"), _say("r-1", AT + 90, "[for Rowan]\nAbout something else.")], "idle", id="another session's turn"),
    pytest.param([_human("h-1", AT + 30, "And the deck?"), _say("r-1", AT + 90, "The deck is done.")], "idle", id="a turn the owner started"),
    pytest.param([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "No mark, so the chat keeps it back.")], "idle", id="a hidden reply"),
    pytest.param([_peer("p-1", AT + 30, "peer-b")], "busy", id="no reply yet"),
    pytest.param([_peer("p-1", AT - 60, "peer-b"), _say("r-1", AT - 30, "[for Rowan]\nBefore the line was added.")], "idle", id="a reply before the line"),
])
def test_a_row_with_an_item_stays_when_nothing_answers_it(world, lines, status):
    world.store([ITEM_ROW])
    world.transcript(lines)
    assert [m["text"] for m in world.poll(status)] == [ROW["text"]]
    assert world.stored() == [ITEM_ROW] and world.log() == []


def test_a_ready_row_with_an_item_stays_and_so_does_one_with_no_peer_name(world):
    rows = [{**ITEM_ROW, "ready": AT + 5}, {"text": "Why the finish page is only a link", "at": AT + 1, "item": "demo#13"}]
    world.store(rows)
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])
    assert [m["text"] for m in world.poll()] == [r["text"] for r in rows]
    assert world.stored() == rows


def test_a_row_with_no_trailing_name_and_a_parenthesis_in_the_middle_stay(world):
    rows = [{"text": "The finish page", "at": AT}, {"text": "The finish (peer-b) page", "at": AT + 1}, {"text": "The finish page (a note)", "at": AT + 2}]
    world.store(rows)
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])
    assert [m["text"] for m in world.poll()] == [r["text"] for r in rows]
    assert world.stored() == rows

def test_only_the_line_that_names_the_peer_goes_and_the_others_keep_their_place(world):
    rows = [{"text": "Another topic", "at": AT}, ROW, {"text": "Third topic (peer-d)", "at": AT + 2}]
    world.store(rows)
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])
    assert [m["text"] for m in world.poll()] == ["Another topic", "Third topic (peer-d)"]
    assert world.stored() == [rows[0], rows[2]]


def test_a_failed_removal_leaves_the_row_in_place(world, monkeypatch):
    world.store([ROW])
    world.transcript([_peer("p-1", AT + 30, "peer-b"), _say("r-1", AT + 90, "[for Rowan]\nThe answer.")])

    def boom(*a, **k):
        raise OSError("read-only")
    monkeypatch.setattr(MO, "drop_answered", boom)
    assert [m["text"] for m in world.poll()] == [ROW["text"]]
    assert world.stored() == [ROW]


def test_drop_answered_refuses_a_line_that_changed_meanwhile(world):
    world.store([{**ROW, "ready": AT + 5}])
    assert MO.drop_answered(world.motion, "chat-a", ROW["text"], AT) == "unknown"
    world.store([ROW])
    assert MO.drop_answered(world.motion, "chat-a", ROW["text"], AT + 1) == "unknown"
    assert MO.drop_answered(world.motion, "chat-a", ROW["text"], AT) == "ok"
    assert world.stored() == []


# ---------- 4. the help and the docs agree ----------

PHRASE = 'ends in "(session-name)"'


@pytest.mark.parametrize("path", ["lib/motion.py", "lib/motion.sh", "docs/subcommands/630-motion-add.md", "docs/subcommands.md", "docs/sala-guide-for-ai.md",
                                  "web/readme/180-the-chat-session.md", "web/README.md", "tests/help-snapshots/motion.txt"])
def test_the_help_and_every_doc_state_the_rule(path):
    text = (REPO / path).read_text(encoding="utf-8")
    flat = " ".join(text.split())
    assert PHRASE in flat, path
    assert "answered" in flat, path
    assert "with or without --item," in flat.replace("`", ""), path
