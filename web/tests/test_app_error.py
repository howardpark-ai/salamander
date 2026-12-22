"""POST and GET /api/app-error: the Android app's page-load errors, kept in a small private file (routes_apperror.py).

Held, against a real app and a real filesystem:
  - a report is stored as one line rebuilt from checked fields; a query string, an item key, a host and any other field never reach the file;
  - a request that is not the owner's, comes from another site, has another content type or is over 1 KB is refused and writes nothing;
  - at most one stored report per 30 s and 20 per day, and a report over the limit is still a 204;
  - the file is 0600, capped, and rotated once to `.1`;
  - GET gives the counts of the last 7 days and the last 20 lines.
All addresses are invented (example.test)."""

from __future__ import annotations

import json
import stat
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from sala_web import routes_apperror as RA
from sala_web.app import create_app
from sala_web.config import Settings

JSON = {"Content-Type": "application/json"}
OWNER = "owner@example.test"
HEADER = "X-Test-Identity"
T0 = datetime(2026, 3, 4, 12, 0, 0, tzinfo=timezone(timedelta(hours=9)))


@pytest.fixture(autouse=True)
def no_owner_list(monkeypatch):
    monkeypatch.delenv("SALA_OWNER_EMAILS", raising=False)
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER", raising=False)


@pytest.fixture
def clock(monkeypatch):
    now = [T0]
    monkeypatch.setattr(RA, "_now", lambda: now[0])
    return now


def make(tmp_path):
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", sala_state_dir=tmp_path / "sala",
                        claude_dir=tmp_path / "claude", tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"],
                        sala_models=tmp_path / "none.tsv", admin_key=tmp_path / "none-key", min_free_bytes=0)
    return TestClient(create_app(settings)), tmp_path / "sala" / RA.FILE


def report(**kw) -> dict:
    return {"kind": "http-error", "code": 503, "path": "/api/app-error", "app": "1.2.3", "sdk": 34, "retry": False, "t_client": 1200, **kw}


def lines(file):
    return [json.loads(x) for x in file.read_text().splitlines()] if file.exists() else []


def test_a_report_is_stored_as_checked_fields_with_the_servers_time(tmp_path, clock):
    client, file = make(tmp_path)
    r = client.post("/api/app-error", json=report(), headers=JSON)
    assert r.status_code == 204 and r.content == b""
    assert lines(file) == [{"ts": "2026-03-04T12:00:00+09:00", "kind": "http-error", "code": 503, "path": "/api/app-error", "app": "1.2.3",
                            "sdk": 34, "retry": False, "t_client": 1200}]


def test_nothing_but_the_checked_fields_reaches_the_file(tmp_path, clock):
    client, file = make(tmp_path)
    body = report(path="https://host.example.test/api/s/example-alpha/send?token=secret#frag",
                  note="free text the app should not send", ts="1999-01-01T00:00:00+00:00", email="user@example.test")
    assert client.post("/api/app-error", json=body, headers=JSON).status_code == 204
    [rec] = lines(file)
    assert rec["path"] == "/api/s/:id/send"
    assert set(rec) == {"ts", "kind", "code", "path", "app", "sdk", "retry", "t_client"}
    text = file.read_text()
    for gone in ("secret", "token", "frag", "host.example.test", "example-alpha", "free text", "user@example.test", "1999"):
        assert gone not in text


WORDS = frozenset({"api", "outbox", "s", "send", "jobs"})


@pytest.mark.parametrize("raw, shape", [
    ("/api/outbox?x=1", "/api/outbox"),                   # known route words are kept
    ("/api/outbox/zebrafinch", "/api/outbox/:id"),        # a word no route has is :id, the old leak case
    ("/zebrafinch/send", "/:id/send"),
    ("/api/u/ab12cd34ef56ab78", "/api/:id/:id"),          # an id-like segment
    ("/api/jobs/job-12", "/api/jobs/:id"),
    ("/api/s/outbox/send", "/api/s/:id/send"),            # the name after s is a session's, even when it is a route word
    ("", "/"),
    ("https://example.test", "/"),
    ("/" + "api/" * 40, "/api/api/api/api/api/api"),
])
def test_a_path_is_cut_to_its_route_shape(raw, shape):
    assert RA.path_shape(raw, WORDS) == shape and len(shape) <= RA.MAX_PATH


