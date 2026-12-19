"""The request ledger's hooks in the routes (chatledger.py called from routes_outbox.py, routes_chat.py and chatpage.py).

Held here:
  - with the ledger working, a web send opens the row `o:<outbox id>`, a drawn reply to the person closes a row (POST /api/chat/rendered), and a click on a held
    reply (POST /api/chat/open) closes the row that reply answered;
  - with the ledger raising any Exception (OSError or not), no route changes its answer: the send still answers its normal success and still queues, the
    rendered report still records the reply and answers its normal body, the open still answers 200 and still types its one prompt, and the page's
    assemble still returns the same document.

The routes run the real app (the outbox fixture and the served fixture the neighbor tests use). The ledger functions are replaced by a stub that raises.
All names and words are invented. Each test writes under its own tmp_path."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from conftest import NAME
from sala_web import chatledger as LG
from sala_web import chatpage as CP
from sala_web import chatrecord as RC
from sala_web import chatrendered as CR
from sala_web import chatsuperseded as CS
from sala_web import tz as TZ
from helpers_chat_held import call, two_rows_held
from test_chat_open import MIN, live, open_, outbox      # noqa: F401  (live is a fixture)
from helpers_outbox_send import NAME as SEND_NAME, env                         # noqa: F401  (env is a fixture)

BROKEN = [OSError, RuntimeError, ValueError, KeyError]      # an OSError is what a full disk gives, the rest are a bug in the ledger: none may reach the route


def now_ms() -> int:
    return int(time.time() * 1000)


class Boom:
    """A stand-in for one ledger function: raises `exc` on each call and counts the calls (a test that never reaches the hook would pass for nothing)."""

    def __init__(self, exc):
        self.exc, self.calls = exc, 0

    def __call__(self, *a, **kw):
        self.calls += 1
        raise self.exc("a made up ledger failure")


def breaking(monkeypatch, fn: str, exc) -> Boom:
    stub = Boom(exc)
    monkeypatch.setattr(LG, fn, stub)
    return stub


def ids(root) -> dict:
    if not Path(root).is_dir():      # a state dir that was never made holds no row; LG.rows refuses a path that is not a directory
        return {}
    return {r["id"]: (r["state"], r["why"]) for r in LG.rows(root, now_ms(), zone=TZ.zone())}


# ---------- the web send ----------

@pytest.fixture
def chat_env(env, monkeypatch):                          # noqa: F811
    monkeypatch.setenv("SALA_CHAT_SESSION", SEND_NAME)
    return env


def test_a_web_send_opens_the_row_named_by_its_outbox_id(chat_env):
    r = chat_env.post("a made up request")
    assert r.status_code == 200, r.text
    [m] = chat_env.msgs()
    assert ids(chat_env.settings.sala_state_dir) == {"o:" + m["id"]: ("open", "")}


def test_a_web_send_to_a_session_with_a_registry_row_writes_the_id_beside_the_name(chat_env):
    import json
    root = chat_env.settings.sala_state_dir
    root.mkdir(parents=True, exist_ok=True)
    row = {"id": "demo-id-1", "name": SEND_NAME, "pane": SEND_NAME, "state": "live", "aliases": [], "transcripts": []}
    (root / "sessions.json").write_text(json.dumps({"sessions": {row["id"]: row}}))
    assert chat_env.post("a made up request").status_code == 200
    [r] = LG.rows(root, now_ms(), zone=TZ.zone())
    assert (r["session"], r["sid"]) == (SEND_NAME, "demo-id-1")


def test_a_send_to_a_session_that_is_not_the_chat_opens_no_row(env, monkeypatch):      # noqa: F811
    monkeypatch.setenv("SALA_CHAT_SESSION", "another-session")
    assert env.post("a made up request").status_code == 200
    assert ids(env.settings.sala_state_dir) == {}


@pytest.mark.parametrize("exc", BROKEN)
def test_a_send_still_answers_and_queues_when_the_ledger_fails_to_open_the_row(chat_env, monkeypatch, exc):
    stub = breaking(monkeypatch, "open_web", exc)
    r = chat_env.post("a made up request")
    assert stub.calls == 1
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    [m] = chat_env.msgs()
    assert m["text"] == "a made up request" and r.json()["message"]["id"] == m["id"]
    assert ids(chat_env.settings.sala_state_dir) == {}


# ---------- the rendered report ----------

@pytest.fixture
def chat_on(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return served


def asked(root, text="a made up request") -> int:
    """One request of the person's in the record, five minutes old, with its row open and a reply to the person after it. Returns the reply's time."""
    t = now_ms()
    RC.append(root, [RC.event("prompt", "p:q1", t - 9 * MIN, text), RC.event("delivery", "d:r1", t - 5 * MIN, "a made up reply", to="human", addresses=[])], TZ.zone())
    LG.open_from_record(root, [RC.event("prompt", "p:q1", t - 9 * MIN, text)], NAME, TZ.zone(), t)
    return t - 5 * MIN


def report(*uuids):
    return {"items": [{"id": u, "kind": "assistant", "text": "a made up reply"} for u in uuids]}


def test_a_reply_drawn_closes_the_row_it_answers_and_is_recorded(chat_on):
    root = chat_on["settings"].sala_state_dir
    asked(root)
    assert ids(root) == {"p:q1": ("open", "")}
    code, doc = call(chat_on["url"] + "/api/chat/rendered", report("r1"))
    assert code == 200 and doc == {"ok": True, "written": 1}
    assert ids(root) == {"p:q1": ("closed", "rendered")}


def test_a_drawn_line_that_is_not_a_reply_closes_nothing(chat_on):
    root = chat_on["settings"].sala_state_dir
    asked(root)
    code, doc = call(chat_on["url"] + "/api/chat/rendered", {"items": [{"id": "r1", "kind": "user", "text": "a made up line"}]})
    assert code == 200 and doc["ok"] is True
    assert ids(root) == {"p:q1": ("open", "")}


@pytest.mark.parametrize("exc", BROKEN)
def test_a_report_is_still_recorded_and_answered_when_the_ledger_fails_to_close(chat_on, monkeypatch, exc):
    root = chat_on["settings"].sala_state_dir
    asked(root)
    stub = breaking(monkeypatch, "on_rendered", exc)
    code, doc = call(chat_on["url"] + "/api/chat/rendered", report("r1", "r2"))
    assert stub.calls == 1
    assert code == 200 and doc == {"ok": True, "written": 2}
    assert {d["uuid"] for d in CR.drawn_lines([root / CR.LOG_NAME])} == {"r1", "r2"}
    assert ids(root) == {"p:q1": ("open", "")}


# ---------- the click ----------

def request_row(live):                                    # noqa: F811
    """The held-reply fixture's record, plus one request of the person's before its first reply with its row open."""
    t = now_ms()
    live["put"](two_rows_held(), drawn=["a3"])
    ev = RC.event("prompt", "p:q1", t - 20 * MIN, "a made up request")
    RC.append(live["state"], [ev], TZ.zone())
    LG.open_from_record(live["state"], [ev], NAME, TZ.zone(), t)
    assert ids(live["state"]) == {"p:q1": ("open", "")}


def test_a_click_on_the_head_reply_closes_the_row_that_reply_answered(live):                # noqa: F811
    request_row(live)
    code, doc = open_(live)
    assert code == 200 and doc["again"] is False
    assert ids(live["state"]) == {"p:q1": ("closed", "click")}


@pytest.mark.parametrize("exc", BROKEN)
def test_a_click_still_opens_the_reply_when_the_ledger_fails_to_close(live, monkeypatch, exc):       # noqa: F811
    request_row(live)
    stub = breaking(monkeypatch, "close_for_delivery", exc)
    code, doc = open_(live)
    assert stub.calls == 1
    assert code == 200 and doc["again"] is False and doc["opened"] == "rA2" and set(doc["message"]) == {"state", "id"}
    [m] = outbox(live)
    assert m["cid"] == "open-rA2" and m["id"] == doc["message"]["id"]
    assert CS.uuids(live["state"]) == frozenset({"rA2"})
    assert ids(live["state"]) == {"p:q1": ("open", "")}


@pytest.mark.parametrize("exc", BROKEN)
def test_a_second_click_is_still_200_again_when_the_ledger_fails_to_close(live, monkeypatch, exc):       # noqa: F811
    request_row(live)
    assert open_(live)[0] == 200
    stub = breaking(monkeypatch, "close_for_delivery", exc)
    code, doc = open_(live)
    assert stub.calls == 1
    assert code == 200 and doc["again"] is True and len(outbox(live)) == 1


# ---------- the page ----------

def page(tmp_path, requests):
    return CP.assemble(name="chat-test-ada", display="Ada", owner="Rowan", sess=None, projects_dir=tmp_path, zone=TZ.zone(), now_ms=1_800_000_000_000,
                       board_doc={"sessions": {}}, cache={}, rendered_dir=tmp_path / "state", requests=requests)


def test_the_page_hands_its_lines_and_the_board_items_to_the_ledger(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(LG, "sync_items", lambda *a, **kw: seen.append(a) or 0)
    page(tmp_path, [])
    assert len(seen) == 1 and seen[0][0] == tmp_path / "state" and seen[0][3] == []
    page(tmp_path, None)                                  # no board read: the ledger is not asked
    assert len(seen) == 1


@pytest.mark.parametrize("exc", BROKEN)
def test_the_page_is_the_same_document_when_the_ledger_fails_to_sync(tmp_path, monkeypatch, exc):
    want = page(tmp_path, [])
    stub = breaking(monkeypatch, "sync_items", exc)
    assert page(tmp_path, []) == want
    assert stub.calls == 1


# ---------- the chat store (chatstore.py): the web send writes the owner's line, whichever session it is sent to ----------

def test_a_web_send_is_a_line_of_the_sessions_store_chat_session_or_not(env, monkeypatch):      # noqa: F811
    from sala_web import chatstore as CST
    monkeypatch.setenv("SALA_CHAT_SESSION", "another-session")
    assert env.post("a made up request").status_code == 200
    [r] = CST.read(env.settings.sala_state_dir, SEND_NAME)
    assert (r["from"], r["to"], r["src"], r["body"], r["id"]) == ("user", SEND_NAME, "web", "a made up request", f"r:{SEND_NAME}:1")


def test_a_web_send_with_an_upload_keeps_its_path_so_the_terminals_copy_claims_it(env, monkeypatch):      # noqa: F811
    from sala_web import chatstore as CST
    up = env.client.post("/api/upload", content=b"\x89PNG fake", headers={"Content-Type": "image/png"}).json()["name"]
    assert env.post("what is this", uploads=[up]).status_code == 200
    root = env.settings.sala_state_dir
    [r] = CST.read(root, SEND_NAME)
    path = str(env.settings.uploads_dir / up)
    assert r["uploads"] == [{"path": path, "image": True}]
    CST.write_input(root, SEND_NAME, path + " what is this", "hook-prompt")
    assert [d["kind"] for d in CST._raw(root, SEND_NAME)] == ["text", "claim"]
    CST.write_input(root, SEND_NAME, "is this? what is this", "hook-prompt")
    assert [d["kind"] for d in CST._raw(root, SEND_NAME)] == ["text", "claim", "text"]


def test_a_store_that_cannot_be_written_leaves_the_send_as_it_was(env, monkeypatch):      # noqa: F811
    env.settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
    (env.settings.sala_state_dir / "chat-record").write_text("a file where the folder goes")
    r = env.post("a made up request")
    assert r.status_code == 200 and r.json()["ok"] is True and len(env.msgs()) == 1


def hook_runs_while_typing(env, monkeypatch):      # noqa: F811
    """The session's UserPromptSubmit hook fires as the text is typed into the pane, before the web send has answered."""
    from sala_web import chatstore as CST
    from sala_web import tmuxio as T
    typed = T.paste

    async def paste(s, pane_id, text):
        CST.write_input(env.settings.sala_state_dir, SEND_NAME, text, "hook-prompt")
        return await typed(s, pane_id, text)
    monkeypatch.setattr(T, "paste", paste)


