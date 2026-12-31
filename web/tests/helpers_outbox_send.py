"""The pane, the `env` fixture and the helpers that the test_outbox_send_*.py files share, moved here from test_outbox_send.py."""
from __future__ import annotations
import json
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
import pytest
from starlette.testclient import TestClient
import sala_web.app as AP
from sala_web import outbox as OB
from sala_web import sessions as S
from sala_web import tmuxio as T
from sala_web import transcript as TR
from sala_web.app import create_app
from sala_web.config import Settings


FIX = Path(__file__).parent / "fixtures"

PANE = "%7"

SID = "-".join(["feedface", "0001"])      # hex and dashes, as the transcript reader requires, built from parts

NAME = "me"

RULE = "─" * 40

PROMPT = "❯"

NBSP = " "

class Pane:
    """What the session's pane shows, and what was done to it."""

    def __init__(self):
        self.mode = "idle"          # idle | dialog | blank | suggest (the box shows Claude Code's dim suggestion)
        self.draft = ""
        self.stuck = False          # Ctrl+U changes nothing
        self.busy = False           # a turn runs: a message typed now waits in the CLI's queue (an enqueue line), it does not run
        self.queue: list[str] = []  # the CLI's queue, oldest first; an Up pulls all of it into the box (a popAll line per message)
        self.up_mute = False        # Up does nothing
        self.up_silent = False      # Up fills the box and no popAll line is written (nothing confirms what came back)
        self.takes = 0              # how many queued messages the session takes just as the Up is pressed (a turn ending mid take-back)
        self.late: list[str] = []   # texts that reach the queue between sala-web's look and its Up (typed in the terminal)
        self.recall = ""            # what an Up recalls into the box when nothing is queued (the last prompt, from history)
        self.ups = 0
        self.slow = False           # a message typed now waits in the queue with no enqueue line yet (the CLI writes it seconds later)
        self.unwritten: list[str] = []   # those texts, until their lines are written; an Up pulls one into the box with no popAll line
        self.unreadable = ""        # after an Up the box can not be read whole: above | below (lines out of view) | chip | gone
        self.up_skip = 0            # the oldest messages an Up pulls with no popAll line
        self.tall = 0               # rows the box shows at most (0: all): the earlier ones are out of view above
        self.width = 0              # characters a row holds (0: no wrapping)
        self.cut = ""               # which rule says lines are out of view now
        self.title = ""             # the session title Claude Code draws in the box's top rule
        self.folds = 0              # the pastes drawn folded so far (the number in the chip)
        self.fold_off = 0           # a chip says this many more line breaks than the paste has
        self.after_up = ""          # what is typed or pasted into the box at the terminal just after an Up (no queue line speaks of it)
        self.after_up_onto = False  # it goes on at the end of the last row, not on a row of its own
        self.continuation = False   # Claude Code: a backslash right before the cursor and Enter is a line break, nothing is submitted
        self.swallow = False        # an Enter does nothing (an overlay took it)
        self.enters = 0
        self.submitted: list[str] = []
        self.keys: list[str] = []
        self.edits: list[str] = []

    def folded(self, text: str) -> bool:
        """Claude Code 2.1.332 draws a paste of four lines or more, or of more than 800 characters, as one chip, and wraps its text in
        the transcript."""
        return text.count("\n") >= 3 or len(text.replace("\t", "    ").encode("utf-16-le")) // 2 > 800

    def drawn(self, text: str) -> str:
        """A message as an Up brings it back into the box."""
        if not self.folded(text):
            return text
        self.folds += 1
        breaks = text.count("\n")
        return f"[Pasted text #{self.folds}" + (f" +{breaks + self.fold_off} lines]" if breaks else "]")

    def written(self, text: str) -> str:
        """A message as its transcript lines carry it: tabs as spaces, and no further line break before the closing tag of a paste that
        ends in one (so the line does not tell that break from the wrapper's own)."""
        text = text.replace("\t", "    ")
        end = "" if text.endswith("\n") else "\n"
        return f'<pasted_content id="c7ce">\n{text}{end}</pasted_content id="c7ce">' if self.folded(text) else text

    def screen(self) -> str:
        if self.mode == "dialog":
            return (FIX / "capture-dialog.txt").read_text()
        if self.mode == "suggest":
            return (FIX / "capture-empty.txt").read_text()
        if self.mode == "blank":
            return "Loading the conversation\n" * 3
        rows = self.draft.split("\n")
        if self.width:
            rows = [x[i:i + self.width] for x in rows for i in range(0, max(len(x), 1), self.width)]
        out = max(0, len(rows) - self.tall) if self.tall else 0      # a box that has scrolled shows no prompt sign
        above = out or (3 if self.cut == "above" else 0)
        body = [f"  {x}" for x in rows[out:]] if above else [f"{PROMPT}{NBSP}{rows[0]}"] + [f"  {x}" for x in rows[1:]]
        top = f"{RULE} {chr(0x2191)} {above} more {RULE}" if above else RULE
        if self.title:
            top = f"{RULE} {self.title} " + RULE[:2]
        bottom = f"{RULE} {chr(0x2193)} 3 more {RULE}" if self.cut == "below" else RULE
        return "\n".join(["old output", top, *body, bottom]) + "\n"

