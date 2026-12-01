"""The Harness page, server side (harness.py, GET /api/harness): the rules sessions follow and the harness that enforces each, read from one
JSON file another program writes (docs/harness-catalog.md). The sample file is tests/fixtures/harness-catalog-sample.json; the others are written
to a temporary folder.

What a wrong answer costs: a missing or broken file turning the page into a 500 instead of a plain empty state, a row with no harness or rule
drawn as a blank card, a lead the loader made up when the file gave none, an unknown strength rewritten to a known one (the page must show what
the file says), a key the generator adds later breaking the loader, the file being written or cached, or the path setting ignored.
"""

from __future__ import annotations

import json
from pathlib import Path

from starlette.testclient import TestClient

from sala_web import harness as H
from sala_web.app import create_app
from sala_web.config import Settings

SAMPLE = Path(__file__).parent / "fixtures" / "harness-catalog-sample.json"
KEYS = {"harness", "rule", "rule_ko", "kind", "is_code", "lead", "where", "strength", "virtues",
        "last_fired", "misfire_count", "owner", "enforced_by", "link_evidence"}
ABSENT = {"last_fired": None, "misfire_count": None, "owner": None, "enforced_by": [], "link_evidence": {}}   # a row that carries none of the details fields


def write(tmp_path: Path, data) -> Path:
    p = tmp_path / "catalog.json"
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return p


def client(tmp_path: Path, path: Path | str) -> TestClient:
    s = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "st", harness_catalog=str(path))
    return TestClient(create_app(s))


def test_the_sample_loads_with_every_column_and_a_null_lead_stays_none():
    d = H.load(SAMPLE)
    assert d["ok"] is True and d["skipped"] == 0 and d["generated_at"] == "2026-11-30T08:30:00Z" and d["path"] == str(SAMPLE)
    assert len(d["rows"]) == 8 and set(d["rows"][0]) == KEYS   # the other keys are not carried
    by = {r["harness"]: r for r in d["rows"]}
    assert by["reply-check.py"]["lead"] == "infra-lead" and by["reply-check.py"]["strength"] == "block"
    assert by["RULES.md:32"]["lead"] is None and by["RULES.md:32"]["strength"] == "text-only"
    assert [by[k]["kind"] for k in ("reply-check.py", "write-up-check", "rules-sweep", "board-audit", "RULES.md:32", "rules skill")] == [
        "hook", "mod", "job", "server-check", "rulebook", "skill"]
    assert [r["is_code"] for r in d["rows"]] == [True, True, True, True, True, False, False, False]
    assert by["reply-check.py"]["virtues"] == {"strength": "stops the step", "token": "0", "speed": "~20 ms per turn", "compute": "0",
                                                       "availability": "every session", "coherence": "agrees with 2 others"}
    assert by["RULES.md:32"]["virtues"] == dict.fromkeys(H.VIRTUES, "")      # no virtues object in the file: blanks, no error
    assert [r["harness"] for r in d["rows"]][:2] == ["reply-check.py", "test-routing-guard.py"]   # the file's order is kept


def test_a_missing_file_is_an_empty_state_with_the_path_and_no_exception(tmp_path):
    p = tmp_path / "nope" / "catalog.json"
    d = H.load(p)
    assert d == {"ok": False, "path": str(p), "generated_at": None, "rows": [], "skipped": 0, "reason": "no catalog file yet"}


def test_bad_json_and_the_wrong_shape_give_a_reason_not_an_error(tmp_path):
    assert H.load(write(tmp_path, "{not json"))["reason"] == "the catalog file is not valid JSON"
    (tmp_path / "bin.json").write_bytes(b"\xff\xfe\x00")
    assert H.load(tmp_path / "bin.json")["ok"] is False   # not UTF-8
    for data in ([], "text", {"rows": "x"}, {"generated_at": "t"}, None):
        d = H.load(write(tmp_path, json.dumps(data)))
        assert d["ok"] is False and d["rows"] == [] and d["reason"] == "the catalog file has no list of rows", data


def test_an_absurdly_deeply_nested_file_is_unreadable_not_a_crash(tmp_path):
    p = write(tmp_path, "[" * 100000)
    d = H.load(p)
    assert d["ok"] is False and d["rows"] == [] and d["reason"] == "the catalog file is not valid JSON"
    assert client(tmp_path, p).get("/api/harness").json()["ok"] is False


def test_a_directory_or_a_file_too_big_is_unreadable_not_an_error(tmp_path, monkeypatch):
    assert H.load(tmp_path)["ok"] is False                       # a folder is not a file
    p = write(tmp_path, {"rows": []})
    monkeypatch.setattr(H, "MAX_BYTES", 5)
    assert H.load(p)["reason"] == "the catalog file is too big to be one"


