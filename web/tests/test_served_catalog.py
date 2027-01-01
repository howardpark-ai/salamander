"""A Claude Code binary with no readable alias table (CLI 2.1.356 and later) is answered
from the CLI's cached model catalog.

What a wrong answer costs: a pane started on a bare alias such as "opus" reads "version unknown",
or shows the version an older catalog named. Every file is made in tmp_path, which pytest removes."""

from __future__ import annotations

import json

from sala_web import sessions as S


def cached(folder, name: str, at: int, opus: str) -> None:
    targets = {"opus": {"default": opus}, "broken": {}, "odd": "x"}
    served = {"fetchedAt": at, "catalog": {"config": {"provider_alias_targets": targets}}}
    (folder / name).write_text(json.dumps(served))


def test_a_binary_with_no_table_is_answered_by_the_most_recently_fetched_catalog(tmp_path):
    exe = tmp_path / "9.9.9"
    exe.write_bytes(b"a program that holds no alias table")
    folder = tmp_path / "model-catalog"
    cache = S.CatalogCache(served=folder)
    assert cache.for_exe(str(exe)) == {}, "no cache folder: nothing to say"
    folder.mkdir()
    cached(folder, "account-a-cc.json", 100, "claude-opus-5-1")
    cached(folder, "account-b-cc.json", 200, "claude-opus-5-5")
    (folder / "account-c-cc.json").write_text("not json")
    (folder / "account-d-cc.json").write_text(json.dumps({"fetchedAt": 900, "catalog": {}}))
    assert cache.for_exe(str(exe)) == {"aliases": {"opus": "claude-opus-5-5"}, "latest": {}, "binary": "9.9.9"}
    cached(folder, "account-a-cc.json", 300, "claude-opus-6-1")   # the CLI refreshes its cache while the server runs
    assert cache.for_exe(str(exe))["aliases"] == {"opus": "claude-opus-6-1"}


def test_the_table_in_the_binary_comes_before_the_cached_catalog(tmp_path):
    exe = tmp_path / "2.1.299"
    exe.write_bytes(b'\x00aliases:{opus:{default:"claude-opus-5-5"}},latest_per_family:{opus:"claude-opus-5-5"}\x00')
    cached(tmp_path, "account-a-cc.json", 100, "claude-opus-6-1")
    assert S.CatalogCache(served=tmp_path).for_exe(str(exe))["aliases"] == {"opus": "claude-opus-5-5"}


def test_the_catalog_is_found_under_a_second_logins_directory_too(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    second.mkdir()
    cached(second, "account-a-cc.json", 100, "claude-opus-5-5")
    monkeypatch.setattr(S, "CATALOG_CACHE_DIRS", (first, second))
    exe = tmp_path / "9.9.9"
    exe.write_bytes(b"a program that holds no alias table")
    assert S.CatalogCache().for_exe(str(exe))["aliases"] == {"opus": "claude-opus-5-5"}
