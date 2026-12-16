"""The Korean UI shows the item text stackshot serves in Korean: sala asks for it and renders what comes back, with no copy and no translation of its own.

stackshot's client API takes `locale=ko` (`en` is the default and the same bytes as before) on `/client/items?key=`, `/client/requests`, `/client/your-move` and
`/client/items/<n>`, and answers the stored Korean text, English where none is stored. sala asks in the language the owner saved (prefs `lang`).
Everything runs against a fake client API (fake_stackshot.py, answers by locale) or a stand-in fetch; no real board text, all names invented, and the Korean
words below are escapes so no Korean letters sit in this file.

Held here:
  - the reads: English asks with no `locale` (the call it always was), Korean asks `locale=ko`, on every read sala makes of the client API;
  - the caches: each language has its own answer (Korean never shows in the English page or the other way), the English one keeps its file, the Korean one is
    kept beside it, and a read stand-in written before `locale` existed still serves English;
  - the app: with Korean saved, the board's items and one item card carry what the API sent for `ko`; with English saved, the English; switching shows each."""

from __future__ import annotations

import asyncio
import json
import os

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import board as B
from sala_web import itempanel as IP
from sala_web import requestitems as RI
from sala_web import sessions as S
from sala_web import yourmove as YM
from sala_web.app import create_app
from sala_web.config import Settings

KO_SUBJECT = "\ub370\ubaa8 \ud56d\ubaa9 \ud55c\uad6d\uc5b4 \uc81c\ubaa9"       # the Korean the fake API sends for demo-a's subject
KO_TITLE = "\ub370\ubaa8 \ud56d\ubaa9 \uce74\ub4dc \uc81c\ubaa9"
EN_SUBJECT = "demo-a subject in English"
EN_TITLE = "demo-a card title in English"
URL = "http://127.0.0.1:1"
TOKEN = "demo-token"
NOW = 1792800000.0


# -- the reads ----------------------------------------------------------------
def queries(ss, path):
    return [r["query"] for r in ss.requests if r["path"] == path]


def test_english_reads_carry_no_locale_and_korean_reads_carry_locale_ko(tmp_path):
    ss = FakeStackshot(tmp_path / "cfg")
    try:
        ss.items["7"] = {"title": EN_TITLE}
        ss.by_locale[("/client/items", "en")] = ss.by_locale[("/client/items", "ko")] = {"items": []}
        B.fetch_items(ss.url, ss.token, "demo-a")
        B.fetch_items(ss.url, ss.token, "demo-a", "ko")
        RI.fetch_requests(ss.url, ss.token)
        RI.fetch_requests(ss.url, ss.token, 24, "ko")
        YM.fetch_your_move(ss.url, ss.token)
        YM.fetch_your_move(ss.url, ss.token, "ko")
        RI.fetch_item(ss.url, ss.token, 7)
        RI.fetch_item(ss.url, ss.token, 7, "ko")
        assert queries(ss, "/client/items") == [{"key": "demo-a"}, {"key": "demo-a", "locale": "ko"}]
        assert queries(ss, "/client/requests") == [{"done_hours": "24"}, {"done_hours": "24", "locale": "ko"}]
        assert queries(ss, "/client/your-move") == [{}, {"locale": "ko"}]
        assert queries(ss, "/client/items/7") == [{}, {"locale": "ko"}]
    finally:
        ss.close()


def test_the_language_words_are_two_and_anything_else_is_english():
    assert [B.norm_lang(x) for x in ("ko", "en", "", None, "KO", "fr")] == ["ko", "en", "en", "en", "en", "en"]
    assert B.locale_query("ko") == {"locale": "ko"} and B.locale_query("en") == {} and B.locale_query(None) == {}


# -- the caches: one answer per language --------------------------------------
def board_fetch(url, token, key, locale="en"):
    text = KO_SUBJECT if locale == "ko" else EN_SUBJECT
    return {"items": [{"shown": "demo#1", "subject": text, "needs": []}]}