def test_the_words_come_from_the_apps_registered_routes(tmp_path):
    client, _ = make(tmp_path)
    words = RA.route_words(client.app.routes)
    assert {"api", "app-error", "app-signin", "app-update"} <= words
    assert "zebrafinch" not in words and not any("{" in w for w in words)


def test_a_stored_path_leaks_no_unregistered_word(tmp_path, clock):
    client, file = make(tmp_path)
    assert client.post("/api/app-error", json=report(path="/api/outbox/zebrafinch"), headers=JSON).status_code == 204
    [rec] = lines(file)
    assert rec["path"] == "/api/outbox/:id" and "zebrafinch" not in file.read_text()


@pytest.mark.parametrize("bad", [
    {"code": True}, {"code": 100000}, {"code": "503"}, {"sdk": "34"}, {"sdk": 0}, {"app": "1.2"}, {"app": "1.2.3 beta"},
    {"retry": "yes"}, {"t_client": -1}, {"t_client": 10**15}, {"path": 5},
])
def test_a_field_that_fails_its_check_is_dropped_not_stored(tmp_path, clock, bad):
    client, file = make(tmp_path)
    assert client.post("/api/app-error", json=report(**bad), headers=JSON).status_code == 204
    [rec] = lines(file)
    assert next(iter(bad)) not in rec or (next(iter(bad)) == "path" and rec["path"] == "/api/app-error")


@pytest.mark.parametrize("body", [{"kind": "other"}, {"code": 1}, ["load-error"], "load-error", None])
def test_a_report_without_a_valid_kind_is_a_400_and_stores_nothing(tmp_path, clock, body):
    client, file = make(tmp_path)
    assert client.post("/api/app-error", content=json.dumps(body), headers=JSON).status_code == 400
    assert not file.exists()


def test_not_json_is_a_400(tmp_path, clock):
    client, file = make(tmp_path)
    assert client.post("/api/app-error", content=b"{nope", headers=JSON).status_code == 400
    assert not file.exists()


@pytest.mark.parametrize("identity", [None, "other@example.test"])
def test_a_request_that_is_not_the_owners_is_refused(tmp_path, monkeypatch, clock, identity):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    client, file = make(tmp_path)
    h = {**JSON, **({HEADER: identity} if identity else {})}
    assert client.post("/api/app-error", json=report(), headers=h).status_code == 403
    assert client.get("/api/app-error", headers=h).status_code == 403
    assert not file.exists()


