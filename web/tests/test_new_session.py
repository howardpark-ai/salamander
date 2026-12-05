"""The New session form: the one way the page makes a session, through
sala's operation queue (`web/README.md`, *New session*).

What a wrong answer costs here is a session the owner did not ask for, or one he asked for that never comes: a spawn sent
with another project, role, name or mandate than the form showed; a mandate that reaches sala changed (a Korean text
with quotes, a leading dash, a `$(…)`, read back other than typed); typed text that reaches a shell; a second spawn from a
double tap; a refusal shown as markup; or the queue's own answer (the lines to add to the page, the record that cannot answer) lost
on the way to him. Every check guards one of those. Nothing here runs sala or touches tmux: `sala` is a stand-in script
in tmp_path that records its argv and the mandate file's text and answers as the queue does in the mode the test set
(queued, exit 3 with the ADD-TO-PAGE block, a record that cannot answer, a refusal, slow, nothing); the project pages are a few files under
a temporary pages checkout; the browser tests run in a headless Chromium when one is installed (conftest.py: `served`,
`browser`), with api/sessions a stub whose list the test extends to make the new session "appear"."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from starlette.testclient import TestClient

from sala_web import spawn as SP
from sala_web.app import create_app
from sala_web.config import Settings
from helpers_new_session import (
    APP_JS,
    env,  # noqa: F401  (fixture)
    GOOD,
    INDEX,
    OP,
    PAGES,
    README,
    sala,  # noqa: F401  (fixture)
    WORDS_RE,
)

MANDATE = ('세션입니다.\n- 첫 줄은 대시로 시작합니다\n"따옴표"와 \'작은따옴표\', 백틱 `x`, $(id), ${HOME}, 그리고 탭\t문자.\n'
           "  들여쓴 줄\n\n마지막 줄 (줄바꿈 없음)")


# ── the server ───────────────────────────────────────────────────────────────
def test_options_list_the_project_pages_and_what_the_form_offers(env):
    r = env["client"].get("/api/spawn/options")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    o = r.json()
    # every page under the page dirs, nested too, sorted by key; a README, a redirect or archive stub, a file outside the
    # dirs and a name that is no key are left out (pages.py's read_pages leaves them out as well)
    assert o["projects"] == [{"key": k, "title": t} for k, (t, _) in sorted(PAGES.items())]
    assert o["dirs"] == ["projects", "example"] and o["lanes"] == ["subscription-1", "subscription-2", "api", "bedrock", "aws-platform"]   # sdk is not spawned
    assert o["efforts"] == ["low", "medium", "high", "xhigh", "max"] and o["nameMax"] == 48 and o["mandateMax"] == 20480
    assert o["error"] is None


def test_options_carry_the_models_and_what_use_default_resolves_to(env):
    """the form says "use default (<value>)" with the real values: the lane `sala lane` launches on, and the model
    and effort of the lane's settings.json (the reader's unit tests are below)."""
    c, s = env["client"], env["sala"]
    o = c.get("/api/spawn/options").json()
    assert o["models"] == ["opus", "sonnet", "haiku", "fable"] and o["defaults"]["lane"] == "subscription-1" and o["defaults"]["model"] == "" and o["defaults"]["effort"] == "", o
    s.lane_default("subscription-2")
    (env["settings"].claude_dir / "settings.json").write_text(json.dumps({"model": "opus[1m]", "effortLevel": "xhigh"}))
    d = c.get("/api/spawn/options").json()["defaults"]
    assert d == {"lane": "subscription-2", "model": "opus[1m]", "effort": "xhigh"}, d
    assert not [r for r in s.records() if r["argv"][:1] == ["lane"]]   # the lane question is not an unexpected call


def test_a_slow_sala_does_not_hold_the_options_for_long(env):
    """`sala lane --json` is asked together with the project list and cut at a few seconds: a sala that takes 12 s leaves the lane's
    "use default" without a value, and the options still come (they used to wait the 15 s of the lanes endpoint)."""
    import time as _t

    env["sala"].lane_sleep(12)
    t0 = _t.time()
    r = env["client"].get("/api/spawn/options")
    took = _t.time() - t0
    assert r.status_code == 200 and r.json()["defaults"]["lane"] == "" and r.json()["lanes"], r.text[:300]
    assert took < 8, took


def test_claude_defaults_reads_the_model_and_the_effort_of_settings(tmp_path):
    def read(doc) -> dict:
        (tmp_path / "settings.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))
        return SP.claude_defaults(tmp_path)
    assert SP.claude_defaults(tmp_path / "nowhere") == {"model": "", "effort": ""}
    assert read("{not json") == {"model": "", "effort": ""}
    assert read([1]) == {"model": "", "effort": ""}
    assert read({"model": "opus", "effortLevel": "high"}) == {"model": "opus", "effort": "high"}
    # the effort the model's own setting names beats the top-level one
    assert read({"model": "claude-opus-5-5", "effortLevel": "high", "modelSettings": {"claude-opus-5-5": {"effortLevel": "max"}}}) == \
        {"model": "claude-opus-5-5", "effort": "max"}
    # a value that is no plain word (it will be printed in the form) is left out
    assert read({"model": "opus; id", "effortLevel": "<b>"}) == {"model": "", "effort": ""}
    assert read({"model": 5, "effortLevel": ["x"]}) == {"model": "", "effort": ""}


def test_options_without_a_pages_checkout_say_so(sala, tmp_path):
    (tmp_path / "claude" / "sessions").mkdir(parents=True)
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=tmp_path / "claude",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], **{**sala.settings_kw(), "brain_dir": tmp_path / "nowhere"})
    o = TestClient(create_app(settings)).get("/api/spawn/options").json()
    assert o["projects"] == [] and "nowhere" in o["error"]


def test_the_suggested_name_comes_from_sala(env):
    c = env["client"]
    # the form makes no front agent, so no -main is suggested: a random word follows the prefix
    assert c.get("/api/spawn/suggest", params={"project": "projects/gamma-harbor", "role": "back"}).json() == {"name": "gamma-harbor-pink"}
    assert c.get("/api/spawn/suggest", params={"project": "projects/gamma-harbor", "role": "front"}).status_code == 400
    assert c.get("/api/spawn/suggest", params={"project": "projects/demo", "role": "back"}).json() == {"name": "demo-pink"}
    assert env["sala"].records()[-1]["argv"] == ["spawn", "--suggest-name", "--project", "projects/demo", "--role", "back"]
    # the page's own prefix (the project's real one, wiki and not a scope-derived one) is passed on, and checked here
    assert c.get("/api/spawn/suggest", params={"project": "projects/gbrain", "role": "back", "prefix": "wiki"}).json() == {"name": "wiki-pink"}
    assert env["sala"].records()[-1]["argv"] == ["spawn", "--suggest-name", "--project", "projects/gbrain", "--role", "back", "--prefix", "wiki"]
    for bad in ("Example", "example-", "-example", "a b", "x;id", "a" * 60):
        assert c.get("/api/spawn/suggest", params={"project": "projects/gbrain", "role": "back", "prefix": bad}).status_code == 400, bad
    n = len(env["sala"].records())
    assert c.get("/api/spawn/suggest", params={"project": "gamma-harbor", "role": "back"}).status_code == 400
    assert c.get("/api/spawn/suggest", params={"project": "projects/x", "role": "main"}).status_code == 400
    assert c.get("/api/spawn/suggest", params={"project": "projects/x;id", "role": "back"}).status_code == 400
    assert len(env["sala"].records()) == n   # a bad shape never reaches sala


@pytest.mark.parametrize("body, status", [
    ([1, 2], 400),
    ({**GOOD, "name": "Solo-Main"}, 400),
    ({**GOOD, "name": "-main"}, 400),
    ({**GOOD, "name": "main-"}, 400),
    ({**GOOD, "name": "a b"}, 400),
    ({**GOOD, "name": "x" * 49}, 400),
    ({**GOOD, "name": ""}, 400),
    ({**GOOD, "project": "gamma-harbor"}, 400),
    ({**GOOD, "project": "notes/x"}, 400),
    ({**GOOD, "project": "projects/Ab"}, 400),
    ({**GOOD, "project": "projects/x/"}, 400),
    ({**GOOD, "project": "projects/../etc"}, 400),
    ({**GOOD, "role": "main"}, 400),
    ({**GOOD, "role": "front"}, 400),                      # the form makes no front agent
    ({**GOOD, "role": "back"}, 400),                       # a background agent without a mandate
    ({**GOOD, "role": "back", "mandate": "  \n "}, 400),
    ({**GOOD, "effort": "ultra"}, 400),
    ({**GOOD, "lane": "sdk"}, 400),
    ({**GOOD, "lane": "max; id"}, 400),
    ({**GOOD, "model": "opus; rm -rf /"}, 400),
    ({**GOOD, "model": "opus 5"}, 400),
    ({**GOOD, "name": ["x"]}, 400),
    ({**GOOD, "cwd": "/tmp"}, 400),                        # a field the form does not have
    ({**GOOD, "mandate": "x" * (20 * 1024 + 1)}, 413),
])
def test_a_bad_field_is_refused_here_and_never_reaches_sala(env, body, status):
    r = env["client"].post("/api/spawn", json=body)
    assert r.status_code == status, r.text
    assert r.json()["ok"] is False and r.json()["error"]
    assert env["sala"].spawns() == []
    assert not (env["settings"].mandates_dir.exists() and list(env["settings"].mandates_dir.iterdir()))


def test_cross_origin_wrong_content_type_and_a_huge_body_are_refused_like_every_post(env):
    c = env["client"]
    assert c.post("/api/spawn", json=GOOD, headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/spawn", json=GOOD, headers={"Origin": "null"}).status_code == 403
    assert c.post("/api/spawn", content=json.dumps(GOOD).encode(), headers={"Content-Type": "text/plain"}).status_code == 415
    assert c.get("/api/spawn").status_code == 405
    assert c.post("/api/spawn", content=b"{" + b" " * (64 * 1024) + b"}", headers={"Content-Type": "application/json"}).status_code == 413
    assert c.post("/api/spawn", content=b"{not json", headers={"Content-Type": "application/json"}).status_code == 400
    assert env["sala"].spawns() == []
    # the same origin as the Host is fine
    r = c.post("/api/spawn", json=GOOD, headers={"Origin": "http://testserver"})
    assert r.status_code == 202, r.text


def test_the_argv_and_the_mandate_file_carry_what_the_form_sent(env):
    c, s = env["client"], env["sala"]
    body = {"project": "projects/gamma-harbor", "role": "back", "name": "gamma-harbor-helper", "mandate": MANDATE,
            "lane": "subscription-2", "model": "claude-opus-5-5", "effort": "high"}
    r = c.post("/api/spawn", json=body)
    assert r.status_code == 202, r.text
    assert r.json() == {"ok": True, "op": OP, "name": "gamma-harbor-helper", "project": "projects/gamma-harbor", "role": "back",
                        "output": r.json()["output"]}
    assert f"queued op {OP}" in r.json()["output"]
    (rec,) = s.spawns()
    argv = rec["argv"]
    path = argv[argv.index("--mandate") + 1]
    # one argv list, every option in its place, the mandate as a file path, the words last
    assert argv == ["op", "spawn", "gamma-harbor-helper", "--project", "projects/gamma-harbor", "--role", "back", "--mandate", path,
                    "--lane", "subscription-2", "--model", "claude-opus-5-5", "--effort", "high", "--from", "sala-web", "--words", argv[-1]]
    m = WORDS_RE.match(argv[-1])
    assert m and m.groups()[:3] == ("back", "gamma-harbor-helper", "projects/gamma-harbor"), argv[-1]
    # the mandate: the typed text byte for byte (plus a file's final newline), 0600, under state_dir/mandates/, and kept
    # after a queued spawn (the session reads it at its first prompt, after the operation has ended)
    assert rec["mandate"] == MANDATE + "\n" and rec["mandate_mode"] == 0o600
    mfile = env["settings"].mandates_dir / os.path.basename(path)
    assert os.path.dirname(path) == str(env["settings"].mandates_dir) and mfile.exists()
    assert SP.MANDATE_RE.match(mfile.name) and mfile.name.endswith("-gamma-harbor-helper.md")
    assert mfile.read_text(encoding="utf-8") == MANDATE + "\n"
    # the folded options left empty are not sent, and a session needs no mandate: the argv has none of them
    r = c.post("/api/spawn", json={**GOOD, "mandate": "", "lane": "", "model": "", "effort": ""})
    assert r.status_code == 202, r.text
    argv = s.spawns()[-1]["argv"]
    assert argv == ["op", "spawn", "gamma-harbor-main", "--project", "projects/gamma-harbor", "--role", "none", "--from", "sala-web", "--words", argv[-1]]
    assert s.spawns()[-1]["mandate"] is None
    # CRLF from a browser arrives as LF
    r = c.post("/api/spawn", json={**GOOD, "mandate": "a\r\nb\rc"})
    assert r.status_code == 202 and s.spawns()[-1]["mandate"] == "a\nb\nc\n"


def test_a_session_with_no_agent_role_reaches_the_queue_as_role_none(env):
    """The form's session choice: role none goes to `op spawn --role none`, needs no mandate, and its words say it is a session with no agent role."""
    c, s = env["client"], env["sala"]
    r = c.post("/api/spawn", json={"project": "projects/gamma-harbor", "role": "none", "name": "gamma-harbor-fox"})
    assert r.status_code == 202, r.text
    argv = s.spawns()[-1]["argv"]
    assert argv[:7] == ["op", "spawn", "gamma-harbor-fox", "--project", "projects/gamma-harbor", "--role", "none"] and "--mandate" not in argv, argv
    assert " new session (no agent role) gamma-harbor-fox in projects/gamma-harbor, " in argv[-1], argv[-1]
    assert r.json()["role"] == "none"
    # the suggestion is asked of sala with the same role, and is never -main: sala answers a word for it
    d = c.get("/api/spawn/suggest", params={"project": "projects/gamma-harbor", "role": "none", "prefix": "gamma-harbor"}).json()
    assert d["name"].startswith("gamma-harbor-") and d["name"] != "gamma-harbor-main", d
    assert s.records()[-1]["argv"][:2] == ["spawn", "--suggest-name"] and "none" in s.records()[-1]["argv"]
    # a word that is no role is still refused here
    r = c.post("/api/spawn", json={"project": "projects/gamma-harbor", "role": "lead", "name": "gamma-harbor-fox"})
    assert r.status_code == 400 and "back or none" in r.json()["error"], r.text


