"""The chat session's own thread shows a tap on a ready row as the owner's short bubble, never as the page's instruction (no browser, no pane).

The page's chat layer (static/chatlayer.js) reads GET /api/chat/thread (also with replies=1, and ?entry=<pos> behind a Search result), and a tap is a human turn.
Held here, for a store with a tap in the current shape, one in the older Korean shape and one that names a board item:

- the newest page, a page before, after and around a line, with and without replies=1: every user text is `↩ <ref> <line>` and none holds the tag, the two English
  sentences, the old Korean question or Hangul; the flag `tap` is set on that block, a message that only mentions the tag is as typed;
- `?entry=<pos>` (the message a Search result names): the same short text;
- the file on disk still holds the turn.

All names are invented."""

from __future__ import annotations

import shutil

import pytest

from conftest import NAME, transcript_file
from sala_web import outbox as OB
from sala_web import search as SR
from test_chat_ready_tap_view import HINT, LINE, OLD_TURN, TURN
from test_chat_thread import OWNER, get, write
from test_chatturns import assistant, human

HOME_TURN = f"[ready-tap] 09:05 KST ready · demo#2386 · {LINE}\n{HINT}"
LEAK = ("[ready-tap]", "The owner tapped", OB.READY_ASK_OLD, OB.READY_WORD_OLD)
SHORT = {f"↩ {LINE}", f"↩ demo#2386 {LINE}"}
MENTION = "please look at the [ready-tap] marker"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def hangul(text: str) -> bool:
    return any(0x1100 <= ord(c) <= 0x11FF or 0x3130 <= ord(c) <= 0x318F or 0xAC00 <= ord(c) <= 0xD7AF for c in text)


def store() -> list[dict]:
    return [human("a first question", 1), assistant("A first answer.", 2),
            human(TURN, 3), assistant("Here is what changed.", 4),
            human(OLD_TURN, 5), assistant("And again.", 6),
            human(HOME_TURN, 7), assistant("Once more.", 8),
            human(MENTION, 9), assistant("Looked.", 10)]


def users(doc: dict) -> list[str]:
    return [b["text"] for m in doc["messages"] if m["role"] == "user" for b in m["blocks"] if b.get("kind") == "text"]


def clean(texts: list[str], where: str) -> None:
    for t in texts:
        if t != MENTION:
            assert not any(x in t for x in LEAK) and not hangul(t), (where, t)


@pytest.fixture
def chat(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    write(transcript_file(served), store())
    return served["url"] + "/api/chat/thread"


@pytest.mark.parametrize("rest", ["", "&replies=1"])
def test_every_page_of_the_thread_shows_the_short_bubble(chat, rest):
    for query in ("?n=500", "?after=0&n=500", "?around=0&n=500"):
        doc = get(chat + query + rest)[2]
        got = users(doc)
        assert got == ["a first question", f"↩ {LINE}", f"↩ {LINE}", f"↩ demo#2386 {LINE}", MENTION], (query, got)
        clean(got, query)
        flags = [b.get("tap") for m in doc["messages"] if m["role"] == "user" for b in m["blocks"] if b.get("kind") == "text"]
        assert flags == [None, True, True, True, None], (query, flags)
    first = get(chat + "?n=500" + rest)[2]
    clean(users(get(f"{chat}?before={first['offset']}&n=500{rest}")[2]), "before")


def test_the_entry_a_search_result_names_shows_the_short_bubble(chat, served):
    p = SR.Params(words=SR.parse_words("cache"), since=0.0, until=4e9)
    hits = SR.run(p, served["settings"].claude_dir / "projects", served["settings"].claude_dir / "no-registry.json", {})["results"]
    hits = [h for h in hits if "↩" in h["snippet"][0][0]]
    assert len(hits) == 3, hits
    seen = []
    for h in hits:
        for rest in ("", "&replies=1"):
            doc = get(f"{chat}?entry={h['pos']}{rest}")[2]
            assert doc["entry"] is True and len(doc["messages"]) == 1
            got = users(doc)
            seen += got
            assert got and all(t in SHORT for t in got), got
            clean(got, "entry")
    assert set(seen) == SHORT


def test_the_file_keeps_the_turn(chat, served):
    get(chat + "?replies=1")
    raw = transcript_file(served).read_text()
    assert "[ready-tap] 09:05 KST" in raw and "The owner tapped this ready row" in raw and OB.READY_HINT_OLD in raw
