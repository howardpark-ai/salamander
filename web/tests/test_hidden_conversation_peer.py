"""The conversations the page never shows (transcript.HIDDEN), asked for by another machine with a peer key,
and the far answer this machine builds anew. Every id and word is made up; the hash is put into the set for the test."""

from __future__ import annotations

import hashlib
import time

import httpx2
import pytest

from sala_web import front as FR
from sala_web import transcript as TR
from test_front import PID, Q, configure, serving
from test_peers import KEYED, certificate, clean, here, make_app  # noqa: F401  (fixtures)

GONE = "abcdef00-0000-4000-8000-0000000000aa"       # made up: the conversation left out
NEAR = "abcdef00-0000-4000-8000-0000000000bb"       # its neighbour


@pytest.fixture(autouse=True)
def left_out(monkeypatch):
    monkeypatch.setattr(TR, "HIDDEN", TR.HIDDEN | {hashlib.sha256(GONE.encode()).hexdigest()})


@pytest.mark.parametrize("gone", [GONE, GONE.upper()])
def test_a_peer_neither_finds_nor_opens_it(tmp_path, monkeypatch, certificate, here, gone):
    # the last session written is the one live at PID on the other machine
    app = make_app(tmp_path / "a", [(NEAR, "secretword near"), (gone, "secretword gone")])
    with serving(app, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        r = here.get(Q)
        assert r.status_code == 200, r.text
        assert [h["session"] for h in r.json()["results"]] == [NEAR]
        opened = here.get(f"/api/s/{PID}/transcript?host=vm-a")
        assert opened.status_code == 200 and opened.json()["messages"] == [] and "secretword" not in opened.text
        with httpx2.Client(base_url=url, verify=False) as far:      # the other machine's own answer to the peer key
            found = far.get(Q.replace("&host=vm-a", ""), headers=KEYED)
            assert [h["session"] for h in found.json()["results"]] == [NEAR]
            opened = far.get(f"/api/s/{PID}/transcript", headers=KEYED)
            assert opened.status_code == 200 and opened.json()["messages"] == [] and "secretword" not in opened.text


def test_a_far_answer_that_still_names_it_is_cut():
    hit = {"name": "bob", "kind": "messages", "role": "front", "ts": 1767225600000, "snippet": [["made up", 0]]}
    doc = {"results": [{**hit, "session": GONE},
                       {**hit, "session": GONE.upper(), "sub": True},
                       {**hit, "session": NEAR}]}
    assert [h["session"] for h in FR.clean_search(doc, "vm-a", set(), time.time())["results"]] == [NEAR]