def test_the_owner_is_accepted_when_owners_are_configured(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    client, file = make(tmp_path)
    assert client.post("/api/app-error", json=report(), headers={**JSON, HEADER: OWNER}).status_code == 204
    assert client.get("/api/app-error", headers={HEADER: OWNER}).status_code == 200
    assert len(lines(file)) == 1


def test_another_site_is_refused(tmp_path, clock):
    client, file = make(tmp_path)
    r = client.post("/api/app-error", json=report(), headers={**JSON, "Origin": "https://elsewhere.example"})
    assert r.status_code == 403 and not file.exists()


def test_another_content_type_is_a_415(tmp_path, clock):
    client, file = make(tmp_path)
    r = client.post("/api/app-error", content=json.dumps(report()), headers={"Content-Type": "text/plain"})
    assert r.status_code == 415 and not file.exists()


def test_a_body_over_1_kb_is_a_413(tmp_path, clock):
    client, file = make(tmp_path)
    r = client.post("/api/app-error", content=json.dumps(report(pad="x" * 2000)), headers=JSON)
    assert r.status_code == 413 and not file.exists()


def test_the_30_second_gap_is_kept_and_a_refused_report_is_a_204(tmp_path, clock):
    client, file = make(tmp_path)
    assert client.post("/api/app-error", json=report(), headers=JSON).status_code == 204
    clock[0] += timedelta(seconds=29)
    assert client.post("/api/app-error", json=report(), headers=JSON).status_code == 204
    assert len(lines(file)) == 1
    clock[0] += timedelta(seconds=1)
    assert client.post("/api/app-error", json=report(), headers=JSON).status_code == 204
    assert len(lines(file)) == 2


def test_twenty_a_day_then_the_day_rolls_on(tmp_path, clock):
    client, file = make(tmp_path)
    for _ in range(RA.MAX_PER_DAY + 5):
        assert client.post("/api/app-error", json=report(), headers=JSON).status_code == 204
        clock[0] += timedelta(minutes=2)
    assert len(lines(file)) == RA.MAX_PER_DAY
    clock[0] = T0 + timedelta(days=1, minutes=1)
    assert client.post("/api/app-error", json=report(), headers=JSON).status_code == 204
    assert len(lines(file)) == RA.MAX_PER_DAY + 1


def test_the_limit_survives_a_restart(tmp_path, clock):
    client, file = make(tmp_path)
    client.post("/api/app-error", json=report(), headers=JSON)
    again, _ = make(tmp_path)           # a new app over the same state directory
    clock[0] += timedelta(seconds=5)
    assert again.post("/api/app-error", json=report(), headers=JSON).status_code == 204
    assert len(lines(file)) == 1


def test_the_file_is_private(tmp_path, clock):
    client, file = make(tmp_path)
    client.post("/api/app-error", json=report(), headers=JSON)
    assert stat.S_IMODE(file.stat().st_mode) == 0o600


def test_the_file_is_capped_with_one_rotation(tmp_path, clock, monkeypatch):
    monkeypatch.setattr(RA, "MAX_FILE", 600)
    monkeypatch.setattr(RA, "MAX_PER_DAY", 10**6)
    client, file = make(tmp_path)
    old = file.with_name(file.name + ".1")
    for _ in range(30):
        client.post("/api/app-error", json=report(), headers=JSON)
        clock[0] += timedelta(seconds=31)
        assert file.stat().st_size <= 600
    assert old.exists() and old.stat().st_size <= 600
    assert sorted(p.name for p in file.parent.iterdir()) == [file.name, old.name]
    assert stat.S_IMODE(old.stat().st_mode) == 0o600 and stat.S_IMODE(file.stat().st_mode) == 0o600


def test_get_counts_the_last_seven_days_and_gives_the_last_twenty_lines(tmp_path, clock):
    client, file = make(tmp_path)
    file.parent.mkdir(parents=True)
    old = {"ts": (T0 - timedelta(days=9)).isoformat(timespec="seconds"), "kind": "load-error", "code": -2, "path": "/api/app-error"}
    file.write_text(json.dumps(old) + "\n")
    for i, (kind, code, path) in enumerate([("http-error", 503, "/api/app-error"), ("http-error", 503, "/api/app-error"), ("load-error", -2, "/api/jobs"),
                                           ("start-timeout", None, "/api/app-error")]):
        clock[0] = T0 + timedelta(minutes=i)
        client.post("/api/app-error", json=report(kind=kind, code=code, path=path), headers=JSON)
    clock[0] = T0 + timedelta(hours=1)
    r = client.get("/api/app-error")
    assert r.status_code == 200
    got = r.json()
    assert got["days"] == 7 and got["total"] == 4
    assert got["kinds"] == {"http-error": 2, "load-error": 1, "start-timeout": 1}
    assert got["codes"] == {"503": 2, "-2": 1}
    assert got["paths"] == {"/api/app-error": 3, "/api/jobs": 1}
    assert got["last"] == file.read_text().splitlines()[-20:] and len(got["last"]) == 5
    assert all(isinstance(x, str) for x in got["last"])


def test_get_with_no_file_is_empty(tmp_path, clock):
    client, _ = make(tmp_path)
    got = client.get("/api/app-error").json()
    assert got["total"] == 0 and got["kinds"] == {} and got["last"] == []


def test_deeply_nested_json_is_a_400_not_a_500(tmp_path, clock):
    client, file = make(tmp_path)
    assert client.post("/api/app-error", content=b"[" * RA.MAX_BODY, headers=JSON).status_code == 400
    assert not file.exists()


def test_a_parser_that_overflows_its_stack_is_a_400(tmp_path, clock, monkeypatch):
    def overflow(_raw):
        raise RecursionError

    monkeypatch.setattr(RA, "json", SimpleNamespace(loads=overflow))
    client, file = make(tmp_path)
    assert client.post("/api/app-error", content=b"[[[[", headers=JSON).status_code == 400
    assert not file.exists()
