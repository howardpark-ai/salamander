"""The card of a choice window (the /model picker) for a session the registry does not know yet: api/s/<pid>/dialog finds the pane by the
session's tmux name (`?name=`) instead of answering 404.

The rules held here:
  - with a registry row the row's own pane is read, the name is not looked at (the registry path first);
  - with no row and a name whose tmux session is live, the card of what that pane shows is answered, and {"card": null} when it shows none;
  - with no row and no name, an unknown name, or the shell drawer's session, 404 as before and nothing read;
  - a numberless picker (/theme) is no card.
No tmux here: the pane is a captured screen (tests/fixtures) and tmux is a stub that records what it was asked.
"""

import fnmatch
import json
import os
from pathlib import Path
from urllib.parse import urlencode

import pytest
from starlette.testclient import TestClient

from sala_web import sessions as S
from sala_web import tmuxio as T
from sala_web.app import create_app
from sala_web.config import SHELL_SESSION, Settings

FIX = Path(__file__).parent / "fixtures"
THEME = "● Done.\n\n Theme\n Choose the text style that looks best with your terminal\n\n ❯ Dark mode ✔\n   Light mode\n\n Enter to select · Esc to cancel\n"


@pytest.fixture
def world(tmp_path, monkeypatch):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    w = {"screen": (FIX / "capture-overlay-model-picker.txt").read_text(), "asked": [], "live": {"sala-new": ("$1", "%9"), SHELL_SESSION: ("$2", "%3"), "alpha": ("$0", "%5")}, "captured": []}

    async def run_tmux(_settings, *args, **kw):
        # tmux's own reading of `-t =<name>`: the `=` does not force an exact match; a prefix, a wildcard, `$id` and `session:window` all resolve
        w["asked"].append(args)
        assert args[0] == "list-panes"
        sess = args[args.index("-t") + 1].lstrip("=").split(":", 1)[0]
        fmt = args[args.index("-F") + 1]
        if sess.startswith("$"):
            hits = [n for n, (sid, _) in w["live"].items() if sid == sess]
        elif any(c in sess for c in "*?["):
            hits = [n for n in w["live"] if fnmatch.fnmatchcase(n, sess)]
        else:
            hits = [n for n in w["live"] if n == sess] or [n for n in w["live"] if n.startswith(sess)]
        if not hits:
            raise T.TmuxError("can't find session")
        return "".join(fmt.replace("#{session_name}", n).replace("#{pane_id}", w["live"][n][1]) + "\n" for n in hits[:1])

    async def capture(_settings, pane_id):
        w["captured"].append(pane_id)
        return w["screen"]

    async def pane_pid(_settings, pane_id):
        return os.getpid()

    monkeypatch.setattr(T, "run_tmux", run_tmux)
    monkeypatch.setattr(T, "capture", capture)
    monkeypatch.setattr(T, "pane_pid", pane_pid)
    client = TestClient(create_app(settings))
    w["get"] = lambda pid, query="": client.get(f"/api/s/{pid}/dialog{query}")
    w["register"] = lambda pid: (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": "aaaaaaaa-0000-0000-0000-000000000000", "cwd": "/tmp", "name": "me", "status": "idle",
         "tmux": "me:@0.%7", "procStart": S.proc_start(pid)}))
    return w


def test_a_session_with_no_registry_row_is_found_by_its_tmux_name(world):
    r = world["get"](4242424, "?name=sala-new")
    assert r.status_code == 200, r.text
    card = r.json()["card"]
    assert card is not None and card["kind"] == "choice" and len(card["options"]) >= 2
    assert world["captured"] == ["%9"]


def test_no_name_an_unknown_name_and_the_shell_session_stay_404_and_read_nothing(world):
    assert world["get"](4242424).status_code == 404
    assert world["get"](4242424, "?name=nobody").status_code == 404
    assert world["get"](4242424, f"?name={SHELL_SESSION}").status_code == 404
    assert world["captured"] == []


def test_the_registry_path_comes_first(world):
    world["register"](os.getpid())
    world["live"]["wrong"] = ("$7", "%1")
    r = world["get"](os.getpid(), "?name=wrong")
    assert r.status_code == 200 and r.json()["card"] is not None
    assert world["captured"] == ["%7"] and world["asked"] == []


@pytest.mark.parametrize("name", ["alp", "al*", "al?", "$0", "alpha:0", "alpha:1.0", "alpha:", "=alpha", "-alpha", "alpha beta", "al[p]ha",
                                  "sala-shel", "sala-shell:", "sala-*", "sala-shell:0", "$2"])
def test_a_name_that_tmux_would_widen_reads_nothing(world, name):
    r = world["get"](4242424, "?" + urlencode({"name": name}))
    assert r.status_code == 404, (name, r.text)
    assert world["captured"] == []


def test_an_exact_valid_name_still_works_beside_longer_ones(world):
    world["live"]["sala-new-2"] = ("$8", "%8")
    r = world["get"](4242424, "?name=sala-new")
    assert r.status_code == 200 and r.json()["card"] is not None
    assert world["captured"] == ["%9"]


def test_a_numberless_picker_and_an_ordinary_screen_are_no_card(world):
    for screen in (THEME, (FIX / "capture-empty.txt").read_text()):
        world["screen"] = screen
        r = world["get"](4242424, "?name=sala-new")
        assert r.status_code == 200 and r.json() == {"card": None}


def test_a_picker_under_the_startup_banner_has_the_question_line_as_its_title(world):
    # a fresh pane: the banner's box is drawn with U+2594 (upper one eighth block) and nothing else sits between it and the picker
    border = chr(0x2594) * 60
    world["screen"] = "\n".join([border, " Claude Code v2.1.332", " Opus 5.5 · Claude API  ~/project", border, "Select model",
                                 "  1. Default     Use the default model (currently Opus 5.5)", "  2. Sonnet 5.5  Custom Sonnet model",
                                 "❯ 3. Opus 5.5 ✔  Custom Opus model", "", "s to use this session only · Enter to save · Esc to cancel", ""])
    card = world["get"](4242424, "?name=sala-new").json()["card"]
    assert card["title"] == "Select model"
    assert chr(0x2594) not in card["text"] and "Claude Code" not in card["text"]
    assert [o["n"] for o in card["options"]] == [1, 2, 3]
