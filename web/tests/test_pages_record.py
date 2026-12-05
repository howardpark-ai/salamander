"""The New session form's project list is read from stackshot's project record (`client.py get projects --scope all`), and from the
pages checkout only when the client does not answer.

The record has no page `type`: a `listed` project is what a `type: project` page was. A hidden or retired project stays out of the
list as before. The client is a stub script here (no real stackshot); the page-scan tests (test_project_groups.py) keep the
checkout path under test."""

from __future__ import annotations

import asyncio
import json
import sys

from sala_web import config as C
from sala_web import spawn as SP

ROWS = [
    {"id": "row-1", "key": "projects/zeta", "title": "Zeta", "name": "zeta", "scope": "demo", "listed": True, "hidden": False,
     "keeper": "demo-zeta-main", "main": "demo-zeta-main", "agents": {}, "items_30d": 3, "status": "active", "retired": False},
    {"id": "row-2", "key": "projects/alpha", "title": "Alpha", "name": "alpha", "scope": "demo", "listed": True, "hidden": False,
     "keeper": "", "main": "", "agents": {}, "items_30d": 0, "status": "", "retired": False},
    {"id": "row-3", "key": "projects/alpha/notes", "title": "Alpha notes", "name": "notes", "scope": "demo", "listed": False,
     "hidden": False, "status": "active", "retired": False},
    {"id": "row-4", "key": "projects/quiet", "title": "Quiet", "listed": True, "hidden": True, "status": "active", "retired": False},
    {"id": "row-5", "key": "projects/old", "title": "Old", "listed": True, "hidden": False, "status": "active", "retired": True},
    {"id": "row-6", "key": "projects/done", "title": "Done", "listed": True, "hidden": False, "status": "Archived", "retired": False},
    {"key": 7, "title": "not a row"},
]


def stub(tmp_path, body: str) -> list[str]:
    """A client stand-in: the script's source `body` run by python3, which is the command's shape (`python3 <client> get projects ...`)."""
    script = tmp_path / "client.py"
    script.write_text(body)
    return [sys.executable, str(script), "get", "projects", "--scope", "all"]


def answering(tmp_path, payload) -> list[str]:
    return stub(tmp_path, "import json, sys\nprint(json.dumps(%r))\n" % (payload,))


def make_checkout(tmp_path):
    brain = tmp_path / "brain"
    (brain / "projects").mkdir(parents=True)
    (brain / "projects" / "from-checkout.md").write_text("---\ntitle: From checkout\ntype: project\n---\n")
    return brain


def test_the_list_is_the_record_with_hidden_and_retired_left_out(tmp_path):
    cache = SP.PagesCache(None, ["projects"], answering(tmp_path, {"scope": "all", "projects": ROWS}))
    pages = asyncio.run(cache.get())
    assert pages == [{"key": "projects/alpha", "title": "Alpha"}, {"key": "projects/alpha/notes", "title": "Alpha notes"},
                     {"key": "projects/zeta", "title": "Zeta"}]
    assert cache.error is None and cache.source == "record" and cache.record_error is None


def test_listed_is_what_type_project_was(tmp_path):
    cache = SP.PagesCache(None, ["projects"], answering(tmp_path, {"projects": ROWS}))
    assert asyncio.run(cache.types()) == {"projects/zeta": "project", "projects/alpha": "project", "projects/alpha/notes": ""}


def test_the_record_is_read_without_any_checkout(tmp_path):
    cache = SP.PagesCache(tmp_path / "missing", ["projects"], answering(tmp_path, {"projects": ROWS[:1]}))
    assert [p["key"] for p in asyncio.run(cache.get())] == ["projects/zeta"] and cache.error is None


def test_a_client_that_does_not_answer_falls_back_to_the_checkout_scan(tmp_path):
    brain = make_checkout(tmp_path)
    for body in ("import sys\nsys.exit(3)\n", "print('not json')\n", "print('{\"projects\": 5}')\n", "print('[]')\n"):
        cache = SP.PagesCache(brain, ["projects"], stub(tmp_path, body))
        assert [p["key"] for p in asyncio.run(cache.get())] == ["projects/from-checkout"], body
        assert asyncio.run(cache.types()) == {"projects/from-checkout": "project"}
        assert cache.error is None and cache.source == "checkout" and cache.record_error, body
    gone = SP.PagesCache(None, ["projects"], stub(tmp_path, "import sys\nsys.exit(1)\n"))
    assert asyncio.run(gone.get()) == [] and gone.error == "no pages checkout: SALA_BRAIN_DIR is not set" and gone.record_error
    assert asyncio.run(gone.types()) is None
    nodir = SP.PagesCache(tmp_path / "missing", ["projects"], ["/nonexistent/client-for-test"])
    assert asyncio.run(nodir.get()) == [] and "no pages checkout at" in (nodir.error or "") and nodir.record_error


def test_a_client_that_hangs_is_given_up_on_at_the_timeout(tmp_path):
    brain = make_checkout(tmp_path)
    cache = SP.PagesCache(brain, ["projects"], stub(tmp_path, "import time\ntime.sleep(30)\n"), timeout=0.5)
    assert [p["key"] for p in asyncio.run(cache.get())] == ["projects/from-checkout"]
    assert cache.source == "checkout" and "TimeoutError" in (cache.record_error or "")


def test_the_record_is_cached_for_the_ttl(tmp_path):
    counter = tmp_path / "calls"
    cmd = stub(tmp_path, "import json\nopen(%r, 'a').write('x')\nprint(json.dumps({'projects': [{'key': 'projects/a', 'listed': True}]}))\n" % str(counter))
    cache = SP.PagesCache(None, ["projects"], cmd)

    async def twice():
        await cache.get()
        await cache.types()
        return await cache.get()
    asyncio.run(twice())
    assert counter.read_text() == "x"


def test_no_command_is_the_checkout_scan_as_before(tmp_path):
    brain = make_checkout(tmp_path)
    cache = SP.PagesCache(brain, ["projects"])
    assert [p["key"] for p in asyncio.run(cache.get())] == ["projects/from-checkout"] and cache.source == "checkout"


def test_the_command_is_the_stackshot_client_with_get_projects_scope_all(monkeypatch, tmp_path):
    monkeypatch.delenv("SALA_WEB_PROJECTS_CMD", raising=False)
    monkeypatch.setenv("SALA_STACKSHOT_DIR", str(tmp_path))
    assert C._projects_cmd() == ["python3", str(tmp_path / "stackshot" / "fleet" / "client.py"), "get", "projects", "--scope", "all"]
    monkeypatch.setenv("SALA_STACKSHOT_DIR", "")
    assert C._projects_cmd() == []
    monkeypatch.setenv("SALA_WEB_PROJECTS_CMD", "echo hi")
    assert C._projects_cmd() == ["echo", "hi"]