def test_the_hook_that_fires_while_the_message_is_typed_in_finds_the_web_line_and_claims_it(env, monkeypatch):      # noqa: F811
    from sala_web import chatstore as CST
    hook_runs_while_typing(env, monkeypatch)
    assert env.post("a made up request").status_code == 200
    root = env.settings.sala_state_dir
    assert [(r["src"], r["body"]) for r in CST.read(root, SEND_NAME)] == [("web", "a made up request")]
    assert [d["kind"] for d in CST._raw(root, SEND_NAME)] == ["text", "claim"]


def test_a_send_that_enqueue_refuses_leaves_no_visible_line_in_the_store(env, monkeypatch):      # noqa: F811
    from sala_web import chatstore as CST
    from sala_web import tmuxio as T

    def refuse(*a, **kw):
        raise T.TmuxError("no pane")
    monkeypatch.setattr(env.app.state.outbox, "add", refuse)
    assert env.post("a made up request").status_code == 502
    assert [x["status"] for x in CST.lines(env.settings.sala_state_dir, SEND_NAME) if x["from"] == "user"] in ([], ["refused"])


def test_a_retried_send_with_one_cid_is_one_line_and_one_claim(env, monkeypatch):      # noqa: F811
    from sala_web import chatstore as CST
    hook_runs_while_typing(env, monkeypatch)
    env.post("a made up request", cid="c-1")
    env.post("a made up request", cid="c-1")
    root = env.settings.sala_state_dir
    assert [(r["src"], r["body"]) for r in CST.read(root, SEND_NAME)] == [("web", "a made up request")]
    assert [d["kind"] for d in CST._raw(root, SEND_NAME)].count("text") == 1
