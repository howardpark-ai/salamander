"""In the Android app a board item or canvas link opens on the board that serves the page (static/applinks.js, applinks.py).

The app holds a session on the board address its pages are opened from and none on the board's browser address, which the chat's links name. Held: the
app's page names the boards and a browser's page does not; the rewrite, run in node, of every form of link; in a headless Chromium (test_app_links_ui.py)
the press itself. All names and addresses are invented (example.test)."""

from __future__ import annotations

import html
import json
import re
import subprocess

import pytest

from sala_web import app as A
from helpers_v3_shell import NODE, app_client, needs_node, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

BOARD = "https://board.example.test"
HERE = "https://app.example.test"
APP_UA = "Mozilla/5.0 (Linux; Android 16; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/141.0.0.0 Mobile Safari/537.36 salaapp/0.5.11"
BROWSER_UA = "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    boards = tmp_path / "boards.toml"
    boards.write_text(f'[boards.pier]\nweb = "{BOARD}/pier"\n[boards.bare]\nurl = "{BOARD}/bare"\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    return app_client(tmp_path, stackshot_web=BOARD, home_board="quay")


def told(client, ua: str, path: str = "/chat"):
    page = client.get(path, headers={"User-Agent": ua}).text
    m = re.search(r'<html[^>]* data-boards="([^"]*)"', page)
    return json.loads(html.unescape(m[1])) if m else None


@pytest.mark.parametrize("path", ["/", "/chat", "/overview"])
def test_the_apps_page_names_the_boards_and_a_browsers_page_does_not(client, path):
    assert told(client, APP_UA, path) == {"home": "quay", "boards": [["quay", BOARD], ["pier", BOARD + "/pier"]]}
    assert told(client, BROWSER_UA, path) is None


def test_a_long_user_agent_still_names_the_app(client):
    assert told(client, "Mozilla/5.0 (" + "x" * 300 + ") salaapp/0.5.11") is not None


AT = {"here": HERE, "base": HERE + "/sessions/", "origins": [BOARD, HERE], "home": "quay",
      "boards": [["quay", BOARD], ["pier", BOARD + "/pier"], ["dock", BOARD + ":8443"]]}
PROGRAM = r"""
const fs = require('fs');
globalThis.window = { addEventListener() {} };
eval(fs.readFileSync(process.argv[1], 'utf8'));
const c = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(c.urls.map((u) => window.SalaAppLinks.rewrite(u, c.at, c.form))));
"""


def rewritten(urls: list[str], form: str) -> list[str]:
    out = subprocess.run([NODE, "-e", PROGRAM, str(A.STATIC / "applinks.js")], input=json.dumps({"urls": urls, "at": AT, "form": form}),
                         capture_output=True, text=True, check=True, timeout=60).stdout
    return json.loads(out)


LINKS = {
    BOARD + "/items/7": "/quay/items/7",
    BOARD + "/items/7/brief": "/quay/items/7",
    BOARD + "/pier/items/7": "/pier/items/7",
    BOARD + ":8443/items/s7": "/dock/items/s7",
    HERE + "/items/7": "/quay/items/7",                 # the path the rail makes of a board link (v3-rail.js rel)
    HERE + "/pier/items/7": "/pier/items/7",
    BOARD + "/?item=pier/7": "/pier/items/7",
    BOARD + "/canvas/4": "/?board=quay&canvas=4",
    BOARD + "/pier/canvas/4/versions/v2": "/?board=pier&canvas=4&v=v2",
    BOARD + "/?board=pier&canvas=4&v=v2": "/?board=pier&canvas=4&v=v2",
    "mockup/4": "/?board=quay&canvas=4",
    "mockup/pier/4": "/?board=pier&canvas=4",
}
AS_THEY_WERE = ["https://code.example.test/o/r/pull/7", BOARD + ":9443/items/7", HERE + "/sessions/chat", BOARD, BOARD + "/closed",
                BOARD + "/items/7/raw", "#m=1", "mailto:a@example.test", ""]


@needs_node
def test_every_form_of_board_link_goes_to_the_apps_board():
    assert rewritten(list(LINKS), "link") == [HERE + to for to in LINKS.values()]
    assert rewritten(AS_THEY_WERE, "link") == AS_THEY_WERE


@needs_node
def test_an_items_page_for_its_answer_frame_is_the_same_page_on_the_apps_board():
    pages = {BOARD + "/items/7": "/quay/items/7", BOARD + "/?item=quay/7": "/quay/items/7", BOARD + "/pier/items/7": "/pier/items/7", BOARD + "/?item=pier/7": "/pier/items/7"}
    assert rewritten(list(pages), "page") == [HERE + to for to in pages.values()]
    assert rewritten([BOARD + "/canvas/4"], "page") == [BOARD + "/canvas/4"]
