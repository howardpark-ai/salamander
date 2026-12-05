"""A stored "On it" line that names its peer goes only when the chat's delivered log shows the answer on the owner's screen (chatanswer.py, chatrendered.shown).

What is held:
  - the reply that answers the line is in the log as an `assistant` message of that id: the line goes, from the page and from the file;
  - the transcript has the reply and the log, which speaks for the line, does not: the line stays, the file is untouched, motion.log says nothing;
  - the log holding the id for another session, or as another kind (a `user` message, a strip `row`), is no delivery;
  - where the log cannot speak the transcript's rule alone decides, as before the log: no log file at all, and a line older than the log's oldest entry;
  - a poll after the page reports the reply clears the line (the read of the log follows the file);
  - the docs say the log decides, and say the fallback.
All names are invented. Each test works in its own temporary folder, locked while it runs and removed at its end."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatpage as CP
from sala_web import chatrendered as RN

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SID = "00000000-0000-4000-8000-0000000000aa"
OWNER = "Rowan"
AT = 1_796_373_439
NOW_MS = (AT + 3600) * 1000
ROW = {"text": "Why the finish page is only a link (peer-b)", "at": AT}
UTC = ZoneInfo("UTC")


class Sess:
    cwd, session_id, sleeping = "/w", SID, None
    status = "idle"


def _t(sec: int) -> str:
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(sec))


PEER = {"type": "user", "uuid": "p-1", "timestamp": _t(AT + 30), "isMeta": True, "origin": {"kind": "peer"},
        "message": {"role": "user", "content": [{"type": "text", "text": "Another Claude session sent a message:\nfrom: peer-b\nHere it is.\n"}]}}
REPLY = {"type": "assistant", "uuid": "r-1", "timestamp": _t(AT + 90),
         "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": [{"type": "text", "text": "[for Rowan]\nThe answer."}]}}


class World:
    def __init__(self, base: Path):
        self.base = base
        self.state = base / "state"
        self.motion = self.state / "motion"
        self.motion.mkdir(parents=True)
        proj = base / "projects" / "-w"
        proj.mkdir(parents=True)
        (proj / f"{SID}.jsonl").write_text("\n".join(json.dumps(x) for x in (PEER, REPLY)) + "\n")
        self.cache: dict = {}
        self.store([ROW])

    def store(self, rows) -> None:
        (self.motion / "chat-a.json").write_text(json.dumps({"v": 1, "lines": rows}))

    def stored(self) -> list[dict]:
        return json.loads((self.motion / "chat-a.json").read_text())["lines"]

    def said(self, ident: str, at: int, kind: str = "assistant", session: str = "chat-a") -> None:
        """The page reports a message at the moment `at` (epoch seconds), as POST /api/chat/rendered does."""
        RN.record(self.state, session, [{"id": ident, "kind": kind, "text": f"text of {ident}"}], UTC, now=at)

    def poll(self) -> list[str]:
        doc = CP.assemble(name="chat-a", display="A", owner=OWNER, sess=Sess(), projects_dir=self.base / "projects", zone=UTC, now_ms=NOW_MS,
                          motion_dir=self.motion, board_doc={"sessions": {}}, cache=self.cache, rendered_dir=self.state)
        return [m["text"] for m in doc["motion"] if "derived" not in m]

    def logged(self) -> bool:
        p = self.state / "motion.log"
        return p.exists() and bool(p.read_text().strip())


@pytest.fixture
def world(tmp_path):
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)   # systemd-tmpfiles' ageing skips a locked folder
        yield World(tmp_path)
    finally:
        os.close(fd)
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_the_reply_in_the_log_clears_the_row(world):
    world.said("u-old", AT - 3600)
    world.said("r-1", AT + 100)
    assert world.poll() == [] and world.stored() == []
    assert world.logged()


def test_a_reply_the_log_never_saw_leaves_the_row(world):
    world.said("u-old", AT - 3600)      # the log speaks for the row (it began before it) and has no r-1
    assert world.poll() == [ROW["text"]]
    assert world.stored() == [ROW] and not world.logged()


@pytest.mark.parametrize("kind,session", [("user", "chat-a"), ("row", "chat-a"), ("assistant", "chat-z")])
def test_the_id_as_another_kind_or_for_another_session_is_no_delivery(world, kind, session):
    world.said("u-old", AT - 3600)
    world.said("r-1", AT + 100, kind=kind, session=session)
    assert world.poll() == [ROW["text"]]
    assert world.stored() == [ROW]


def test_a_row_with_an_item_clears_when_the_log_has_the_reply_and_stays_when_it_has_not(world):
    item_row = {**ROW, "item": "demo#12"}
    world.store([item_row])
    world.said("u-old", AT - 3600)
    assert world.poll() == [ROW["text"]] and world.stored() == [item_row] and not world.logged()   # the log speaks for the row and has no r-1
    world.said("r-1", AT + 100)
    assert world.poll() == [] and world.stored() == [] and world.logged()


def test_a_later_report_clears_the_row_on_the_next_poll(world):
    world.said("u-old", AT - 3600)
    assert world.poll() == [ROW["text"]]
    world.said("r-1", AT + 100)
    assert world.poll() == [] and world.stored() == []


def test_with_no_log_the_transcript_decides_as_before(world):
    assert not (world.state / RN.LOG_NAME).exists()
    assert world.poll() == [] and world.stored() == []


def test_a_row_from_before_the_log_began_keeps_the_transcript_rule(world):
    world.said("u-late", AT + 500)      # the oldest line of the log is newer than the row: it cannot say the reply was not shown
    assert world.poll() == [] and world.stored() == []


def test_shown_knows_only_from_its_oldest_line(world):
    assert not RN.shown(world.state, "chat-a").knows(AT)
    world.said("a", AT)
    got = RN.shown(world.state, "chat-a")
    assert got.ids == {"a"} and got.knows(AT) and got.knows(AT + 1) and not got.knows(AT - 1)


@pytest.mark.parametrize("path", ["web/readme/180-the-chat-session.md", "web/README.md", "lib/motion.py", "lib/motion.sh", "docs/subcommands/630-motion-add.md",
                                  "docs/subcommands.md", "docs/sala-guide-for-ai.md", "tests/help-snapshots/motion.txt"])
def test_the_docs_say_the_delivered_log_decides(path):
    flat = " ".join((REPO / path).read_text(encoding="utf-8").split())
    assert "delivered log" in flat, path