def test_what_the_queue_answers_reaches_the_page_as_it_is(env, monkeypatch):
    c, s = env["client"], env["sala"]
    body = {**GOOD, "mandate": "x"}
    s.mode("exit3")
    r = c.post("/api/spawn", json=body)
    assert r.status_code == 409, r.text
    d = r.json()
    assert d["ok"] is False and d["code"] == "not-listed" and d["page"] == "projects/gamma-harbor" and d["name"] == "gamma-harbor-main"
    # the block: from the unindented marker line to the end, exactly (the indented copy in the plan is not it)
    assert d["block"] == ("REGISTER: projects/gamma-harbor\n"
                          "python3 ~/stackshot/stackshot/fleet/client.py post project-agent projects/gamma-harbor gamma-harbor-main --role main --front --mandate \"<one line>\"   # \"quoted\" & <tagged>")
    assert "ADD-TO-PAGE" not in d["block"] and "agents:" not in d["block"]
    assert d["keeper"] == "the project's keeper was asked to register it in one stackshot message (to projects/gamma-harbor)"
    assert "✗ refused" in d["error"] and "not on the page's agents map" in d["error"]
    s.mode("norecord")
    r = c.post("/api/spawn", json=body)
    assert r.status_code == 409 and r.json()["code"] == "refused" and r.json()["exit"] == 1
    assert "project record cannot answer" in r.json()["error"] and "NO-PAGE" not in r.json()["error"]
    s.mode("refuse")
    r = c.post("/api/spawn", json=body)
    assert r.status_code == 409 and r.json()["code"] == "refused" and r.json()["exit"] == 1
    assert "<script>alert(1)</script>" in r.json()["error"] and "✗ refused" in r.json()["error"]
    s.mode("nothing")
    r = c.post("/api/spawn", json=body)
    assert r.status_code == 502 and r.json()["code"] == "error" and "queued op" in r.json()["error"]
    # too slow: the process is stopped, 502
    monkeypatch.setattr(SP, "QUEUE_TIMEOUT", 0.5)
    s.mode("slow", slow=5)
    t0 = time.time()
    r = c.post("/api/spawn", json=body)
    assert r.status_code == 502 and "did not finish" in r.json()["error"] and time.time() - t0 < 4, r.text
    # a refused, failed or late spawn leaves no mandate file behind; five were written, none stays
    assert len(s.spawns()) == 5
    assert not list(env["settings"].mandates_dir.iterdir())
    # sala missing altogether
    monkeypatch.setattr(SP, "QUEUE_TIMEOUT", 90.0)
    settings = Settings(socket=s.dir / "s2.sock", state_dir=s.dir / "state2", claude_dir=env["settings"].claude_dir,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], **{**s.settings_kw(), "sala_cmd": [str(s.dir / "no-such-sala")]})
    r = TestClient(create_app(settings)).post("/api/spawn", json=body)
    assert r.status_code == 502 and r.json()["code"] == "error" and "could not run sala" in r.json()["error"]


