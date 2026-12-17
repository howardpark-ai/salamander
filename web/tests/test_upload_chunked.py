"""A big file in pieces (routes_upload.py, /api/upload/chunked): start, pieces at their offsets, finish. The public address may refuse a body
over 100 MB, so the page sends a big file as several requests; the end result is the stored file and the JSON answer the single POST gives.

Held here:
  - in order, the pieces make one stored file and the answer has the single POST's keys, with the same folder and name rules;
  - a piece at the wrong offset is a 409 that says how many bytes the server holds, and nothing is written; asking the status says the same;
  - a finish before the file is whole is a 409; an empty file, a bad name, an unknown or malformed id and a cross-origin request are refused;
  - over the cap (declared, or more bytes than declared, or one piece over the piece limit) is refused and no folder stays;
  - a piece that breaks off half way is cut back to the last whole piece; an abort removes the folder; an abandoned upload is swept after a day;
  - a small file through the single POST is unchanged.
All names and bytes are invented; each test writes under its own tmp_path."""

from __future__ import annotations

import os
import time

from starlette.testclient import TestClient

from sala_web import appconst
from sala_web.app import create_app
from sala_web.config import Settings

BODY = bytes(range(256)) * 40   # 10 KB of binary
BASE = "/api/upload/chunked"


def make(tmp_path, **kw) -> tuple[TestClient, Settings]:
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=tmp_path / "claude",
                        tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"], sala_models=tmp_path / "none.tsv",
                        admin_key=tmp_path / "none-key", min_free_bytes=0, **kw)
    return TestClient(create_app(settings)), settings


def start(c, size=len(BODY), name="clip.mp4"):
    return c.post(BASE, params={"name": name, "size": size})


def put(c, ident, offset, data):
    return c.put(f"{BASE}/{ident}", params={"offset": offset}, content=data)


def left(settings) -> list[str]:
    return sorted(p.name for p in settings.uploads_dir.iterdir()) if settings.uploads_dir.is_dir() else []


def test_pieces_in_order_make_the_file_the_single_post_would(tmp_path):
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    assert len(ident) == 32
    for at in range(0, len(BODY), 4096):
        r = put(c, ident, at, BODY[at:at + 4096])
        assert r.status_code == 200 and r.json() == {"ok": True, "held": min(at + 4096, len(BODY)), "size": len(BODY)}, r.text
    assert c.get(f"{BASE}/{ident}").json() == {"ok": True, "size": len(BODY), "held": len(BODY)}
    d = c.post(f"{BASE}/{ident}").json()
    whole = c.post("/api/upload", params={"name": "clip.mp4"}, content=BODY, headers={"Content-Type": "video/mp4"}).json()
    assert sorted(d) == sorted(whole) and d["file"] is True and d["fileName"] == "clip.mp4" and d["size"] == len(BODY)
    assert d["name"] == f"{ident}/clip.mp4" and d["path"] == str(st.uploads_dir / ident / "clip.mp4")
    assert (st.uploads_dir / d["name"]).read_bytes() == BODY
    assert sorted(p.name for p in (st.uploads_dir / ident).iterdir()) == ["clip.mp4"]   # no temporary file, no meta left beside it
    assert c.get("/api/upload/" + d["name"]).content == BODY   # the read-back route still answers for it
    assert c.get(f"{BASE}/{ident}").status_code == 404 and c.post(f"{BASE}/{ident}").status_code == 404


def test_the_name_is_made_safe_as_the_single_post_makes_it(tmp_path):
    c, st = make(tmp_path)
    ident = start(c, name="../../etc/my report (1).pdf").json()["id"]
    put(c, ident, 0, BODY)
    d = c.post(f"{BASE}/{ident}").json()
    assert d["fileName"] == "my_report_1_.pdf" and (st.uploads_dir / ident / "my_report_1_.pdf").read_bytes() == BODY


def test_a_piece_at_the_wrong_offset_is_a_409_with_the_bytes_held_and_writes_nothing(tmp_path):
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    assert put(c, ident, 1000, BODY[1000:2000]).status_code == 409   # ahead of what is held
    put(c, ident, 0, BODY[:3000])
    for bad in (0, 2000, 5000):
        r = put(c, ident, bad, BODY[bad:bad + 100])
        assert r.status_code == 409 and r.json()["held"] == 3000 and r.json()["size"] == len(BODY) and not r.json()["ok"], (bad, r.text)
    assert (st.uploads_dir / ident / appconst.UPLOAD_PARTIAL).read_bytes() == BODY[:3000]
    assert put(c, ident, 3000, BODY[3000:]).status_code == 200   # going on from what the 409 said completes the file
    assert c.post(f"{BASE}/{ident}").status_code == 200


