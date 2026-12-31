"""The conversations the page never shows (transcript.HIDDEN): not searched, and opened by id they answer as a transcript that is not there.

Every id here is made up; its hash is put into the set for the test, beside a neighbour conversation that must read as before."""

from __future__ import annotations

import base64
import hashlib
import json
import os

import pytest
from starlette.testclient import TestClient

import test_search as T
from test_search import tree  # noqa: F401  (the fixture)
from conftest import transcript_line
from helpers_sleeping_sessions import NAME, live_row, no_tmux_names, settings_for, wake  # noqa: F401  (the fixtures)
from sala_web import chatthread as CTH
from sala_web import chatview as CV
from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web.app import create_app

GONE = "abcdef00-0000-4000-8000-0000000000aa"       # made up: the conversation left out
NEAR = "abcdef00-0000-4000-8000-0000000000bb"       # its neighbour
ABSENT = "abcdef00-0000-4000-8000-0000000000cc"     # no file at all
LINE_ID = "abcdef00-0000-4000-8000-00000000000d"
CWD = "/w/work-a"
PNG = b"\x89PNG\r\n\x1a\n made up"


@pytest.fixture(autouse=True)
def left_out(monkeypatch):
    monkeypatch.setattr(TR, "HIDDEN", TR.HIDDEN | {hashlib.sha256(GONE.encode()).hexdigest()})


def write(projects, sid: str, cwd: str = CWD):
    d = projects / TR.project_slug(cwd)
    d.mkdir(parents=True, exist_ok=True)
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(PNG).decode()}}
    f = d / f"{sid}.jsonl"
    f.write_text(transcript_line("user", [{"type": "text", "text": "a made up question"}, image], LINE_ID))
    return f


def test_the_set_in_the_code_holds_exactly_the_one_value(monkeypatch):
    monkeypatch.undo()
    assert TR.HIDDEN == {"b19ec1d38c6d66d4989a4e0ffb5500d1a9d50d3b7851ec54357acdbc7c9b65b7"}


def test_search_finds_the_neighbour_and_neither_its_file_nor_its_subagents(tree):  # noqa: F811
    for sid in (GONE, GONE.upper(), NEAR):
        tree.write(sid, T.text("user", "needle", 1, "own-" + sid))
        tree.write(sid, T.text("assistant", "needle", 1, "sub-" + sid), sub="a" + sid[-2:])
    d = tree.run("needle")
    assert {h["uuid"] for h in d["results"]} == {"own-" + NEAR, "sub-" + NEAR}
    assert d["files"] == {"scanned": 2, "inRange": 2, "all": 2}


@pytest.mark.parametrize("asked", [GONE, GONE.upper()])
@pytest.mark.parametrize("cwd", [CWD, ""])      # the direct path, and the search over every project
def test_no_path_is_given_for_it(tmp_path, asked, cwd):
    write(tmp_path, asked)
    near = write(tmp_path, NEAR)
    assert TR.transcript_path(tmp_path, cwd, asked) is None
    assert TR.transcript_path(tmp_path, cwd, NEAR) == near


@pytest.mark.parametrize("asked", [GONE, GONE.upper()])
@pytest.mark.parametrize("route", ["/api/image/{}/%s/1/-1", "/api/file-image/{}/%s/0/0", "/api/md-image/{}/%s/0/0"])
def test_an_image_of_it_is_answered_as_one_of_no_transcript(tmp_path, wake, asked, route):  # noqa: F811
    s = settings_for(tmp_path, wake)
    write(s.projects_dir, asked)
    write(s.projects_dir, NEAR)
    c = TestClient(create_app(s))
    url = route % LINE_ID
    got, absent = c.get(url.format(asked)), c.get(url.format(ABSENT))
    assert (got.status_code, got.content) == (absent.status_code, absent.content) and got.status_code == 404
    if url.startswith("/api/image/"):
        assert c.get(url.format(NEAR)).content == PNG


@pytest.mark.parametrize("asked", [GONE, GONE.upper()])
@pytest.mark.parametrize("query", [{}, {"around": "0"}])
@pytest.mark.parametrize("live", [False, True])      # a running session's route, else a sleeping one's
def test_the_transcript_routes_answer_as_for_a_missing_file(tmp_path, wake, asked, query, live):  # noqa: F811
    if not live:
        wake.sleeper(uuid=asked, cwd=CWD)
    s = settings_for(tmp_path, wake, live=[live_row(os.getpid(), "live-a", asked)] if live else None)
    write(s.projects_dir, asked)
    url = f"/api/s/{os.getpid()}/transcript" if live else f"/api/sleeping/{NAME}/transcript"
    r = TestClient(create_app(s)).get(url, params=query)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["messages"] == [] and d["path"] is None and "made up question" not in r.text


def session(sid: str) -> S.Session:
    return S.Session(pid=0, session_id=sid, name="chat-a", cwd=CWD, status="idle", tmux="")


@pytest.mark.parametrize("asked", [GONE, GONE.upper()])
def test_the_chat_views_answer_as_for_a_missing_file(tmp_path, asked):
    write(tmp_path, asked)
    kw = dict(name="chat-a", projects_dir=tmp_path, owner="Rowan", n=50, before=None, after=None, host="", cache={})
    for read in (lambda s: CTH.answer(sess=s, around=None, **kw), lambda s: CTH.answer(sess=s, around="0", **kw), lambda s: CV.answer(sess=s, **kw)):
        assert read(session(asked)) == read(session(ABSENT))


@pytest.mark.parametrize("asked", [GONE, GONE.upper()])
def test_a_search_hit_naming_it_opens_nothing(tmp_path, asked):
    write(tmp_path, asked)
    write(tmp_path, NEAR)
    write(tmp_path, LINE_ID)
    kw = dict(name="chat-a", sess=session(NEAR), projects_dir=tmp_path, at="0", host="")
    assert CTH.entry_answer(session=LINE_ID, **kw)["messages"]      # another conversation named by a hit still opens
    got = CTH.entry_answer(session=asked, **kw)
    assert got["messages"] == [] and got == CTH.entry_answer(session=ABSENT, **kw)
