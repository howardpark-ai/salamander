"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
from sala_web import transcript as TR

from conftest import transcript_line
from helpers_board_items_ui import wait_for
from helpers_sleeping_sessions import V3_READY, NAME, SLEEP_UUID, open_page, slept

CWD = "/w/work-a"

FIRST = "which branch did the sleeper work on"

SECOND = "the sleeper worked on the demo branch"


def write_transcript(claude_dir, uuid: str = SLEEP_UUID, cwd: str = CWD, texts: list[str] | None = None):
    """The sleeper's conversation on disk: user and assistant lines alternating."""
    texts = texts or [FIRST, SECOND]
    d = claude_dir / "projects" / TR.project_slug(cwd)
    d.mkdir(parents=True, exist_ok=True)
    lines = [transcript_line("user" if i % 2 == 0 else "assistant", [{"type": "text", "text": t}], f"m-{i}") for i, t in enumerate(texts)]
    f = d / f"{uuid}.jsonl"
    f.write_text("".join(lines))
    return f

# ── the browser ─────────────────────────────────────────────────────────────────────────────────────────────
SPY = """(() => { window.__sent = []; window.__mode = "ok"; const real = window.fetch;
  window.fetch = (u, o) => { if (String(u).includes("/send")) { __sent.push({ url: String(u), body: JSON.parse(o.body) });
    if (window.__mode === "notready") return Promise.resolve(new Response(JSON.stringify({ ok: false, error: "no input box in the pane (a window may be open; the Terminal tab shows it); nothing sent", noInputBox: true }),
                                                                          { status: 409, headers: { "Content-Type": "application/json" } }));
    return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "Content-Type": "application/json" } })); }
    return real(u, o); }; return true; })()"""

SPY_WAKE = """(() => { window.__wakePosts = 0; const real = window.fetch;
  window.fetch = (u, o) => { if (String(u).includes("api/wake")) window.__wakePosts++; return real(u, o); }; return true; })()"""


def open_sleeper(browser, served, spy: str = SPY, ready: str = V3_READY) -> None:
    """The page on the sleeper's chat, its list loaded (`ready`: how the page shows that), and the send captured."""
    open_page(browser, served, "#s=" + NAME, ready)
    assert wait_for(browser, "state.sleepView === %s" % json.dumps(NAME), 20.0)
    assert browser.evaluate(spy) is True
    assert browser.evaluate(SPY_WAKE) is True


def sent(browser) -> list[dict]:
    return browser.evaluate("window.__sent")


@pytest.fixture
def readable(slept):
    """The served app with the sleeper and its conversation on disk."""
    write_transcript(slept["settings"].claude_dir)
    return slept