def test_rows_without_a_harness_or_a_rule_are_dropped_and_counted_and_unknown_values_are_shown_as_given(tmp_path):
    p = write(tmp_path, {"generated_at": "2026-01-01T00:00:00Z", "future": 1, "rows": [
        {"harness": "a", "rule": "r1", "kind": "code", "lead": "x-lead", "where": "w", "strength": "block"},
        {"harness": "", "rule": "no harness"},
        {"harness": "b"},
        {"harness": "c", "rule": "   "},
        "not a row", 7, None, {"harness": 5, "rule": "number harness"},
        {"harness": "d", "rule": "odd values", "kind": "script", "strength": "sometimes", "lead": "", "extra": [1], "is_code": "yes",
         "virtues": {"token": 12, "speed": True, "compute": ["x"], "coherence": " ok ", "unknown": "z"}},
        {"harness": "e", "rule": "bare"},
    ]})
    d = H.load(p)
    assert d["ok"] and d["skipped"] == 7 and [r["harness"] for r in d["rows"]] == ["a", "d", "e"]
    odd = d["rows"][1]
    assert odd["kind"] == "script" and odd["strength"] == "sometimes" and odd["lead"] is None     # kept as given; an empty lead is none
    assert odd["is_code"] is None and odd["virtues"] == {"strength": "", "token": "12", "speed": "", "compute": "", "availability": "", "coherence": "ok"}
    assert d["rows"][2] == {"harness": "e", "rule": "bare", "rule_ko": None, "kind": "", "is_code": None, "lead": None, "where": "", "strength": "", "virtues": dict.fromkeys(H.VIRTUES, ""), **ABSENT}


def test_a_long_value_is_cut_and_a_huge_list_is_capped_and_counted(tmp_path, monkeypatch):
    d = H.load(write(tmp_path, {"rows": [{"harness": "h" * 5000, "rule": "r"}]}))
    assert len(d["rows"][0]["harness"]) == H.LIMIT
    monkeypatch.setattr(H, "MAX_ROWS", 3)
    d = H.load(write(tmp_path, {"rows": [{"harness": str(i), "rule": "r"} for i in range(5)]}))
    assert len(d["rows"]) == 3 and d["skipped"] == 2


def test_the_path_is_the_setting_else_the_default_under_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert H.default_path("") == tmp_path / ".local" / "share" / "sala" / "harness-catalog.json"
    assert H.default_path("~/x.json") == tmp_path / "x.json" and H.default_path("/a/b.json") == Path("/a/b.json")
    monkeypatch.setenv("SALA_HARNESS_CATALOG", "/from/env.json")
    assert Settings().harness_catalog == "/from/env.json"


def test_the_endpoint_answers_the_sample_with_no_store_and_only_reads(tmp_path):
    before = SAMPLE.read_bytes()
    c = client(tmp_path, SAMPLE)
    r = c.get("/api/harness")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["ok"] and len(d["rows"]) == 8 and d["generated_at"] == "2026-11-30T08:30:00Z" and "reason" not in d
    assert c.post("/api/harness").status_code in (404, 405)
    assert SAMPLE.read_bytes() == before


def test_the_endpoint_parses_the_file_again_on_each_request(tmp_path):
    p = write(tmp_path, {"generated_at": "t1", "rows": [{"harness": "a", "rule": "r"}]})
    c = client(tmp_path, p)
    assert [r["harness"] for r in c.get("/api/harness").json()["rows"]] == ["a"]
    write(tmp_path, {"generated_at": "t2", "rows": [{"harness": "b", "rule": "r"}, {"harness": "c", "rule": "r"}]})
    d = c.get("/api/harness").json()
    assert d["generated_at"] == "t2" and [r["harness"] for r in d["rows"]] == ["b", "c"]


def test_the_endpoint_never_answers_an_error_for_a_missing_or_broken_file(tmp_path):
    gone = tmp_path / "gone.json"
    r = client(tmp_path, gone).get("/api/harness")
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["path"] == str(gone) and r.json()["reason"] == "no catalog file yet"
    r = client(tmp_path, write(tmp_path, "{bad")).get("/api/harness")
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["rows"] == []


def test_the_page_is_served_at_its_own_address_and_the_sidebar_entry_is_in_it(tmp_path):
    c = client(tmp_path, SAMPLE)
    for path in ("/harness", "/v3/harness"):
        r = c.get(path)
        assert r.status_code == 200 and 'id="harness-pane"' in r.text and 'id="side-harness"' in r.text, path


def big_catalog(n: int = 340) -> dict:
    """A generated file the size of a real one: the newer optional keys (id, line, owner, enforced_by, fires_as, costly, event, matcher, changed)
    on some rows, an empty virtues object on every row, a version at the top."""
    kinds = [("rulebook", False, "text-only"), ("job", True, "report"), ("hook", True, "block"), ("hook", True, "notify")]
    rows = []
    for i in range(n):
        kind, code, strength = kinds[i % 4]
        row = {"id": f"{kind}-{i}", "harness": f"item-{i}", "rule": f"Rule number {i}.", "kind": kind, "is_code": code, "lead": None,
               "where": f"place/{i}", "strength": strength, "virtues": {}}
        if i % 3 == 0:
            row.update({"line": i, "owner": "someone", "enforced_by": [f"hook-{i + 1}", f"job-{i + 2}"], "fires_as": "^foo|bar$", "costly": bool(i % 2),
                        "event": "Stop", "matcher": "Bash", "changed": "2026-11-28"})
        rows.append(row)
    return {"version": 2, "generated_at": "2026-11-30T09:00:00Z", "rows": rows}


