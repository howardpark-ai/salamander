"""A live session whose registry row names a project and a role is grouped there even when stackshot's roles map misses it
(its project page became a redirect, so the page's agents map no longer lists it, and a redirect is no `type: project` page).

What a wrong answer costs: a running session with a registered project shows under Unregistered, away from its project's
other sessions and out of the project's front-first order."""

from __future__ import annotations

from sala_web import sessions as S


def sess(name):
    return S.Session(pid=1, session_id="sid-" + name, name=name, cwd="/tmp", status="idle", tmux="", lane="subscription-1")


def row(name, **kw):
    return {"id": "id-" + name, "name": name, "state": "live", "transcripts": [{"id": "sid-" + name}], **kw}


def grouped(rows, names, roles=None, types=None):
    live = [sess(n) for n in names]
    S.attach_agent_ids(live, rows, lambda s, row: False)
    out = S.group_sessions(live, roles or {}, None, types)
    return {s["name"]: (g["key"], s) for sc in out for g in sc["groups"] for s in g["sessions"]}, out


def test_a_session_the_roles_map_misses_groups_under_its_row_project_with_its_row_role():
    rows = [row("proj-back", project="projects/example", role="back"), row("proj-front", project="projects/example", role="front")]
    by, out = grouped(rows, ["proj-back", "proj-front"])
    assert by["proj-back"][0] == by["proj-front"][0] == "projects/example"
    assert (by["proj-front"][1]["role"], by["proj-back"][1]["role"]) == ("front", "back")
    group = next(g for sc in out for g in sc["groups"] if g["key"] == "projects/example")
    assert [s["name"] for s in group["sessions"]] == ["proj-front", "proj-back"]


def test_a_redirect_project_page_still_groups_its_row_named_sessions():
    rows = [row("proj-front", project="projects/example", role="front")]
    types = {"projects/example": "redirect"}
    by, _ = grouped(rows, ["proj-front"], types=types)
    assert by["proj-front"][0] == "projects/example"
    # a redirect sub-page goes to its nearest project parent
    rows = [row("proj-front", project="projects/example/old", role="front")]
    by, _ = grouped(rows, ["proj-front"], types={"projects/example": "project", "projects/example/old": "redirect"})
    assert by["proj-front"][0] == "projects/example"


def test_the_roles_map_project_wins_when_it_differs_from_the_row():
    rows = [row("proj-front", project="projects/example", role="back")]
    roles = {"proj-front": {"role": "front", "project": "projects/other"}}
    by, _ = grouped(rows, ["proj-front"], roles, types={"projects/other": "project", "projects/example": "project"})
    assert by["proj-front"][0] == "projects/other" and by["proj-front"][1]["role"] == "front"


def test_a_session_with_no_row_and_no_roles_entry_stays_unregistered():
    by, _ = grouped([], ["proj-front"], types={"projects/example": "redirect"})
    assert by["proj-front"][0] == S.UNREGISTERED
    by, _ = grouped([row("proj-front", role="front")], ["proj-front"])   # a row with no project names none
    assert by["proj-front"][0] == S.UNREGISTERED


def test_a_no_role_row_still_has_no_role_and_a_row_with_neither_mark_nor_role_stays_out():
    by, _ = grouped([row("proj-pink", project="projects/example", no_role="1")], ["proj-pink"], types={"projects/example": "redirect"})
    assert by["proj-pink"][0] == "projects/example" and by["proj-pink"][1]["role"] is None
    by, _ = grouped([row("proj-pink", project="projects/example")], ["proj-pink"])
    assert by["proj-pink"][0] == S.UNREGISTERED


def test_a_project_the_record_does_not_list_is_taken_from_the_roles_map_not_from_an_old_row():
    # the roles map names a project the record does not list (the record is one board's; the roles carry every board's), and
    # the row still names the key the project had when the session started: taking the row draws a second group that
    # reads like the listed project of the same name
    rows = [row("plan-back", project="projects/plan", role="back"), row("plan-front", project="work/plan", role="front")]
    roles = {"plan-back": {"role": "back", "project": "projects/example/plan"}, "plan-front": {"role": "front", "project": "work/plan"}}
    by, out = grouped(rows, ["plan-back", "plan-front"], roles, types={"work/plan": "project"})
    assert (by["plan-front"][0], by["plan-back"][0]) == ("work/plan", "projects/example/plan")
    titles = [g["title"] for sc in out for g in sc["groups"]]
    assert len(titles) == len(set(titles)), titles


def test_a_page_the_record_knows_is_no_project_still_leaves_the_row_to_name_the_group():
    rows = [row("proj-back", project="projects/example", role="back")]
    roles = {"proj-back": {"role": "back", "project": "projects/notes"}}
    by, _ = grouped(rows, ["proj-back"], roles, types={"projects/notes": "note"})
    assert by["proj-back"][0] == "projects/example"