def test_a_finish_before_the_file_is_whole_is_a_409_and_keeps_what_is_held(tmp_path):
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    put(c, ident, 0, BODY[:100])
    r = c.post(f"{BASE}/{ident}")
    assert r.status_code == 409 and r.json()["held"] == 100
    assert (st.uploads_dir / ident / appconst.UPLOAD_PARTIAL).is_file()


def test_empty_and_unusable_starts_are_refused_and_leave_no_folder(tmp_path):
    c, st = make(tmp_path)
    assert start(c, size=0).status_code == 400
    assert c.post(BASE, params={"name": "a.bin"}).status_code == 400
    assert c.post(BASE, params={"name": "a.bin", "size": "many"}).status_code == 400
    assert c.post(BASE, params={"name": "a.bin", "size": -5}).status_code == 400
    assert left(st) == []
    ident = start(c).json()["id"]
    assert put(c, ident, 0, b"").status_code == 400   # an empty piece
    assert c.post(f"{BASE}/{ident}").status_code == 409


def test_a_declared_size_over_the_cap_is_refused_at_start(tmp_path):
    c, st = make(tmp_path, max_file_upload_bytes=5000)
    r = start(c, size=5001)
    assert r.status_code == 413 and "limit" in r.json()["error"] and left(st) == []
    assert start(c, size=5000).status_code == 200


def test_more_bytes_than_declared_end_the_upload_and_no_folder_stays(tmp_path):
    c, st = make(tmp_path)
    ident = start(c, size=1000).json()["id"]
    put(c, ident, 0, BODY[:600])
    r = put(c, ident, 600, BODY[:600])   # 1200 bytes in all
    assert r.status_code == 413 and left(st) == []
    assert c.get(f"{BASE}/{ident}").status_code == 404


def test_a_piece_over_the_piece_limit_ends_the_upload_and_no_folder_stays(tmp_path, monkeypatch):
    monkeypatch.setattr("sala_web.routes_upload.UPLOAD_PART_MAX", 2000)
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    assert put(c, ident, 0, BODY[:2000]).status_code == 200
    assert put(c, ident, 2000, BODY[2000:4500]).status_code == 413
    assert left(st) == []


def test_a_full_disk_ends_the_upload_and_no_folder_stays(tmp_path):
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    st.min_free_bytes = 1 << 62   # more than any disk holds
    assert put(c, ident, 0, BODY[:100]).status_code == 507
    assert left(st) == []


def test_a_piece_that_breaks_off_is_cut_back_to_the_last_whole_piece(tmp_path):
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    put(c, ident, 0, BODY[:1000])

    def torn():
        yield BODY[1000:1500]
        raise RuntimeError("the connection went away")

    try:
        c.put(f"{BASE}/{ident}", params={"offset": 1000}, content=torn())
    except Exception:   # the test client raises what the stream raised; the server side is what is checked
        pass
    assert (st.uploads_dir / ident / appconst.UPLOAD_PARTIAL).read_bytes() == BODY[:1000]
    assert c.get(f"{BASE}/{ident}").json()["held"] == 1000
    put(c, ident, 1000, BODY[1000:])
    assert c.post(f"{BASE}/{ident}").status_code == 200


def test_an_abort_removes_the_folder(tmp_path):
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    put(c, ident, 0, BODY[:100])
    assert c.delete(f"{BASE}/{ident}").json() == {"ok": True}
    assert left(st) == [] and c.delete(f"{BASE}/{ident}").status_code == 404


def test_an_abandoned_upload_is_swept_after_a_day_and_a_live_one_stays(tmp_path):
    c, st = make(tmp_path)
    old, live = start(c).json()["id"], start(c).json()["id"]
    put(c, old, 0, BODY[:100])
    put(c, live, 0, BODY[:100])
    t = time.time() - 1.5 * 86400
    os.utime(st.uploads_dir / old, (t, t))
    with TestClient(c.app):   # the app's start prunes
        pass
    assert left(st) == [live]
    assert put(c, live, 100, BODY[100:]).status_code == 200


