"""Replay a real chat transcript against the real chat-rendered.log and print the rows the "in progress" panel WOULD show (stage G4a-3a; manual, not a test, not run in CI).

    uv run --no-project python tools/strip_replay.py TRANSCRIPT [--state-dir DIR] [--moments 5] [--text 20] [--hours 24]

TRANSCRIPT is a session's transcript (~/.claude/projects/<slug>/<sessionId>.jsonl; a copy of its last few dozen MB is enough: it is read from its end).
DIR holds chat-rendered.log and chat-rendered.log.1 (default: $SALA_WEB_SALA_STATE, else ~/.local/state/salamander). It reads nothing else, writes nothing, and
prints no message text past --text characters. Moments are spread over the facts' own event times (launches, ends, replies, drawn) in the last --hours; each is
shown in KST. The last line is the time of one cold read_facts (no cache) and one warm one (cache kept).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sala_web import stripfacts as SF  # noqa: E402
from sala_web import stripproject as SP  # noqa: E402

KST = timezone(timedelta(hours=9))


def kst(t: float | None) -> str:
    return "-" if t is None else datetime.fromtimestamp(t, KST).strftime("%m-%d %H:%M:%S")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("transcript", type=Path)
    ap.add_argument("--state-dir", type=Path, default=Path(os.environ.get("SALA_WEB_SALA_STATE") or Path.home() / ".local" / "state" / "salamander"))
    ap.add_argument("--moments", type=int, default=5)
    ap.add_argument("--text", type=int, default=20)
    ap.add_argument("--hours", type=float, default=24)
    a = ap.parse_args()
    logs = [a.state_dir / "chat-rendered.log.1", a.state_dir / "chat-rendered.log"]
    now = time.time()
    since = now - a.hours * 3600

    t0 = time.perf_counter()
    cache: dict = {}
    facts = SF.read_facts(a.transcript, logs, now, since, cache)
    cold = time.perf_counter() - t0
    t0 = time.perf_counter()
    SF.read_facts(a.transcript, logs, now, since, cache)
    warm = time.perf_counter() - t0
    facts["session"] = {"state": "alive"}

    print(f"facts: messages={len(facts['messages'])} launched={len(facts['launched'])} "
          f"(agent={sum(w['kind'] == 'agent' for w in facts['launched'])} bash={sum(w['kind'] == 'bash' for w in facts['launched'])} "
          f"message={sum(w['kind'] == 'message' for w in facts['launched'])}) ends={len(facts['ends'])} replies={len(facts['replies'])} drawn={len(facts['drawn'])}")
    print(f"window: capped={facts['window_capped']} oldest covered {kst(facts['oldest_covered'])} KST")
    events = sorted({r["ts"] for k in ("launched", "ends", "replies", "drawn") for r in facts[k] if since <= r["ts"] <= now})
    if not events:
        print("no event in the window")
    else:
        n = max(1, a.moments)
        picks = sorted({events[round(i * (len(events) - 1) / max(1, n - 1))] for i in range(n)})
        for at in picks:
            now_at = at + 1
            rows = SP.project(facts, now_at)
            print(f"\n{kst(now_at)} KST: {len(rows)} row(s)")
            for r in rows:
                print(f"  {r.state:8} {r.why:8} since {kst(r.since)}  {r.text[:a.text]!r}  answer={r.answer[:8] or '-'}" + (f" cross={r.cross}" if r.cross else ""))
    print(f"\ntiming: read_facts cold {cold * 1000:.0f} ms, warm {warm * 1000:.1f} ms (transcript {a.transcript.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
