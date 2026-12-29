"""A refusal the chat page words itself carries a stable code (a limit as a number) beside the server's own words."""

from __future__ import annotations

import pytest

from sala_web import spawn as SP
from test_upload_files import make

OP = "1760600000-4242"
PLAN = "✗ refused: the plan (salamander wake x --dry-run) did not pass (exit 1) — nothing queued\n"

# the reasons `sala wake` gives (lib/wake.sh, lib/common.sh, lib/owner.py, lib/op.sh), as its plan prints them
REASONS = [
    ("x: its pane-map row has no conversation id", "noConversation"),
    ("x: its conversation is live already (pid 7 in y); a conversation is never resumed twice", "liveElsewhere"),
    ("x: 'x' is on this machine's never-start list (SALA_NEVER_START_FILE, f): another machine owns the name",
     "listed"),
    ("x: 'x' is not on this machine's only-these-names list (SALA_ONLY_START_FILE, f)", "listed"),
    ("x: a move of it to this machine is not finished: salamander move --settle x", "movingIn"),
    ("x: owner record: 'x' is owned by demo-box", "otherMachine"),
    ("x: owner record: stackshot did not answer, so nothing is changed", "owner"),
    ("x: no tmux server running — start it first", "noTmux"),
    ("x: not in the pane map, nothing to recreate it from", "notInMap"),
]


@pytest.mark.parametrize("reason, why", REASONS, ids=[r[1] for r in REASONS])
def test_a_refused_wake_says_which_reason(reason, why):
    status, body = SP.parse_wake(1, f"   [dry-run] would refuse: {reason}\n", PLAN, "x")
    assert (status, body["code"], body.get("why")) == (409, "refused", why), body
    assert "did not pass" in body["error"]   # other callers keep the words
    if why == "otherMachine":
        assert body["machine"] == "demo-box"


def test_a_refusal_with_no_known_reason_carries_no_why():
    assert "why" not in SP.parse_wake(3, "", "refused: something new\n", "x")[1]


def test_an_exit_without_a_queued_operation_says_so():
    assert SP.parse_wake(0, "something else\n", "", "x")[1].get("why") == "noOp"


@pytest.mark.parametrize("state, result, why", [
    ("stuck", "systemd-run refused to launch its unit sala-op-1", "launch"),
    ("stuck", "its runner (unit sala-op-1) ended without a result, and the stuck handler could not be launched",
     "noResult"),
    ("stuck", "a reboot or power-off is under way", "reboot"),
    ("stuck", "it conflicts with queued op 1 (wake x, from y): both name the same session", "busy"),
    ("stuck", "salamander wake x exited 1: ✗ x: marker off, not resumed — no verdict from revive", "notResumed"),
    ("cancelled", "", "cancelled"),
])
def test_a_wake_operation_that_failed_says_which_reason(tmp_path, state, result, why):
    (tmp_path / "ops").mkdir()
    (tmp_path / "ops" / f"{OP}.op").write_text(f"verb=wake\nstate={state}\nresult={result}\narg=x\n", encoding="utf-8")
    rec = SP.op_status(tmp_path, OP)
    assert rec.get("why") == why and rec["result"] == result, rec


@pytest.mark.parametrize("kw, ctype, params, size, status, code, limit", [
    ({"max_upload_bytes": 900}, "image/png", None, 901, 413, "imageTooBig", 900),
    ({"max_file_upload_bytes": 1000}, "application/octet-stream", {"name": "a.bin"}, 3000, 413, "fileTooBig", 1000),
    ({}, "text/plain", None, 1, 415, "imageType", None),
    ({}, "image/png", None, 0, 400, "empty", None),
    ({}, "application/octet-stream", {"name": "a.bin"}, 0, 400, "empty", None),
], ids=["image-limit", "file-limit", "type", "empty-image", "empty-file"])
def test_a_refused_upload_carries_its_code(tmp_path, kw, ctype, params, size, status, code, limit):
    c, _st = make(tmp_path, **kw)
    r = c.post("/api/upload", params=params, content=b"v" * size, headers={"Content-Type": ctype})
    d = r.json()
    assert (r.status_code, d.get("code"), d.get("limit")) == (status, code, limit) and d["error"], d


def test_a_full_disk_carries_the_free_space_floor(tmp_path):
    c, st = make(tmp_path)
    st.min_free_bytes = 10**18
    d = c.post("/api/upload", params={"name": "x.bin"}, content=b"12345",
               headers={"Content-Type": "application/octet-stream"}).json()
    assert (d.get("code"), d.get("limit")) == ("diskFloor", 10**18), d
