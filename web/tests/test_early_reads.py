"""The page asks for its view's data at the top of the head (index.html), so that the request waits for no stylesheet and no script.

What a wrong answer costs: an address read twice (one request wasted on every load), a failed or stale early answer handed to the app in place of a read,
or a sign-in that ended and that signin.js never hears of. Held here: which addresses each view
asks for, when an early answer is handed over and when the address is asked again (the words between the markers, run in node), and where the script stands
in the page. test_early_reads_ui.py loads the views in a browser. All names are invented."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static"
INDEX = STATIC / "index.html"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

WORDS = r"""
const text = require('fs').readFileSync(process.argv[1], 'utf8');
const words = /\/\/ <early-words>[^\n]*\n([\s\S]*?)\/\/ <\/early-words>/.exec(text)[1];
const { EARLY_MS, earlyReads, earlyFetch } = new Function(words + 'return { EARLY_MS, earlyReads, earlyFetch };')();
"""


def node(program: str) -> object:
    out = subprocess.run([NODE, "-e", WORDS + program, str(INDEX)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_script_stands_above_the_stylesheets_and_every_script_that_reads():
    page = INDEX.read_text(encoding="utf-8")
    at = page.index("// <early-words>")
    assert at < page.index('rel="stylesheet" href=') and at < page.index('<script src="'), "it waits for no sheet and signin.js wraps its fetch"


@needs_node
@pytest.mark.parametrize("path, reads", [
    ("overview", ["api/sessions", "api/overview?cached=1"]),
    ("jobs", ["api/jobs"]),
    ("jobs/demo-job", ["api/jobs"]),
    ("jobs/demo-job/on/demo-box", ["api/jobs"]),
    ("s/demo-session", ["api/sessions"]),
])
def test_a_view_asks_for_what_it_draws_from(path, reads):
    got = node(f"console.log(JSON.stringify(earlyReads({json.dumps(path)})));")
    assert got == ["api/config", "api/prefs", "api/lane-names", *reads]


@needs_node
@pytest.mark.parametrize("path", ["", "chat", "new", "usage", "search", "board", "static/app.js", "overview/x"])
def test_another_address_asks_for_nothing(path):
    assert node(f"console.log(JSON.stringify(earlyReads({json.dumps(path)})));") == []


@needs_node
def test_an_answer_is_handed_over_once_and_anything_else_is_asked_as_before():
    got = node(r"""
    const asked = [], real = (input, init) => { asked.push([input, (init && (init.method || init.redirect)) || '']); return Promise.resolve('fresh'); };
    let now = 1000;
    const answers = new Map([['http://h/a/api/one', Promise.resolve('early')], ['http://h/a/api/bad', Promise.resolve(null)],
      ['http://h/a/api/put', Promise.resolve('early')], ['http://h/a/api/old', Promise.resolve('early')], ['http://h/a/api/probe', Promise.resolve('early')]]);
    const f = earlyFetch(real, 'http://h/a/', answers, now, () => now);
    (async () => {
      const got = [await f('api/one', { cache: 'no-store' }), await f('api/one', { cache: 'no-store' }),   // the second read asks
        await f('api/bad'),                                             // not a 2xx: asked again
        await f('api/put', { method: 'PUT' }), await f('api/put'),      // a write passes; the read after it still takes the answer
        await f('api/probe', { redirect: 'manual' }), await f('api/never')];
      now += EARLY_MS + 1;
      got.push(await f('api/old'));                                     // too old to hand over
      console.log(JSON.stringify({ got, asked }));
    })();
    """)
    assert got["got"] == ["early", "fresh", "fresh", "fresh", "early", "fresh", "fresh", "fresh"]
    assert got["asked"] == [["api/one", ""], ["api/bad", ""], ["api/put", "PUT"], ["api/probe", "manual"], ["api/never", ""], ["api/old", ""]]


def test_the_block_is_in_the_page_once():
    assert len(re.findall(r"<early-words>", INDEX.read_text(encoding="utf-8"))) == 1
