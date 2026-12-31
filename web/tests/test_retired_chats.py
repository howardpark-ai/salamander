"""A retired session's conversations, read-only: the archive of copied chats (retired.py), GET
/api/retired/<ref>/transcript and the same asked of a VM (peers.py). The page: test_retired_chats_ui.py. All values
are invented."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from conftest import transcript_line
from sala_web import peer_guard as PG
from sala_web import retired as RT
from sala_web import transcript as TR
from test_peers import (  # noqa: F401  (fixtures)
    ADDRESS,
    CWD,
    OTHER,
    PEER_KEY,
    Fake,
    certificate,
    clean,
    fake,
    here,
    make_app,
    peers_file,
    rows_doc,
    vm,
)
from test_signin_gate import HEADER

GONE = "99999999-2222-3333-4444-555555555555"  # the retired session's registry id
NEW = "bbbbbbbb-0000-4000-8000-000000000002"  # its conversations
OLD = "cccccccc-0000-4000-8000-000000000003"
LIVE = "11111111-2222-3333-4444-555555555555"  # make_app's live session "ada"


def row(**over) -> dict:
    return {
        "id": GONE,
        "name": "gone",
        "aliases": ["gone-before"],
        "project": "projects/demo",
        "retired_at": "2026-03-01T12:00:00Z",
        "transcripts": [{"id": OLD, "at": "2026-01-01T00:00:00Z"}, {"id": NEW, "at": "2026-02-01T00:00:00Z"}],
        **over,
    }


def registry(top: Path, *rows: dict) -> None:
    (top / "sala").mkdir(parents=True, exist_ok=True)
    (top / "sala" / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {r["id"]: r for r in rows}}))


def index(top: Path, *rows: dict) -> Path:
    folder = top / "sala" / RT.FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.json").write_text(json.dumps(list(rows)))
    return folder


def talk(folder: Path, cid: str, *texts: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{cid}.jsonl"
    f.write_text(
        "".join(
            transcript_line("user" if i % 2 == 0 else "assistant", [{"type": "text", "text": t}], f"m-{i}")
            for i, t in enumerate(texts)
        )
    )
    return f


def projects(top: Path) -> Path:
    return top / "claude" / "projects" / TR.project_slug(CWD)


@pytest.fixture
def local(tmp_path):
    top = tmp_path / "one"
    app = make_app(top, [(LIVE, "a live session's words")])
    app.state.shutting_down.set()
    with TestClient(app, base_url="https://testserver") as client:
        yield top, client


def read(client, ref: str, query: str = "", **kw):
    return client.get(f"/api/retired/{ref}/transcript{query}", **kw)


def words(got) -> list[str]:
    return [b["text"] for m in got.json()["messages"] for b in m["blocks"]]


@pytest.mark.parametrize("ref", [GONE, GONE[:8], "gone", "gone-before"])
def test_an_archived_conversation_is_read(local, ref):
    top, c = local
    talk(index(top, row()), NEW, "archived words")
    got = read(c, ref)
    assert (got.status_code, words(got), got.json()["chats"]) == (200, ["archived words"], 1)
    assert got.json()["session"]["agentId"] == GONE


def test_the_projects_folder_serves_a_row_of_the_registry_and_the_archive_comes_first(local):
    top, c = local
    registry(top, row(state="retired", cwd=CWD))
    talk(projects(top), NEW, "from the projects folder")
    assert words(read(c, "gone")) == ["from the projects folder"]
    talk(top / "sala" / RT.FOLDER, NEW, "the archived copy")
    assert words(read(c, "gone")) == ["the archived copy"]


def test_several_conversations_newest_first_with_paging(local):
    top, c = local
    folder = index(top, row())
    talk(folder, NEW, "one", "two", "three")
    talk(folder, OLD, "earlier words")
    first = read(c, "gone", "?n=2").json()
    assert (first["chats"], first["conv"], first["session"]["sessionId"]) == (2, 0, NEW)
    assert words(read(c, "gone", "?n=2")) == ["two", "three"] and not first["start"]
    older = read(c, "gone", f"?n=2&before={first['before']}")
    assert words(older) == ["one"] and older.json()["start"]
    assert words(read(c, "gone", "?conv=1")) == ["earlier words"]
    assert read(c, "gone", "?conv=2").status_code == 404
    assert read(c, "gone", "?conv=x").status_code == 400
    assert read(c, "gone", "?before=1").status_code == 400


def test_a_row_with_no_file_says_so(local):
    top, c = local
    index(top, row())
    got = read(c, "gone").json()
    assert (got["messages"], got["path"], got["chats"]) == ([], None, 0)


def test_a_live_row_wins_and_a_live_or_unknown_ref_is_not_served(local):
    top, c = local
    registry(top, {"id": LIVE, "name": "ada", "state": "live", "transcripts": [{"id": NEW}]})
    folder = index(top, row(name="ada", aliases=[]))
    talk(folder, NEW, "the live one's own conversation")
    talk(folder, OLD, "a retired namesake's words")
    for ref in ("ada", LIVE, "nobody"):
        assert read(c, ref).status_code == 404, ref
    got = read(c, GONE)  # by its id the retired namesake is still read, without the conversation a live row holds
    assert (got.json()["chats"], words(got)) == (1, ["a retired namesake's words"])


def test_a_sleeping_session_is_not_served(local):
    top, c = local
    index(top, row())
    talk(top / "sala" / RT.FOLDER, NEW, "archived words")
    settings = c.app.state.settings
    settings.sleep_dir.mkdir(parents=True)
    (settings.sleep_dir / NEW).write_text("2026-01-01T00:00:00Z gone\n")
    settings.pane_map.write_text(f"x\t{NEW}\tgone\t{CWD}\n")
    talk(projects(top), NEW, "asleep")
    assert read(c, "gone").status_code == 404


@pytest.mark.parametrize("index_text", ["", "{", '{"id": 1}', '[1, "x", {}, {"id": 5}]', "[" * 100_000])
def test_a_malformed_index_means_no_archived_rows(local, index_text):
    top, c = local
    registry(top, row(id=OLD, name="kept", state="retired", transcripts=[]))
    index(top).joinpath("index.json").write_text(index_text)
    assert read(c, "gone").status_code == 404
    assert read(c, "kept").status_code == 200
    assert c.get("/api/resolve/kept").json()["state"] == "retired"


def test_odd_fields_in_a_row_are_dropped_and_no_error(local):
    top, c = local
    index(
        top, row(aliases=7, retired_at=9, transcripts={"id": NEW}), row(id="x", name=["n"], transcripts=[1, {"id": 2}])
    )
    assert read(c, "gone").json()["chats"] == 0


def test_an_id_that_is_a_path_and_a_link_out_of_the_folder_are_refused(local, tmp_path):
    top, c = local
    folder = index(top, row(transcripts=[{"id": "../secret"}, {"id": NEW}]))
    talk(top / "sala", "secret", "outside")
    (folder / "secret.jsonl").write_text("x")
    out = talk(tmp_path / "elsewhere", "out", "outside words")
    (folder / f"{NEW}.jsonl").symlink_to(out)
    assert read(c, "gone").json()["chats"] == 0
    projects(top).joinpath(f"{OLD}.jsonl").symlink_to(out)
    index(top, row())
    assert read(c, "gone").json()["chats"] == 0
    assert RT.conversation_file(top / "sala", top / "claude" / "projects", CWD, "../secret") is None


def test_a_picture_of_an_archived_conversation_is_found(local):
    import base64

    top, c = local
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 16).decode()
    folder = index(top, row())
    (folder / f"{NEW}.jsonl").write_text(
        transcript_line(
            "user",
            [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": png}}],
            "eeeeeeee-1",
        )
    )
    url = read(c, "gone").json()["messages"][0]["blocks"][0]["url"]
    assert c.get("/" + url).status_code == 200


def test_resolve_and_the_old_address_know_an_archived_row(local):
    top, c = local
    index(top, row())
    got = c.get("/api/resolve/gone-before").json()
    assert (got["found"], got["state"], got["name"], got["agentId"], got["retired_at"]) == (
        True,
        "retired",
        "gone",
        GONE,
        "2026-03-01T12:00:00Z",
    )
    moved = c.get("/s/gone", follow_redirects=False)  # Advanced off: a name leads to the id
    assert moved.status_code in (302, 307) and moved.headers["location"].endswith(GONE)


# ── who may read ────────────────────────────────────────────────────────────────────────────────────────────
def test_it_refuses_whoever_the_sleeper_route_refuses(tmp_path, here):
    index(tmp_path / "here", row())
    for headers in ({HEADER: OTHER}, {HEADER: ""}):
        sleeper = here.get("/api/sleeping/gone/transcript", headers=headers).status_code
        assert sleeper in (401, 403)
        assert read(here, "gone", headers=headers).status_code == sleeper
    assert read(here, "gone", headers={HEADER: ADDRESS}).status_code == 200


def peer_client(tmp_path, monkeypatch, env: str) -> TestClient:
    (tmp_path / "key").write_text(PEER_KEY + "\n")
    monkeypatch.setenv(env, str(tmp_path / "key"))
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    top = tmp_path / "asked"
    talk(index(top, row()), NEW, "archived words")
    app = make_app(top, [])
    app.state.shutting_down.set()
    return TestClient(app, base_url="https://testserver")


def test_the_read_only_peer_key_does_not_reach_a_retired_chat(tmp_path, monkeypatch):
    c = peer_client(tmp_path, monkeypatch, "SALA_PEER_READ_KEY_FILE")
    key = {"X-Sala-Peer-Key": PEER_KEY}
    assert c.get("/api/sessions", headers=key).status_code == 200  # the key itself is taken
    assert (
        read(c, "gone", headers=key).status_code == 403
        and read(c, "gone", "?n=5&conv=0", headers=key).status_code == 403
    )
    assert c.get("/api/peers/retired/gone/transcript", headers=key).status_code == 403


def test_the_peer_key_keeps_the_sleeper_route_s_checks(tmp_path, monkeypatch):
    c = peer_client(tmp_path, monkeypatch, "SALA_PEER_KEY_FILE")
    key = {"X-Sala-Peer-Key": PEER_KEY}
    assert read(c, "gone", headers=key).status_code == 200
    assert c.get("/api/peers/retired/gone/transcript", headers=key).status_code == 403
    monkeypatch.setenv("SALA_PEER_CHAT", "on")  # then a chat is the owner's alone, from this machine
    assert read(c, "gone", headers=key).status_code == 403
    assert ("GET", "/api/retired/{ref}/transcript") in PG.CHAT


# ── the VMs ─────────────────────────────────────────────────────────────────────────────────────────────────
def ask_vms(client, ref: str, query: str = "", **kw):
    return client.get(f"/api/peers/retired/{ref}/transcript{query}", **kw)


@pytest.mark.parametrize("chat_host", [False, True])
def test_a_vm_s_retired_chat_is_read(tmp_path, monkeypatch, certificate, vm, here, chat_host):
    talk(index(tmp_path / "vm", row()), NEW, "one", "two")
    if chat_host:
        monkeypatch.setenv("SALA_PEER_CHAT", "on")
        monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    peers_file(tmp_path, monkeypatch, vm, certificate[0])
    got = ask_vms(here, "gone").json()
    assert (got["found"], got["unreached"], got["machine"], got["name"], got["chats"]) == (True, [], "vm-a", "gone", 1)
    assert [m["blocks"][0]["text"] for m in got["messages"]] == ["one", "two"]
    assert ask_vms(here, "gone", "?machine=vm-a&conv=0").json()["found"]
    assert ask_vms(here, "gone", "?before=x").status_code == 400
    assert ask_vms(here, "gone", headers={HEADER: OTHER}).status_code == 403


def test_no_chat_on_a_vm_is_not_a_silent_vm(tmp_path, monkeypatch, certificate, vm, here):
    peers_file(tmp_path, monkeypatch, vm, certificate[0])
    assert ask_vms(here, "nobody").json() == {"found": False, "unreached": [], "unsupported": []}
    peers_file(tmp_path, monkeypatch, "https://127.0.0.1:1", certificate[0])
    assert ask_vms(here, "nobody").json() == {"found": False, "unreached": ["vm-a"], "unsupported": []}


@pytest.mark.parametrize(
    "status,unreached,unsupported", [(401, ["vm-a"], []), (403, [], ["vm-a"]), (500, ["vm-a"], [])]
)
def test_a_refusal_is_not_offered_and_a_failure_is_not_reached(
    tmp_path, monkeypatch, certificate, fake, here, status, unreached, unsupported
):
    peers_file(tmp_path, monkeypatch, fake.url, certificate[0])  # 403 is what a version without the route answers
    fake.answers["/api/retired/gone/transcript"] = (status, {}, b"{}")
    assert ask_vms(here, "gone").json() == {"found": False, "unreached": unreached, "unsupported": unsupported}


def test_what_a_vm_says_is_checked(tmp_path, monkeypatch, certificate, fake, here):
    peers_file(tmp_path, monkeypatch, fake.url, certificate[0])
    fake.doc(
        "/api/retired/gone/transcript",
        {
            "session": {"name": "n" * 200, "retired_at": "<b>", "cwd": "/x"},
            "chats": 1,
            "extra": 1,
            "messages": [
                {"role": "user", "blocks": [{"kind": "image", "url": "http://x"}, {"kind": "text", "text": "t"}]}
            ],
        },
    )
    got = ask_vms(here, "gone").json()
    assert (len(got["name"]), got["retired_at"], "cwd" in got, "extra" in got) == (80, None, False, False)
    assert got["messages"] == [
        {"role": "user", "ts": "", "blocks": [{"kind": "text", "text": "t", "truncated": False}]}
    ]


def test_older_pages_of_a_vm_s_chat(tmp_path, monkeypatch, certificate, vm, here):
    talk(index(tmp_path / "vm", row()), NEW, *[f"line {i}" for i in range(250)])
    peers_file(tmp_path, monkeypatch, vm, certificate[0])
    first = ask_vms(here, "gone").json()
    assert (len(first["messages"]), first["start"]) == (200, False)
    older = ask_vms(here, "gone", f"?machine=vm-a&conv=0&before={first['before']}").json()
    assert ([m["blocks"][0]["text"] for m in older["messages"]], older["start"]) == (
        [f"line {i}" for i in range(50)],
        True,
    )


def test_a_silent_machine_goes_by_the_name_the_page_shows(tmp_path, monkeypatch, certificate, here):
    f = peers_file(tmp_path, monkeypatch, "https://127.0.0.1:1", certificate[0])
    doc = json.loads(f.read_text())
    doc["peers"][0]["label"] = "blue-box"
    f.write_text(json.dumps(doc))
    assert ask_vms(here, "nobody").json()["unreached"] == ["blue-box"]


def test_a_conversation_is_asked_for_by_its_id_here_and_on_a_vm(tmp_path, monkeypatch, certificate, vm, here):
    folder = index(tmp_path / "vm", row())
    talk(folder, NEW, "newest")
    talk(folder, OLD, "earlier")
    index(tmp_path / "here", row())
    talk(tmp_path / "here" / "sala" / RT.FOLDER, OLD, "earlier here")
    talk(tmp_path / "here" / "sala" / RT.FOLDER, NEW, "newest here")
    assert (words(read(here, "gone", f"?conv={OLD}")), read(here, "gone", f"?conv={OLD}").json()["conv"]) == (
        ["earlier here"],
        1,
    )
    assert read(here, "gone", f"?conv={LIVE}").status_code == 404
    peers_file(tmp_path, monkeypatch, vm, certificate[0])
    got = ask_vms(here, "gone", f"?conv={OLD}").json()
    assert (got["conv"], got["messages"][0]["blocks"][0]["text"]) == (1, "earlier")
    assert ask_vms(here, "gone", "?conv=../x").status_code == 400


def page_head(client) -> str:
    return client.get("/overview").text.split("<head", 1)[0]


def test_the_page_is_told_when_this_account_may_not_ask_the_other_machines(tmp_path, monkeypatch, certificate, here):
    monkeypatch.setenv("SALA_OWNER_EMAILS", f"{ADDRESS},{OTHER}")
    peers_file(tmp_path, monkeypatch, "https://127.0.0.1:1", certificate[0])
    assert 'data-peers="1"' in page_head(here) and "data-peers-denied" not in page_head(here)
    from sala_web import owner as OW

    monkeypatch.setattr(OW.Owner, "is_admin", lambda self, request: False)
    assert 'data-peers-denied="1"' in here.get("/overview").text and 'data-peers="1"' not in page_head(here)


# ── a conversation the page never shows ──────────────────────────────────────────────────────────────────────
@pytest.fixture
def left_out(monkeypatch):
    monkeypatch.setattr(TR, "HIDDEN", TR.HIDDEN | {hashlib.sha256(NEW.encode()).hexdigest()})


@pytest.mark.parametrize("cid", [NEW, NEW.upper()])
def test_a_hidden_conversation_is_in_no_list_and_opens_by_no_way(local, left_out, cid):
    import base64

    top, c = local
    folder = index(
        top, row(transcripts=[{"id": cid, "at": "2026-02-01T00:00:00Z"}, {"id": OLD, "at": "2026-01-01T00:00:00Z"}])
    )
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 16).decode()
    (folder / f"{cid}.jsonl").write_text(
        transcript_line(
            "user",
            [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": png}},
                {"type": "text", "text": "secretword"},
            ],
            "eeeeeeee-1",
        )
    )
    talk(folder, OLD, "the neighbour")
    got = read(c, "gone")
    assert (got.json()["chats"], words(got)) == (1, ["the neighbour"])
    assert read(c, "gone", f"?conv={cid}").status_code == 404
    assert (
        c.get(f"/api/image/{cid}/eeeeeeee-1/0/-1").status_code == 404
        and c.get(f"/api/file-image/{cid}/eeeeeeee-1/0/0").status_code == 404
    )
    assert RT.archived(top / "sala", cid) is None and [x for _r, x in RT.catalog(top / "sala")[0]] == [OLD]


def test_a_vm_that_still_sends_a_hidden_conversation_is_not_passed_on(
    tmp_path, monkeypatch, certificate, fake, here, left_out
):
    peers_file(tmp_path, monkeypatch, fake.url, certificate[0])
    fake.doc(
        "/api/retired/gone/transcript",
        {
            "session": {"sessionId": NEW},
            "chats": 1,
            "messages": [{"role": "user", "blocks": [{"kind": "text", "text": "secretword"}]}],
        },
    )
    got = ask_vms(here, "gone")
    assert got.json()["found"] is False and "secretword" not in got.text


# ── 3000 rows ────────────────────────────────────────────────────────────────────────────────────────────────
def test_an_open_among_3000_rows_looks_at_no_other_row_s_file(local, monkeypatch):
    top, c = local
    others = [
        row(
            id=f"d{i:07d}-0000-4000-8000-000000000000",
            name=f"other-{i}",
            aliases=[],
            transcripts=[{"id": f"e{i:07d}-0000-4000-8000-000000000000", "at": "2026-01-01T00:00:00Z"}],
        )
        for i in range(2999)
    ]
    folder = index(top, row(), *others)
    talk(folder, NEW, "found among many")
    looked = []
    real = RT.conversation_file
    monkeypatch.setattr(RT, "conversation_file", lambda s, p, cwd, cid: looked.append(cid) or real(s, p, cwd, cid))
    assert words(read(c, "gone")) == ["found among many"]
    assert sorted(looked) == sorted([NEW, OLD])
