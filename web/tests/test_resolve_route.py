"""GET /api/resolve/<ref>: which session an id, an id prefix, a name or an old name (an alias) stands for (sessionref.py, routes_reads.py).

Held here:
  - the kinds are tried in order, the first that matches anything decides: the exact id, a unique id prefix of 8 or more hex characters, a name, an alias;
  - a session that was renamed answers to its old name, with its current name in the answer;
  - several rows for one value: the live one wins, else the one retired last;
  - a retired row answers `state: retired`, its date and the front session of its project (`lead`, from the project record), null when the record is missing
    or the project has no front session;
  - a value that names nothing answers `{"found": false}` with status 200;
  - the answer holds the listed fields and nothing of the row besides (no transcripts, cwd, lane or path).

Runs the real app on a temp state folder (the `served` fixture). Every name, path and id is invented; ids are made at run time.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import pytest

FIELDS = {"found", "state", "name", "agentId", "project", "role", "retired_at", "lead"}
SECRET = "/srv/u/demo-a/private"


def row(name: str, state: str = "live", aliases: list[str] | None = None, project: str | None = "projects/demo-a", role: str | None = "front",
        retired_at: str | None = None, created: str = "2026-01-01T00:00:00Z") -> dict:
    rid = str(uuid.uuid4())
    return {"id": rid, "name": name, "aliases": aliases or [], "project": project, "role": role, "state": state, "created": created,
            "retired_at": retired_at, "lane": "subscription-9", "model": "demo-model", "cwd": SECRET,
            "transcripts": [{"id": str(uuid.uuid4()), "machine": "demo-box", "at": created, "why": SECRET}]}


@pytest.fixture
def reg(served, monkeypatch, tmp_path):
    """put(*rows) writes the registry; record(doc) writes the project record; get(ref) -> (status, parsed body, raw text)."""
    monkeypatch.delenv("SALA_PROJECT_RECORD", raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-sala-config"))
    st: Path = served["settings"].sala_state_dir
    st.mkdir(parents=True, exist_ok=True)
    rec: Path = served["settings"].stackshot_state / "projects.json"

    def put(*rows: dict) -> None:
        (st / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {r["id"]: r for r in rows}}))

    def record(doc: dict) -> None:
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(json.dumps(doc))

    def get(ref: str):
        with urllib.request.urlopen(served["url"] + "/api/resolve/" + urllib.parse.quote(ref, safe=""), timeout=10) as r:
            text = r.read().decode()
            return r.status, json.loads(text), text

    return type("Reg", (), {"put": staticmethod(put), "record": staticmethod(record), "get": staticmethod(get)})


def test_an_exact_id_names_its_session(reg):
    a, b = row("demo-a-main"), row("demo-b-main")
    reg.put(a, b)
    status, d, _ = reg.get(a["id"])
    assert status == 200 and d["found"] is True and d["state"] == "live" and d["name"] == "demo-a-main" and d["agentId"] == a["id"]
    assert d["project"] == "projects/demo-a" and d["role"] == "front" and d["retired_at"] is None


def test_a_unique_id_prefix_of_eight_or_more_names_its_session(reg):
    a, b = row("demo-a-main"), row("demo-b-main")
    reg.put(a, b)
    for n in (8, 13, 36):
        assert reg.get(a["id"][:n])[1]["agentId"] == a["id"], n
    assert reg.get(a["id"][:7])[1] == {"found": False}   # under 8 characters is no prefix


def test_a_prefix_two_sessions_share_names_neither(reg):
    a, b = row("demo-a-main"), row("demo-b-main")
    b["id"] = a["id"][:12] + str(uuid.uuid4())[12:]
    reg.put(a, b)
    assert reg.get(a["id"][:10])[1] == {"found": False}
    assert reg.get(a["id"])[1]["agentId"] == a["id"]


def test_a_name_names_its_session(reg):
    a = row("demo-a-main")
    reg.put(a, row("demo-b-main"))
    d = reg.get("demo-a-main")[1]
    assert d["found"] is True and d["agentId"] == a["id"] and d["name"] == "demo-a-main"


def test_an_old_name_names_the_one_under_its_current_name(reg):
    a = row("demo-a-new", aliases=["demo-a-old", "demo-a-older"])
    reg.put(a, row("demo-b-main"))
    for old in ("demo-a-old", "demo-a-older"):
        d = reg.get(old)[1]
        assert d["found"] is True and d["state"] == "live" and d["name"] == "demo-a-new" and d["agentId"] == a["id"], old


def test_a_name_beats_an_alias_of_another_session(reg):
    a, b = row("demo-a-main", aliases=["demo-shared"]), row("demo-shared")
    reg.put(a, b)
    assert reg.get("demo-shared")[1]["agentId"] == b["id"]


def test_the_live_row_wins_over_a_retired_one_with_the_same_name(reg):
    gone = row("demo-a-main", state="retired", retired_at="2026-03-01T00:00:00Z")
    live = row("demo-a-main", created="2026-04-01T00:00:00Z")
    reg.put(gone, live)
    d = reg.get("demo-a-main")[1]
    assert d["state"] == "live" and d["agentId"] == live["id"]
    assert reg.get(gone["id"])[1]["state"] == "retired"      # asked by its own id, the retired one answers


def test_a_live_row_wins_when_a_retired_one_holds_the_value_as_an_alias(reg):
    gone = row("demo-a-main", state="retired", aliases=["demo-x"], retired_at="2026-03-01T00:00:00Z")
    live = row("demo-b-main", aliases=["demo-x"])
    reg.put(gone, live)
    assert reg.get("demo-x")[1]["agentId"] == live["id"]


def test_of_several_retired_rows_the_latest_retired_wins(reg):
    old = row("demo-a-main", state="retired", retired_at="2026-02-01T00:00:00Z")
    late = row("demo-a-main", state="retired", retired_at="2026-05-01T00:00:00Z")
    mid = row("demo-a-main", state="retired", retired_at="2026-03-01T00:00:00Z")
    reg.put(old, late, mid)
    d = reg.get("demo-a-main")[1]
    assert d["agentId"] == late["id"] and d["retired_at"] == "2026-05-01T00:00:00Z"


def test_a_retired_one_answers_with_its_date_and_its_project_s_front_session(reg):
    gone = row("demo-a-builder", state="retired", role="back", retired_at="2026-03-01T10:20:30Z")
    reg.put(gone)
    reg.record({"schema": 1, "projects": {
        "demo-proj-1": {"id": "demo-proj-1", "key": "projects/demo-b", "agents": {"demo-b-main": {"front": True}}},
        "demo-proj-2": {"id": "demo-proj-2", "key": "projects/demo-a", "agents": {
            "demo-a-builder": {"front": False, "role": "builder"}, "demo-a-main": {"front": True, "role": "main"}}}}})
    status, d, _ = reg.get(gone["id"])
    assert status == 200
    assert d == {"found": True, "state": "retired", "name": "demo-a-builder", "agentId": gone["id"], "project": "projects/demo-a", "role": "back",
                 "retired_at": "2026-03-01T10:20:30Z", "lead": "demo-a-main"}


def test_a_project_with_no_front_one_has_no_lead(reg):
    gone = row("demo-a-builder", state="retired", retired_at="2026-03-01T10:20:30Z")
    reg.put(gone)
    reg.record({"schema": 1, "projects": {"demo-proj-2": {"id": "demo-proj-2", "key": "projects/demo-a", "agents": {"demo-a-builder": {"front": False}}}}})
    assert reg.get("demo-a-builder")[1]["lead"] is None


def test_a_missing_project_record_leaves_the_lead_null(reg):
    gone = row("demo-a-builder", state="retired", retired_at="2026-03-01T10:20:30Z")
    reg.put(gone)
    status, d, _ = reg.get("demo-a-builder")
    assert status == 200 and d["found"] is True and d["lead"] is None


def test_an_unreadable_project_record_leaves_the_lead_null(reg, served):
    reg.put(row("demo-a-builder", state="retired", retired_at="2026-03-01T10:20:30Z"))
    rec = served["settings"].stackshot_state / "projects.json"
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text("{not json")
    assert reg.get("demo-a-builder")[1]["lead"] is None


@pytest.mark.parametrize("ref", ["demo-nobody", "deadbeef", "a/b/c", "%zz", "x" * 300])
def test_a_value_that_names_nothing_answers_found_false_with_200(reg, ref):
    reg.put(row("demo-a-main"))
    status, d, _ = reg.get(ref)
    assert status == 200 and d == {"found": False}


def test_no_registry_answers_found_false_with_200(reg):
    status, d, _ = reg.get("demo-a-main")
    assert status == 200 and d == {"found": False}


def test_the_answer_holds_the_listed_fields_and_nothing_of_the_row_besides(reg):
    live, gone = row("demo-a-main"), row("demo-a-old", state="retired", retired_at="2026-03-01T10:20:30Z")
    reg.put(live, gone)
    for ref in (live["id"], gone["id"]):
        _, d, text = reg.get(ref)
        assert set(d) == FIELDS, d
        for secret in (SECRET, "subscription-9", "demo-model", "demo-box", live["transcripts"][0]["id"], gone["transcripts"][0]["id"]):
            assert secret not in text


@pytest.mark.parametrize("on_project", [True, False])
def test_the_boards_own_agent_names_the_boards_front_listed_on_a_project_or_on_none(reg, served, on_project):
    gone = {"state": "retired", "role": "back", "project": "infra/acme", "retired_at": "2026-03-01T10:20:30Z"}
    back = row("acme-desk", aliases=["acme-cos-back"], **gone)
    other, earlier = row("demo-a-builder", **gone), row("acme-cos-back", **gone)
    reg.put(back, other, earlier)
    on = {"acme-cos": {"front": True}, "acme-cos-back": {"front": False}} if on_project else {}
    reg.record({"schema": 1, "projects": {"p1": {"id": "p1", "key": "infra/acme", "agents": on}}})
    entry = {"project": "infra/acme"} if on_project else {"project": "", "board_agent": True}
    # the map has the name the back agent had
    roles = {"acme-cos": {"role": "front", **entry}, "acme-cos-back": {"role": "back", "id": back["id"], **entry}}
    served["settings"].roles_cmd = ["echo", json.dumps({"sessions": roles})]
    assert reg.get(back["id"])[1]["lead"] == "acme-cos"
    # no one else gets the board's front, not even another session that had the back agent's name
    for r in (other, earlier):
        assert reg.get(r["id"])[1]["lead"] == ("acme-cos" if on_project else None)


def test_a_renamed_front_is_the_lead_by_its_name_now_while_the_roles_map_has_the_old_one(reg, served):
    front, back = row("acme-cos", project=None), row("acme-cos-back", role="back", project=None)
    entry = {"project": "", "board_agent": True}
    roles = {"acme-cos": {"role": "front", "id": front["id"], **entry},
             "acme-cos-back": {"role": "back", "id": back["id"], **entry}}
    served["settings"].roles_cmd = ["echo", json.dumps({"sessions": roles})]
    reg.put(front, back)
    assert reg.get("acme-cos-back")[1]["lead"] == "acme-cos"
    # both are renamed and another session takes the front's old name; the map is as it was
    reg.put({**front, "name": "acme-desk", "aliases": ["acme-cos"]},
            {**back, "name": "acme-bench", "aliases": ["acme-cos-back"]},
            row("acme-cos", role="back", project=None))
    for ref in (front["id"], back["id"], "acme-bench", "acme-desk"):
        assert reg.get(ref)[1]["lead"] == "acme-desk"
    assert reg.get("acme-cos")[1]["lead"] is None