def test_the_board_cache_keeps_each_language_apart_and_the_english_file_where_it_was(tmp_path):
    state = tmp_path / "state" / "board-items.json"
    cache = B.BoardCache(tmp_path / "t", tmp_path / "u", "https://web.example.test", state, fetch=board_fetch,
                         sources=lambda: [B.Source("", "https://web.example.test", lambda: (TOKEN, URL))])

    async def go():
        got = {}
        for lang in ("en", "ko", "en", "ko"):
            await cache.get(["demo-a"], lang)
            await cache._for(lang)._task
            got.setdefault(lang, (await cache.get(["demo-a"], lang))["sessions"]["demo-a"]["items"][0]["subject"])
        return got

    assert asyncio.run(go()) == {"en": EN_SUBJECT, "ko": KO_SUBJECT}
    assert json.loads(state.read_text())["sessions"]["demo-a"]["items"][0]["subject"] == EN_SUBJECT
    assert json.loads(state.with_name("board-items-ko.json").read_text())["sessions"]["demo-a"]["items"][0]["subject"] == KO_SUBJECT


def test_a_stand_in_fetch_without_locale_still_serves_english(tmp_path):
    calls = []

    def old(url, token, key):
        calls.append(key)
        return {"items": [{"shown": "demo#1", "subject": EN_SUBJECT, "needs": []}]}

    cache = B.BoardCache(tmp_path / "t", tmp_path / "u", "https://web.example.test", None, fetch=old,
                         sources=lambda: [B.Source("", "https://web.example.test", lambda: (TOKEN, URL))])

    async def go():
        await cache.get(["demo-a"])
        await cache._swr._task
        return (await cache.get(["demo-a"]))["sessions"]["demo-a"]["items"][0]["subject"]

    assert asyncio.run(go()) == EN_SUBJECT and calls == ["demo-a"]


def request_row(text_progress, title):
    return {"board": "demo", "number": 1, "shown": "demo#1", "url": "", "title": title, "requested_by": "Rowan", "asked_at": NOW - 3600, "mover": "build-agent",
            "state": "open", "done_at": None, "outcome": "", "progress": text_progress, "progress_at": NOW - 600, "message_id": "m-00000001", "from_request": True}


