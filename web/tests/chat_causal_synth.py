"""Made-up transcripts for the causal rule's cost and equivalence tests (test_chat_causal.py): a random transcript that grows by steps. Every name is invented."""

from __future__ import annotations

import datetime
import json
import random

from test_strip_facts import CODE, notice, say, sent, use

OWNER = "Rowan"
SCHED = "Another Claude session sent a message:\n[stackshot message] from chat-timer · Sat 10:00 · to chat-test\n\n[scheduled-turn] Summarize the night."
BASE = 1_790_000_000.0          # the made-up transcript's first second (epoch)


def stamp(sec: float, base: float = BASE) -> str:
    return datetime.datetime.fromtimestamp(base + sec, datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Synth:
    """Human questions that launch background work (an Agent, a Bash, a stackshot message), task notices and the replies that digest them (some marked
    `[for Rowan]`, some stubs, some labeled), a peer's reply by message id, scheduled turns, the person's line into an open turn, tool results, sidechain
    lines. `grow(n)` appends about n lines; `text()` is the file's text (`cut`: the last line half written)."""

    def __init__(self, seed: int, base: float = BASE):
        self.base = base
        self.r = random.Random(seed)
        self.lines: list = []
        self.sec = 0.0
        self.n = 0
        self.pending: list = []          # launch ids not yet ended
        self.mids: list = []             # message ids not yet answered

    def uid(self, p):
        self.n += 1
        return f"{p}{self.n}"

    skew = False            # a line's time may be earlier than the line before it (a clock that steps back)

    def put(self, d):
        self.sec += self.r.choice((0.4, 1.0, 2.5, 9.0))
        if self.skew and self.r.random() < 0.08:
            self.sec = max(0.0, self.sec - self.r.choice((3.0, 20.0, 200.0)))
        self.lines.append({**d, "timestamp": stamp(self.sec, self.base)})

    def u(self, text, origin="human", **kw):
        d = {"type": "user", "uuid": self.uid("u"), "isSidechain": False, "message": {"role": "user", "content": text}}
        if origin:
            d["origin"] = {"kind": origin}
        d.update(kw)
        self.put(d)

    def a(self, content, stop="end_turn", **kw):
        self.put({"type": "assistant", "uuid": self.uid("a"), "isSidechain": False,
                  "message": {"role": "assistant", "model": "m", "stop_reason": stop, "content": content}, **kw})

    def reply(self):
        k = self.r.random()
        if k < 0.07:
            text = "No response requested."
        elif k < 0.17:
            text = f"[for {OWNER}] urgent: {self.uid('x')} needs a look."
        elif k < 0.27:
            text = self.r.choice(("[pre-answer] ", "[answer] ")) + f"note {self.uid('x')}."
        elif k < 0.32:
            return
        else:
            text = f"Reply {self.uid('x')}: all clear."
        self.a(say(text))

    def launch(self):
        k, i = self.r.random(), self.uid("toolu_")
        if k < 0.45:
            self.a(use(i, "Agent", description="look", run_in_background=True), "tool_use")
            self.pending.append(i)
        elif k < 0.7:
            self.a(use(i, "Bash", command="sleep 1", run_in_background=True), "tool_use")
            self.pending.append(i)
        elif k < 0.85:
            self.a(use(i, "mcp__portal__portal_codemode_execute", code=CODE), "tool_use")
            mid = "m-%08x" % self.r.getrandbits(32)
            self.put({k_: v for k_, v in sent(i, 0, mid, uuid=self.uid("res")).items() if k_ != "timestamp"})
            self.mids.append(mid)
        else:
            self.a(use(i, "Read", file_path="/x"), "tool_use")
            self.put({"type": "user", "uuid": self.uid("res"), "isSidechain": False,
                      "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": "ok"}]}})

    def step(self):
        k = self.r.random()
        if k < 0.30:
            self.u(f"question {self.uid('q')}: please check the build")
            for _ in range(self.r.choice((0, 1, 1, 2, 3))):
                self.launch()
            self.reply()
        elif k < 0.58 and self.pending:
            i = self.pending.pop(self.r.randrange(len(self.pending)))
            self.u(notice(i, self.r.choice(("completed", "completed", "completed", "killed", "failed"))), origin="task-notification")
            if self.r.random() < 0.15:
                self.u(f"quick thought {self.uid('q')}")
            self.reply()
        elif k < 0.64:
            self.u(notice(self.uid("toolu_zz")), origin="task-notification")
            self.reply()
        elif k < 0.74 and self.mids:
            mid = self.mids.pop(self.r.randrange(len(self.mids)))
            self.u(f"[stackshot message] from p · 2026-12-07 10:00 KST · id m-{self.r.getrandbits(32):08x} · re {mid}\nthe peer says it is fixed", origin="peer", isMeta=True)
            self.reply()
        elif k < 0.78:
            self.u(SCHED, origin="peer", isMeta=True)
            self.reply()
        elif k < 0.84:
            self.u("[stackshot message] from p · 2026-12-07 10:00 KST\nunrelated news", origin="peer", isMeta=True)
            self.reply()
        elif k < 0.90:
            self.launch()
        elif k < 0.94:
            self.put({"type": "assistant", "uuid": self.uid("sc"), "isSidechain": True, "message": {"role": "assistant", "model": "m", "content": say("side")}})
        else:
            self.reply()

    def grow(self, n_lines: int):
        end = len(self.lines) + n_lines
        while len(self.lines) < end:
            self.step()

    def text(self, cut: bool = False) -> str:
        out = "".join(json.dumps(d) + "\n" for d in self.lines)
        return out[:-9] if cut else out
