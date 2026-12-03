"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import os
import pytest
from datetime import datetime, timedelta, timezone
from sala_web import sessions as S
from sala_web import spend as SPD

from helpers_lane_dormant import world
from test_spend import World

ZONE = timezone(timedelta(hours=4))   # Asia/Dubai, the zone conftest pins

NOW = datetime.now(timezone.utc)

START = SPD.month_start(NOW)

WHEN = max(NOW - timedelta(hours=1), START + timedelta(seconds=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")   # in this KST month, always

READY = ("document.querySelectorAll('#q-cards .s-card').length === 2 && !document.querySelector('#q-cards .s-card.q-pending')"
         " && document.querySelectorAll('#q-cards .s-card .lane-chip:not(.lane-chip-pending)').length === 2")

# every spend card, as a reader sees it
SCARDS = """(() => [...document.querySelectorAll(%s)].map((c) => { const t = (s) => (c.querySelector(s) || {}).textContent || null;
  const list = (h) => { const l = [...c.querySelectorAll('.s-list')].find((x) => x.querySelector('.s-h').textContent === h);
    return l ? [...l.querySelectorAll('.s-row')].map((r) => ({ name: r.querySelector('.s-name').textContent, usd: r.querySelector('.s-usd').textContent,
      share: r.querySelector('.s-share').textContent, link: (r.querySelector('.s-name a') || {}).getAttribute ? r.querySelector('.s-name a').getAttribute('href') : null })) : null; };
  const more = c.querySelector('.s-more');
  return { cls: c.className, pills: [...c.querySelectorAll('.q-head .sp-pill:not(.lane-chip)')].map((p) => p.textContent), chips: [...c.querySelectorAll('.q-head .lane-chip')].map((x) => x.textContent),
    chipCls: (c.querySelector('.q-head .lane-chip') || {}).className || null, figure: t('.c-month .c-v'), key: t('.c-month .c-k'), est: t('.s-est'), about: t('.s-est-row .exp-pop'),estTitle: (c.querySelector('.s-est') || {}).title || null,
    models: list('By model'), sessions: list('Sessions'), more: more ? { text: more.textContent, href: more.getAttribute('href') } : null,
    warns: [...c.querySelectorAll('.c-warn')].map((x) => x.textContent), err: t('.q-err'), dormant: t('.q-dormant-line'),
    plain: [...c.querySelectorAll('.c-line:not(.c-warn):not(.c-foot)')].map((x) => x.textContent), foot: [...c.querySelectorAll('.c-foot:not(.s-est):not(.c-weeks)')].map((x) => x.textContent),
    details: !!c.querySelector('.q-details'), pending: c.classList.contains('q-pending'), text: c.textContent }; }))()"""


def cards(browser, where="'#q-cards .s-card'"):
    return browser.evaluate(SCARDS % where)


def card_of(got, lane):
    return next(c for c in got if "lane-" + lane in c["cls"])


class Aws(World):
    """test_spend.py's World over the directories of test_lane_dormant.py's `world` (the app the page talks to)."""

    def __init__(self, world):
        s = world["settings"]
        self.tmp, self.settings, self.claude, self.sala, self.state, self.rows = world["tmp"], s, s.claude_dir, s.sala_state_dir, s.state_dir, []
        self.sala.mkdir(parents=True, exist_ok=True)

    def live(self, sid, name):
        """A live session in the registry of ~/.claude/sessions: this test process, which proc_lane is told runs on aws-platform."""
        pid = os.getpid()
        (self.claude / "sessions").mkdir(parents=True, exist_ok=True)
        (self.claude / "sessions" / f"{pid}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": sid, "name": name, "cwd": "/home/alex", "status": "idle", "tmux": "x:@0.%0", "procStart": S.proc_start(pid)}))


@pytest.fixture
def aws(world, monkeypatch):
    monkeypatch.setattr(S, "proc_lane", lambda pid: "aws-platform")
    return Aws(world)
