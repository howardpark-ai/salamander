"""The pages of /agents and /jobs carry the code that draws their first rows, never the rows (first_rows.py): the code reads the same API as the app, so the
rows go to who the API answers. No browser; all names and addresses are invented (example.test)."""

from __future__ import annotations

import json

import pytest

from sala_web import first_rows
from sala_web.app import STATIC
from test_access import HEADER, OTHER, OWNER, configure, env  # noqa: F401  (env is a fixture)

PAGES = ["/agents", "/jobs"]
READS = ["/api/config", "/api/prefs", "/api/lane-names", "/api/overview?cached=1", "/api/jobs"]   # what first-rows.js draws from


def save_prefs(env, **prefs):
    state = env["app"].state.settings.state_dir
    state.mkdir(parents=True, exist_ok=True)
    (state / "prefs.json").write_text(json.dumps(prefs))


def get(env, path, who=OWNER, **headers):
    return env["client"].get(path, headers={**({HEADER: who} if who else {}), **headers})


@pytest.mark.parametrize("path", PAGES)
def test_the_owner_s_page_draws_rows_from_the_api_and_holds_none_and_anyone_else_gets_neither(env, path):
    configure(env)
    save_prefs(env, v3Advanced=True, laneOrder=["marker-lane"])
    view = "overview" if path == "/agents" else path[1:]   # the sessions table's rows keep the name "overview"
    page = get(env, path)
    assert page.status_code == 200 and f'data-first-rows="{view}"' in page.text
    for name in first_rows.SCRIPTS[view]:
        assert f'<script src="static/{name}?' not in page.text, "written in, so not asked for again"
    assert "marker-lane" in get(env, "/api/prefs").text and "marker-lane" not in page.text, "no data is written into the page"
    for who in (OTHER, None):
        for other in (path, *READS):
            r = get(env, other, who, **{"If-None-Match": page.headers["etag"]})
            assert (r.status_code, r.text) == (403, "owner only"), (who, other)


@pytest.mark.parametrize("path", PAGES)
def test_the_page_is_asked_for_again_and_answered_304_while_it_is_the_same(env, path):
    save_prefs(env, v3Advanced=True)
    page = env["client"].get(path)
    tag = page.headers["etag"]
    assert page.headers["cache-control"] == "no-cache" and tag.startswith('W/"')
    again = env["client"].get(path, headers={"If-None-Match": tag})
    assert (again.status_code, again.content, again.headers["etag"], again.headers["cache-control"]) == (304, b"", tag, "no-cache")
    assert env["client"].get(path, headers={"If-None-Match": 'W/"of-before"'}).status_code == 200


@pytest.mark.parametrize("path, advanced", [("/", True), ("/usage", True), ("/jobs/some-job", True), ("/overview", False)])
def test_a_page_with_no_list_of_rows_is_as_before(env, path, advanced):
    save_prefs(env, v3Advanced=advanced)
    page = env["client"].get(path)
    assert page.status_code == 200 and "data-first-rows" not in page.text and "etag" not in page.headers


def test_every_file_written_into_the_page_can_stand_in_a_script_element():
    """One that cannot (it holds "</script" or "<!--") leaves the page as it was, so the rows would be late again without anyone seeing."""
    for name in {*first_rows.SCRIPTS["overview"], *first_rows.SCRIPTS["jobs"], "first-rows.js"}:
        assert first_rows._source(STATIC / name) is not None, name
    assert (STATIC / "index.html").read_text().count(first_rows.MARK) == 1