def make_cfg(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir(exist_ok=True)
    (cfg / "client.token").write_text(TOKEN + "\n")
    (cfg / "client.url").write_text(URL + "\n")
    return cfg / "client.token", cfg / "client.url"


def test_the_request_items_cache_serves_each_language_its_own_title_progress_and_outcome(tmp_path):
    asked = []

    def fetch(url, token, hours=24, locale="en"):
        asked.append(locale)
        ko = locale == "ko"
        return {"items": [request_row("\uc9c4\ud589" if ko else "running", KO_TITLE if ko else EN_TITLE)]}

    tok, url = make_cfg(tmp_path)
    cache = RI.RequestItemsCache(tok, url, tmp_path / "state" / "request-items.json", fetch=fetch, boards=lambda: {}, home_name="demo", read_item=None)

    async def go():
        out = {}
        for lang in ("en", "ko", "en", "ko"):
            cache.items(lang)
            await cache._for(lang)._task
            out.setdefault(lang, [(r["title"], r["progress"]) for r in cache.items(lang)])
        return out

    assert asyncio.run(go()) == {"en": [(EN_TITLE, "running")], "ko": [(KO_TITLE, "\uc9c4\ud589")]}
    assert asked == ["en", "ko"]                                       # one read each, then served from the cache of its language
    assert cache.items() == cache.items("en") and cache.items("ko") != cache.items("en")
    assert (tmp_path / "state" / "request-items.json").exists() and (tmp_path / "state" / "request-items-ko.json").exists()


def test_the_followed_items_title_is_read_in_the_ui_language(tmp_path):
    asked = []

    def read_item(url, token, n, locale="en"):
        asked.append(locale)
        return {"state": "your-move", "title": KO_TITLE if locale == "ko" else EN_TITLE}

    def fetch(url, token, hours=24, locale="en"):
        return {"items": []}

    tok, url = make_cfg(tmp_path)
    cache = RI.RequestItemsCache(tok, url, None, fetch=fetch, boards=lambda: {}, home_name="demo", read_item=read_item)
    cache.watch(["create:demo#5"])

    async def go():
        cache.items("ko")
        await cache._for("ko")._task
        return cache.items("ko")

    rows = asyncio.run(go())
    assert [r["title"] for r in rows] == [KO_TITLE] and asked == ["ko"]


def test_the_your_move_cache_serves_each_language_its_own_subject(tmp_path):
    def fetch(url, token, locale="en"):
        return {"items": [{"shown": "demo#2", "subject": KO_SUBJECT if locale == "ko" else EN_SUBJECT, "url": "", "ask": "", "updated": NOW}]}

    tok, url = make_cfg(tmp_path)
    cache = YM.YourMoveCache(tok, url, tmp_path / "state" / "your-move.json", fetch=fetch, boards=lambda: {}, home_name="demo")

    async def go():
        out = {}
        for lang in ("en", "ko"):
            cache.items(lang)
            await cache._for(lang)._task
            out[lang] = [r["title"] if "title" in r else r["subject"] for r in cache.items(lang)]
        return out

    assert asyncio.run(go()) == {"en": [EN_SUBJECT], "ko": [KO_SUBJECT]}
    assert [r["subject"] for r in cache.watched()] == [EN_SUBJECT]       # the notifier's list is the English one, so its digests do not change with the page's language


# -- the app ------------------------------------------------------------------
@pytest.fixture
def world(tmp_path, monkeypatch):
    ss = FakeStackshot(tmp_path / "stackshot-cfg")
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    pid = os.getpid()
    (claude / "sessions" / "0.json").write_text(json.dumps(
        {"pid": pid, "sessionId": "00000000-0000-4000-8000-000000000000", "name": "demo-a", "cwd": "/x", "status": "idle", "tmux": "x:@0.%0", "procStart": S.proc_start(pid)}))
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    app = create_app(Settings(claude_dir=claude, state_dir=tmp_path / "state", stackshot_token=ss.token_file, stackshot_url=ss.url_file, stackshot_web="https://web.example.test",
                              admin_key=tmp_path / "none-key", roles_cmd=["false"], sala_models=tmp_path / "none.tsv"))
    list_row = {"shown": "demo#7", "needs": [], "held": False}
    ss.by_locale[("/client/items", "en")] = {"items": [{**list_row, "subject": EN_SUBJECT}]}
    ss.by_locale[("/client/items", "ko")] = {"items": [{**list_row, "subject": KO_SUBJECT}]}
    ss.items["7"] = {"title": EN_TITLE}
    ss.by_locale[("/client/items/7", "ko")] = {"title": KO_TITLE}
    try:
        with TestClient(app) as c:
            yield {"c": c, "ss": ss, "state": tmp_path / "state"}
    finally:
        ss.close()


def save_lang(w, lang):
    w["state"].mkdir(parents=True, exist_ok=True)
    (w["state"] / "prefs.json").write_text(json.dumps({"lang": lang}))


def board_subject(c):
    for _ in range(250):
        got = c.get("/api/board-items").json()
        if not got.get("refreshing") and not got.get("pending"):
            return got["sessions"]["demo-a"]["items"][0]["subject"]
        asyncio.run(asyncio.sleep(0.02))
    raise AssertionError("the refresh never landed")


def test_the_board_items_follow_the_saved_language(world):
    c = world["c"]
    save_lang(world, "ko")
    assert board_subject(c) == KO_SUBJECT
    save_lang(world, "en")
    assert board_subject(c) == EN_SUBJECT
    save_lang(world, "ko")
    assert board_subject(c) == KO_SUBJECT                                # back: the Korean answer is its own, not the English one
    assert [q.get("locale") for q in queries(world["ss"], "/client/items")] == ["ko", None]   # two rounds only, one per language


def test_the_item_card_follows_the_saved_language(world):
    c = world["c"]
    save_lang(world, "ko")
    assert c.get("/api/v3/item/7").json()["title"] == KO_TITLE
    save_lang(world, "en")
    assert c.get("/api/v3/item/7").json()["title"] == EN_TITLE
    save_lang(world, "ko")
    assert c.get("/api/v3/item/7").json()["title"] == KO_TITLE           # inside the read window, from each language's own copy
    assert [q.get("locale") for q in queries(world["ss"], "/client/items/7")] == ["ko", None]


def test_the_item_reader_keeps_a_copy_per_language(tmp_path):
    ss = FakeStackshot(tmp_path / "cfg")
    try:
        ss.items["7"] = {"title": EN_TITLE}
        ss.by_locale[("/client/items/7", "ko")] = {"title": KO_TITLE}
        reader = IP.ItemReader(ss.token_file, ss.url_file)
        assert reader.read("7")[1]["title"] == EN_TITLE
        assert reader.read("7", lang="ko")[1]["title"] == KO_TITLE
        assert reader.read("7")[1]["title"] == EN_TITLE and reader.read("7", lang="ko")[1]["title"] == KO_TITLE
        assert len(queries(ss, "/client/items/7")) == 2
    finally:
        ss.close()