def until(fn, secs=10.0):
    end = time.time() + secs
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.05)
    return fn()

def settled(env, looks: int = 4, secs: float = 5.0) -> None:
    """Return once the sender has made a whole pass over what it holds since this call, so that "nothing else happened" is asserted after it looked again, not after a
    guessed number of seconds. Every pass makes at least one look and the sender's loop is sequential, so `looks` more looks include one whole pass."""
    want = env.looks[0] + looks
    assert until(lambda: env.looks[0] >= want, secs), "the sender made no pass"

@pytest.fixture
def env(tmp_path, monkeypatch):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], sala_models=tmp_path / "none.tsv")
    pid = os.getpid()
    pane = Pane()
    row = claude / "sessions" / f"{pid}.json"

    def register(status="idle", name=NAME):
        row.write_text(json.dumps({"pid": pid, "sessionId": SID, "cwd": "/tmp", "name": name, "status": status,
                                   "tmux": f"me:@0.{PANE}", "procStart": S.proc_start(pid)}))

    async def pane_pid(_s, pane_id):
        assert pane_id == PANE
        return pid

    async def capture(_s, pane_id):
        return pane.screen()

    async def paste(_s, pane_id, text):
        pane.draft += text

    def tr_file() -> Path:
        d = claude / "projects" / TR.project_slug("/tmp")
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{SID}.jsonl"

    def tr_line(d: dict) -> None:
        with tr_file().open("a", encoding="utf-8") as f:
            f.write(json.dumps(d) + "\n")

    def queue_op(op: str, content: str | None = None) -> dict:
        d = {"type": "queue-operation", "operation": op, "timestamp": iso(int(time.time() * 1000)), "sessionId": SID}
        if content is not None:
            d["content"] = content
        return d

    async def send_enter(_s, pane_id):
        pane.enters += 1
        if pane.swallow:
            return
        if pane.continuation and pane.draft.endswith("\\"):
            pane.draft = pane.draft[:-1] + "\n"
            return
        if pane.draft:
            text = pane.draft
            pane.submitted.append(text)
            pane.draft = ""
            if pane.busy:
                pane.queue.append(text)
                if pane.slow:
                    pane.unwritten.append(text)
                else:
                    tr_line(queue_op("enqueue", pane.written(text)))

    def write_lines():
        """The CLI writes the enqueue lines it owes."""
        while pane.unwritten:
            tr_line(queue_op("enqueue", pane.written(pane.unwritten.pop(0))))

    async def send_key(_s, pane_id, key):
        pane.keys.append(key)

    async def send_edit_key(_s, pane_id, key):
        pane.edits.append(key)
        if key == "C-u" and not pane.stuck:
            pane.draft = ""

    async def send_take_back_key(_s, pane_id, key):
        assert key == "Up", key
        pane.ups += 1
        if pane.up_mute:
            return
        for text in pane.late:
            pane.queue.append(text)
            tr_line(queue_op("enqueue", text))
        pane.late = []
        for _ in range(min(pane.takes, len(pane.queue))):
            tr_line(queue_op("remove", pane.queue.pop(0)))
        pane.takes = 0
        pulled = [t for t in pane.queue if not t.startswith("<task-notification")]
        if not pulled:
            pane.draft = pane.recall
            return
        if not pane.up_silent:
            owed = list(pane.unwritten)
            for text in pulled[pane.up_skip:]:
                if text in owed:
                    owed.remove(text)
                else:
                    tr_line(queue_op("popAll", pane.written(text)))
        pane.unwritten = []
        pane.draft = "\n".join(pane.drawn(t) for t in pulled)
        pane.queue = [t for t in pane.queue if t.startswith("<task-notification")]
        if pane.unreadable == "chip":
            pane.draft = "[Pasted text #1 +3 lines]"
        elif pane.unreadable == "gone":
            pane.mode = "blank"
        else:
            pane.cut = pane.unreadable
        if pane.after_up:
            pane.draft += (" " if pane.after_up_onto else "\n") + pane.after_up

    async def no_shell(_settings):
        return None

    monkeypatch.setattr(T, "pane_pid", pane_pid)
    monkeypatch.setattr(T, "capture", capture)
    monkeypatch.setattr(T, "paste", paste)
    monkeypatch.setattr(T, "send_enter", send_enter)
    monkeypatch.setattr(T, "send_key", send_key)
    monkeypatch.setattr(T, "send_edit_key", send_edit_key)
    monkeypatch.setattr(T, "send_take_back_key", send_take_back_key)
    monkeypatch.setattr(AP, "TAKE_BACK_WAIT", 0.4)
    monkeypatch.setattr(AP, "TAKE_BACK_LINE_WAIT", 0.3, raising=False)
    monkeypatch.setattr(AP, "TAKE_BACK_LINE_POLL", 0.05, raising=False)
    monkeypatch.setattr(T, "CLEAR_SETTLE", 0)
    monkeypatch.setattr(T, "CLEAR_STALL_SETTLE", 0)
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    monkeypatch.setattr(AP, "bring_up_shell", no_shell)
    monkeypatch.setattr(AP, "OUTBOX_TICK", 0.1)
    looks = [0]
    names_with_work = OB.Outbox.names_with_work

    def counted_names_with_work(self):
        looks[0] += 1
        return names_with_work(self)

    monkeypatch.setattr(OB.Outbox, "names_with_work", counted_names_with_work)   # the sender's own look at what it holds: once, or twice when there is work, per pass
    monkeypatch.setattr(AP, "OUTBOX_GAP", 0)
    register()
    app = create_app(settings)
    with TestClient(app) as client:
        e = SimpleNamespace(client=client, pane=pane, settings=settings, register=register, row=row, pid=pid, app=app, claude=claude,
                            monkeypatch=monkeypatch, write_lines=write_lines, looks=looks)
        e.post = lambda text, **kw: client.post(f"/api/outbox/{NAME}", json={"text": text, **kw})
        e.msgs = lambda: client.get(f"/api/outbox/{NAME}").json()["messages"]
        e.states = lambda: [(m["text"], m["state"], m["reason"]) for m in e.msgs()]
        yield e