def test_one_spawn_in_flight_at_a_time(env):
    c, s = env["client"], env["sala"]
    s.mode("slow", slow=1.5)
    first: list = []
    t = threading.Thread(target=lambda: first.append(c.post("/api/spawn", json=GOOD)))
    t.start()
    time.sleep(0.5)   # the first is inside the queue call (the stand-in sleeps 1.5 s)
    second = c.post("/api/spawn", json={**GOOD, "name": "gamma-harbor-other"})
    t.join(timeout=10)
    assert second.status_code == 409 and second.json()["code"] == "busy", second.text
    assert first and first[0].status_code == 202, first and first[0].text
    assert [r["argv"][2] for r in s.spawns()] == ["gamma-harbor-main"]   # the second never ran


def test_the_operation_state_is_read_from_the_marker(env):
    c, s = env["client"], env["sala"]
    assert c.get("/api/spawn/status", params={"op": OP}).status_code == 404
    for bad in ("", "abc", "1-", "../x", "1760500000-4242/..", "1" * 13 + "-1"):
        assert c.get("/api/spawn/status", params={"op": bad}).status_code == 400, bad
    (s.state / "ops").mkdir(parents=True)
    (s.state / "ops" / f"{OP}.op").write_text("verb=spawn\nstate=running\nfrom=sala-web\ntime=1760500000\nstarted=1760500003\n"
                                              "arg=gamma-x\narg=--project\narg=projects/ab\narg=--words\narg=a=b=c\nresult=\n")
    r = c.get("/api/spawn/status", params={"op": OP})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"op": OP, "state": "running", "result": "", "args": ["gamma-x", "--project", "projects/ab", "--words", "a=b=c"],
                        "verb": "spawn", "from": "sala-web", "time": "1760500000", "started": "1760500003"}
    s.marker("stuck", "the lane cannot launch", done=True)
    d = c.get("/api/spawn/status", params={"op": OP}).json()
    assert d["state"] == "stuck" and d["result"] == "the lane cannot launch"