def test_unknown_and_malformed_ids_are_a_404_and_the_folder_of_a_single_upload_is_no_chunked_one(tmp_path):
    c, st = make(tmp_path)
    whole = c.post("/api/upload", params={"name": "a.pdf"}, content=b"%PDF", headers={"Content-Type": "application/pdf"}).json()
    ident = whole["name"].split("/")[0]
    for bad in ("0" * 32, "not-an-id", "g" * 32, ident):
        assert c.get(f"{BASE}/{bad}").status_code == 404, bad
        assert put(c, bad, 0, b"x").status_code == 404, bad
        assert c.post(f"{BASE}/{bad}").status_code == 404, bad
        assert c.delete(f"{BASE}/{bad}").status_code == 404, bad
    assert (st.uploads_dir / whole["name"]).read_bytes() == b"%PDF"   # nothing of it was touched


def test_a_cross_origin_request_is_refused_on_each_writing_route(tmp_path):
    c, st = make(tmp_path)
    ident = start(c).json()["id"]
    other = {"Origin": "https://other.example.test"}
    assert c.post(BASE, params={"name": "a.bin", "size": 5}, headers=other).status_code == 403
    assert c.put(f"{BASE}/{ident}", params={"offset": 0}, content=b"x", headers=other).status_code == 403
    assert c.post(f"{BASE}/{ident}", headers=other).status_code == 403
    assert c.delete(f"{BASE}/{ident}", headers=other).status_code == 403
    assert left(st) == [ident]


def test_a_small_file_through_the_single_post_is_unchanged(tmp_path):
    c, st = make(tmp_path)
    d = c.post("/api/upload", params={"name": "notes.pdf"}, content=BODY, headers={"Content-Type": "application/octet-stream"}).json()
    folder, _, name = d["name"].partition("/")
    assert len(folder) == 32 and name == "notes.pdf" and d["size"] == len(BODY) and d["file"] is True
    assert [p.name for p in (st.uploads_dir / folder).iterdir()] == ["notes.pdf"]
    over = make(tmp_path / "small", max_file_upload_bytes=100)[0]
    assert over.post("/api/upload", params={"name": "a.bin"}, content=BODY, headers={"Content-Type": "application/octet-stream"}).status_code == 413


OWNER = "owner@example.test"
IDENTITY = "X-Demo-Email"
KEY_HEADER = "X-Stackshot-Proxy-Key"
ROUTES = [("POST", BASE), ("GET", f"{BASE}/{'a' * 32}"), ("PUT", f"{BASE}/{'a' * 32}"), ("POST", f"{BASE}/{'a' * 32}"),
          ("DELETE", f"{BASE}/{'a' * 32}"), ("POST", "/api/upload"), ("GET", f"/api/upload/{'a' * 32}/x.mp4")]


def owners_on(tmp_path, monkeypatch, key=False):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENTITY)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    if key:
        (tmp_path / "proxy-key").write_text("test-proxy-secret\n")
        monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "proxy-key"))


def call(c, method, path, headers):
    return c.request(method, path, headers=headers, params={"name": "clip.mp4", "size": 10, "offset": 0}, content=b"x")


def test_every_upload_route_is_the_owners(tmp_path, monkeypatch):
    owners_on(tmp_path, monkeypatch, key=True)
    c, st = make(tmp_path)
    for who in ({}, {IDENTITY: "someone-else@example.test"}, {IDENTITY: "someone-else@example.test", KEY_HEADER: "test-proxy-secret"},
                {IDENTITY: OWNER, KEY_HEADER: "wrong-secret"}):
        for method, path in ROUTES:
            r = call(c, method, path, who)
            assert r.status_code == 403 and r.text == "owner only", (method, path, who, r.status_code)
    assert not st.uploads_dir.exists() or list(st.uploads_dir.iterdir()) == []


def test_the_owner_passes_every_upload_route(tmp_path, monkeypatch):
    owners_on(tmp_path, monkeypatch, key=True)
    c, _ = make(tmp_path)
    for who in ({IDENTITY: OWNER, KEY_HEADER: "test-proxy-secret"},):
        for method, path in ROUTES:
            assert call(c, method, path, who).status_code != 403, (method, path)
    assert start_as_owner(c).status_code == 200


def start_as_owner(c):
    return c.post(BASE, params={"name": "clip.mp4", "size": 10}, headers={IDENTITY: OWNER, KEY_HEADER: "test-proxy-secret"})