def cleared(env) -> list[dict]:
    return OB.ClearedLog(env.settings.state_dir / OB.CLEARED_FILE).read()

def cancel(env, mid):
    return env.client.post(f"/api/outbox/{NAME}/{mid}/cancel")

def other_line(env, op: str, content: str | None = None) -> None:
    """A queue-operation line the pane's session wrote on its own."""
    d = {"type": "queue-operation", "operation": op, "timestamp": iso(int(time.time() * 1000)), "sessionId": SID}
    append(transcript(env), [d if content is None else {**d, "content": content}])

# ── what the transcript says ──────────────────────────────────────────────────────────────────────────────────
def transcript(env) -> Path:
    d = env.claude / "projects" / TR.project_slug("/tmp")
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{SID}.jsonl"

def iso(ms: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms / 1000)) + f".{ms % 1000:03d}Z"

def user_line(text: str, ms: int, uuid: str) -> dict:
    return {"type": "user", "uuid": uuid, "timestamp": iso(ms), "sessionId": SID, "message": {"role": "user", "content": text}}

def append(path: Path, lines: list[dict]) -> None:
    with path.open("a", encoding="utf-8") as f:
        for d in lines:
            f.write(json.dumps(d) + "\n")

def append_at_once(path: Path, lines: list[dict]) -> None:
    """append() in one step: the running outbox reads the file as it was or as it is after, never half written."""
    tmp = path.with_name(path.name + ".part")
    tmp.write_text((path.read_text() if path.exists() else "") + "".join(json.dumps(d) + "\n" for d in lines))
    os.replace(tmp, path)

def queued_before(env, text: str, pid: int, proc_start: str | None, uploads: tuple = ()) -> dict:
    """An entry the outbox typed earlier, by a process that is gone (or is this one)."""
    # The entry is made apart and put into the running outbox already queued, in one step. `box.add` then `box.update` leaves a held entry in
    # the outbox between the two, and a tick of the running loop landing there (a slow runner) types it into the pane.
    box = env.app.state.outbox
    with tempfile.TemporaryDirectory() as scratch:
        e, _ = OB.Outbox(Path(scratch)).add(NAME, text, list(uploads))
    e.update(state=OB.QUEUED, sentAt=int(time.time() * 1000), pid=pid, procStart=proc_start, sessionId=SID)
    box._load(NAME).append(e)
    box._save(NAME)
    return e

VIDEO_REF = "0123456789abcdef0123456789abcdef/clip.mp4"

def filler(n: int, start_ms: int, tag: str = "demo-a") -> list[dict]:
    """n owner lines after start_ms, one ms apart: a long turn's worth of transcript."""
    return [user_line(f"{tag} line {i}", start_ms + i, f"00000000-0000-4000-8000-{i:012d}") for i in range(n)]