def test_a_file_of_300_rows_with_the_newer_optional_keys_loads_whole_and_ignores_the_keys_it_does_not_show(tmp_path):
    d = client(tmp_path, write(tmp_path, big_catalog())).get("/api/harness").json()
    assert d["ok"] and len(d["rows"]) == 340 and d["skipped"] == 0
    assert all(set(r) == KEYS for r in d["rows"])
    assert [bool(r["owner"]) for r in d["rows"]] == [i % 3 == 0 for i in range(340)]
    assert all(r["lead"] is None and set(r["virtues"].values()) == {""} and len(r["virtues"]) == 6 for r in d["rows"])





def test_the_details_fields_pass_through_and_a_zero_count_stays_zero():
    by = {r["harness"]: r for r in H.load(SAMPLE)["rows"]}
    first = by["reply-check.py"]
    assert {k: first[k] for k in ABSENT} == {
        "last_fired": "2026-11-29T21:39:39+09:00", "misfire_count": 2, "owner": "rules-team",
        "enforced_by": ["hook-reply-check", "hook-reply-check-stop"],
        "link_evidence": {"hook-reply-check": "named: reply-check.py", "hook-reply-check-stop": "note: the Stop entry of reply-check.py"}}
    second = by["test-routing-guard.py"]
    assert second["last_fired"] is None and second["misfire_count"] == 0 and second["owner"] == "projects/tools"


def test_a_row_without_the_details_fields_gets_empty_values_not_missing_keys():
    by = {r["harness"]: r for r in H.load(SAMPLE)["rows"]}
    assert {k: by["RULES.md:32"][k] for k in ABSENT} == ABSENT


def test_a_details_field_of_the_wrong_shape_is_empty_never_an_error(tmp_path):
    row = {"harness": "h", "rule": "r", "last_fired": 12, "misfire_count": -1, "owner": ["x"], "enforced_by": "hook-a",
           "link_evidence": ["hook-a"]}
    bad = {"harness": "g", "rule": "r", "misfire_count": True, "last_fired": "", "owner": "  ",
           "enforced_by": ["ok", 3, None, "", {"a": 1}], "link_evidence": {"ok": "why", "no": 5, "blank": " "}}
    d = H.load(write(tmp_path, {"rows": [row, bad]}))
    assert d["ok"] and d["skipped"] == 0
    r, g = d["rows"]
    assert r["last_fired"] == "12" and {k: r[k] for k in ("misfire_count", "owner", "enforced_by", "link_evidence")} == {
        "misfire_count": None, "owner": None, "enforced_by": [], "link_evidence": {}}
    assert {k: g[k] for k in ABSENT} == {"last_fired": None, "misfire_count": None, "owner": None,
                                         "enforced_by": ["ok", "3"], "link_evidence": {"ok": "why", "no": "5"}}


def test_the_details_lists_are_capped_and_their_values_cut(tmp_path):
    row = {"harness": "h", "rule": "r", "enforced_by": [f"id-{i}" for i in range(H.MAX_LIST + 20)],
           "link_evidence": {f"id-{i}": "x" * (H.LIMIT + 50) for i in range(H.MAX_LIST + 20)}}
    r = H.load(write(tmp_path, {"rows": [row]}))["rows"][0]
    assert len(r["enforced_by"]) == H.MAX_LIST and len(r["link_evidence"]) == H.MAX_LIST
    assert {len(v) for v in r["link_evidence"].values()} == {H.LIMIT}


KO_RULE = ("\uba54\ubaa8\ub294 \uc9e7\uac8c \uc4f0\uace0 \ub0a0\uc9dc\ub97c \ubd99\uc774\uba70, \uc624\ub798\ub418\uc5b4 \ub354\ub294 \uc4f0\uc774\uc9c0 \uc54a\ub294 \uae30\ub85d\uc740 "
           "\uaddc\uce59 \ub2f4\ub2f9\uc790\uac00 \uc815\ub9ac\ud55c \ub4a4\uc5d0 \uc9c0\uc6c1\ub2c8\ub2e4.")


def test_rule_ko_is_passed_through_as_text_and_a_missing_or_empty_one_is_none(tmp_path):
    by = {r["harness"]: r for r in H.load(SAMPLE)["rows"]}
    assert by["RULES.md:72"]["rule_ko"] == KO_RULE
    assert by["RULES.md:32"]["rule_ko"] is None and by["reply-check.py"]["rule_ko"] is None     # null in the file; a code row has no key
    p = write(tmp_path, {"rows": [{"harness": "a", "rule": "r", "rule_ko": "  x  "}, {"harness": "b", "rule": "r", "rule_ko": ""}, {"harness": "c", "rule": "r", "rule_ko": []}]})
    assert [r["rule_ko"] for r in H.load(p)["rows"]] == ["x", None, None]