DUBAI = ZoneInfo("Asia/Dubai")


def test_the_words_and_the_stamp():
    """The stamp is in the SALA_TZ zone (conftest sets Asia/Dubai) and carries the zone's own label."""
    assert SP.zone_stamp(datetime(2026, 10, 15, 5, 5, tzinfo=timezone.utc)) == "09:05 Thu Oct 15th +04"
    assert SP.words_for("back", "gamma-x-helper", "projects/gamma-x", datetime(2026, 10, 15, 23, 59, tzinfo=DUBAI)) == \
        "Rowan, via the sala web form: new back gamma-x-helper in projects/gamma-x, 23:59 Thu Oct 15th +04"
    suffix = {d: SP.zone_stamp(datetime(2026, 10, d, 12, 0, tzinfo=DUBAI)).rsplit(" ", 1)[0][-4:].strip()[len(str(d)):] for d in range(1, 32)}
    assert {d: s for d, s in suffix.items() if s != "th"} == {1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd", 31: "st"}


def test_the_stamp_follows_SALA_TZ_and_says_the_zone_it_is_in(monkeypatch):
    """No zone is built in: Europe/Berlin gives Berlin's time and its own label (CEST in October), and unset gives the
    machine's local time (TZ), labelled by it, not Asia/Dubai."""
    moment = datetime(2026, 10, 15, 5, 5, tzinfo=timezone.utc)
    monkeypatch.setenv("SALA_TZ", "Europe/Berlin")
    assert SP.zone_stamp(moment) == "07:05 Thu Oct 15th CEST"
    monkeypatch.delenv("SALA_TZ")
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    assert SP.zone_stamp(moment) == "22:05 Wed Oct 14th PDT"
    assert "+04" not in SP.words_for("front", "gamma-x-main", "projects/gamma-x", moment)


def test_old_mandate_files_are_pruned_with_the_uploads(tmp_path):
    d = tmp_path / "mandates"
    d.mkdir()
    old, new, other = d / f"{'a' * 16}-gamma-x.md", d / f"{'b' * 16}-gamma-y.md", d / "keep.txt"
    for p in (old, new, other):
        p.write_text("x")
    long_ago = time.time() - 31 * 86400
    os.utime(old, (long_ago, long_ago))
    os.utime(other, (long_ago, long_ago))
    SP.prune_mandates(d, 30)
    assert not old.exists() and new.exists() and other.exists()   # only the form's own files, only the old ones


# ── the page ─────────────────────────────────────────────────────────────────
def test_the_markup_and_the_rules_the_code_keeps():
    top = INDEX[INDEX.index('<nav class="side-top"'):INDEX.index("</nav>", INDEX.index('<nav class="side-top"'))]
    assert top.index('id="side-new"') < top.index('id="side-ovw"')   # New session above the Overview, above the list
    assert re.search(r'<a id="side-new"[^>]*href="{{pre}}new"', top) and "aria-haspopup" not in top and "new-sheet" not in INDEX   # a link to a page of its own, no dialog
    assert re.search(r'<section id="new-pane" class="pane"', INDEX) and 'new-scrim' not in INDEX and 'new-sheet' not in APP_JS
    assert '<form id="ns-form" class="np ns-form" novalidate' in INDEX
    assert '<textarea id="ns-mandate"' in INDEX and '<button id="ns-submit" class="ns-submit" type="submit" disabled data-i18n="ui.ns.create">' in INDEX
    assert re.search(r'<input type="radio" name="ns-role" value="none" checked>', INDEX)
    section = APP_JS[APP_JS.index("/* ---------- new session"):APP_JS.index("/* ---------- selection, address")]
    assert ".innerHTML" not in section and "insertAdjacentHTML" not in section   # the queue's words are shown as text only
    assert 'nsEl.mandate.addEventListener("keydown"' not in section            # Enter and Tab in the mandate stay the browser's
    assert 'nsPost("api/spawn", ' in section and 'fetch(url, { method: "POST"' in section   # every step is a POST that is never repeated on its own
    assert "ADD-TO-PAGE" not in section and "ns-copy" not in section and "ns-copy" not in INDEX   # the block is never shown or used again
    assert 'id="ns-scopes"' in INDEX and 'id="ns-picked"' in INDEX and 'id="ns-newproj"' not in INDEX and 'id="ns-newslug"' not in INDEX
    assert "It never creates, kills" not in README and "New session form" in README
