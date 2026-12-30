"""Notifications (notify.py, webpush.py, routes_push.py): what is pushed, what is not, and what a push carries.

Every send here goes over HTTP to a push service of this file's own on 127.0.0.1, which keeps what it receives; a message is read by
decrypting it with the keys of the made-up browser it was sent to. No real push service is ever named but in a subscription that is only saved.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import signal
import stat
import subprocess
import threading
from datetime import UTC, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import quote
from zoneinfo import ZoneInfo

import jwt
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from starlette.testclient import TestClient

from sala_web import chatcausal as CC
from sala_web import chatstore as CS
from sala_web import chatsuperseded as SUP
from sala_web import chatthread as TH
from sala_web import chatturns as CT
from sala_web import chatunread as CU
from sala_web import itempanel as IP
from sala_web import itemref as IR
from sala_web import notify as NF
from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web import webpush as WP
from sala_web import yourmove as YM
from sala_web.app import STATIC, create_app
from sala_web.config import Settings

SID = "11111111-2222-3333-4444-555555555555"
CWD = "/srv/demo/work"
NAME = "pier-main"
THREAD_PAST = NF.THREAD_WAIT_S + 10     # longer than the notifier waits for the chat thread to show a reply
ZONE = ZoneInfo("Asia/Dubai")     # SALA_TZ, set by conftest.py


def at(hour: int, minute: int = 0, day: int = 14) -> float:
    return datetime(2026, 10, day, hour, minute, tzinfo=ZONE).timestamp()


# ── the push service and the browser ─────────────────────────────────────────
class PushService:
    def __init__(self):
        got, self.status = [], 201
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                got.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(service.status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.got = got
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Browser:
    def __init__(self, url: str, lang: str = "en"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        self.sub = {"endpoint": url, "p256dh": WP.b64u(WP.public_bytes(self.key.public_key())), "auth": WP.b64u(self.auth), "lang": lang}

    def read(self, body: bytes) -> dict:
        salt, size, n = body[:16], body[16:20], body[20]
        sender, sealed = body[21:21 + n], body[21 + n:]
        assert int.from_bytes(size, "big") == 4096
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))

        def kdf(salt, ikm, info, length):
            return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)

        ikm = kdf(self.auth, shared, b"WebPush: info\x00" + WP.public_bytes(self.key.public_key()) + sender, 32)
        plain = AESGCM(kdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)).decrypt(kdf(salt, ikm, b"Content-Encoding: nonce\x00", 12), sealed, None)
        assert plain.endswith(b"\x02")
        return json.loads(plain[:-1])


# ── one sala with one live session ───────────────────────────────────────────
class Rig:
    def __init__(self, tmp_path, monkeypatch, service):
        claude = tmp_path / "claude"
        (claude / "sessions").mkdir(parents=True)
        project = claude / "projects" / TR.project_slug(CWD)
        project.mkdir(parents=True)
        self.transcript = project / f"{SID}.jsonl"
        self.registry = claude / "sessions" / f"{os.getpid()}.json"
        self.settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                 tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
        self.config = tmp_path / "config"
        self.replyclass = tmp_path / "xdg" / "salamander" / "replyclass"
        monkeypatch.setenv("SALA_CONFIG", str(self.config))
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
        monkeypatch.setattr(S, "live_tmux_names", lambda: {})
        self.config.write_text("")
        self.service = service
        self.clock = at(12)
        monkeypatch.setattr(TH, "_now", lambda: self.clock)     # the chat thread's wait for the Stop hooks runs on the same clock
        self.lines: list[dict] = []
        self.n = 0
        self.store = WP.Store(self.settings.state_dir)
        self.presence = NF.Presence(clock=lambda: self.clock)
        self.notifier = NF.Notifier(self.settings, self.store, self.presence, now=lambda: self.clock, grace=0)
        self.browser = Browser(f"http://127.0.0.1:{service.server.server_port}/send/secret-endpoint-token")
        self.register()
        self.session("idle")

    def register(self, name=NAME, conversation=SID):
        """sala's registry row of the session; its id is the name here, so tags and store files read by name."""
        self.settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
        (self.settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {NAME: {
            "id": NAME, "name": name, "pane": NAME, "aliases": [], "state": "live",
            "transcripts": [{"id": conversation}]}}}))

    def subscribe(self):
        self.store.add(self.browser.sub)
        self.notifier.tick([])       # the first tick: what is there now is not news

    def set(self, **settings):
        self.config.write_text("".join(f"SALA_PUSH_{k.upper()}={v}\n" for k, v in settings.items()))

    def session(self, status: str):
        pid = os.getpid()
        self.registry.write_text(json.dumps({"pid": pid, "sessionId": SID, "name": NAME, "cwd": CWD, "status": status,
                                             "tmux": "x:@0.%0", "procStart": S.proc_start(pid)}))

    def _line(self, d: dict) -> str:
        self.n += 1
        d = {"uuid": f"u-{self.n}", "timestamp": datetime.fromtimestamp(self.clock, timezone.utc).isoformat().replace("+00:00", "Z"), **d}
        self.lines.append(d)
        self.transcript.write_text("".join(json.dumps(x) + "\n" for x in self.lines))
        os.utime(self.transcript, (self.clock, self.clock))
        return d["uuid"]

    def typed(self, text="what is left to do?"):
        return self._line({"type": "user", "origin": {"kind": "human"}, "promptSource": "typed", "message": {"role": "user", "content": text}})

    def delivered(self, text):
        return self._line({"type": "user", "isMeta": True, "origin": {"kind": "peer"}, "message": {"role": "user", "content": [{"type": "text", "text": text}]}})

    def reply(self, text, stop="end_turn"):
        return self._line({"type": "assistant", "message": {"role": "assistant", "model": "claude-opus-5-5", "stop_reason": stop,
                                                            "content": [{"type": "text", "text": text}]}})

    def call(self, tool: str, given: dict):
        return self._line({"type": "assistant", "message": {"role": "assistant", "model": "claude-opus-5-5", "stop_reason": "tool_use",
                                                            "content": [{"type": "tool_use", "id": f"t-{self.n}", "name": tool, "input": given}]}})

    def answer_given(self, asked: dict, answer: str):
        result = {"questions": asked["questions"], "answers": {asked["questions"][0]["question"]: answer}}
        return self._line({"type": "user", "toolUseResult": result,
                           "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t-1", "content": answer}]}})

    def hooks_passed(self):
        self._line({"type": "system", "subtype": "stop_hook_summary"})

    def refused(self):
        self._line({"type": "user", "isMeta": True, "message": {"role": "user", "content": "Stop hook feedback:\nsay it again"}})

    def record(self, klass: str):
        self.replyclass.mkdir(parents=True, exist_ok=True)
        with (self.replyclass / f"{SID}.jsonl").open("a") as f:
            f.write(json.dumps({"v": 1, "session": SID, "at": int(self.clock) + 1, "background": int(klass == "pre-answer"), "class": klass}) + "\n")

    def tick(self, items=(), later: float = 1.0, boards=("",)) -> list[dict]:
        """One tick `later` seconds on; the messages it pushed, decrypted."""
        self.clock += later
        before = len(self.service.got)
        self.notifier.tick(None if items is None else list(items), boards)
        return [self.browser.read(body) for _, _, body in self.service.got[before:]]

    def answered(self, text="[answer] Two things are left.", question="what is left to do?") -> list[dict]:
        self.typed(question)
        self.reply(text)
        return self.tick()


@pytest.fixture(autouse=True)
def _writer_sends_every_reply(monkeypatch, before_the_switch):
    """These tests are about what the view, the count and the push do with a stored reply addressed to the owner, including one of a turn he did not start. The Stop hook now
    stores no such reply for him (chatstore.delivers_to_chat), so the writer is set to send every reply, and the view's own rules are held as before."""
    monkeypatch.setattr(CS, "delivers_to_chat", lambda origin, text: True)


@pytest.fixture
def service():
    s = PushService()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def rig(tmp_path, monkeypatch, service):
    CU._KEPT.clear()      # a store file of a test before may have this test's folder name and a freed inode number
    CU._BAD.clear()
    r = Rig(tmp_path, monkeypatch, service)
    r.subscribe()
    return r


def item(n: int, subject: str = "Sign the form") -> dict:
    return {"id": f"pier#{n}", "subject": subject, "url": f"https://board.example.test/pier/{n}"}


# ── the encryption and the request ───────────────────────────────────────────
def test_encryption_reproduces_the_example_of_rfc_8291():
    sender = ec.derive_private_key(int.from_bytes(WP.unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    body = WP.encrypt(b"When I grow up, I want to be a watermelon",
                      WP.unb64u("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"),
                      WP.unb64u("BTBZMqHH6r4Tts7J_aSIgg"), sender=sender, salt=WP.unb64u("DGv6ra1nlYgDCS1FRnbzlw"))
    assert WP.b64u(body) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
                                    "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
                                    "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_a_send_is_signed_with_the_server_key_for_the_service_it_goes_to(rig):
    assert len(rig.answered()) == 1
    path, headers, _ = rig.service.got[-1]
    assert path == "/send/secret-endpoint-token" and headers["Content-Encoding"] == "aes128gcm" and int({k.lower(): v for k, v in headers.items()}["ttl"]) > 0
    token, key = (part.split("=", 1)[1] for part in headers["Authorization"].removeprefix("vapid ").split(", "))
    assert key == rig.store.public_key()
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), WP.unb64u(key))
    claims = jwt.decode(token, public, algorithms=["ES256"], audience=f"http://127.0.0.1:{rig.service.server.server_port}")
    assert claims["sub"].startswith("mailto:")


def test_the_key_the_subscriptions_and_the_state_are_mode_600(rig):
    rig.answered()
    for name in (WP.KEY_FILE, WP.SUBS_FILE, NF.STATE_FILE):
        assert stat.S_IMODE((rig.settings.state_dir / name).stat().st_mode) == 0o600, name


# ── the three events ─────────────────────────────────────────────────────────
def test_a_new_your_move_item_is_pushed_once_and_each_item_has_its_own_tag(rig):
    got = rig.tick([item(1)])
    assert got == [{"title": "Your move", "body": "Sign the form", "tag": "sala-item:pier#1", "url": "https://board.example.test/pier/1", "board": "pier", "item": "1"}]
    assert rig.tick([item(1)]) == []
    assert [m["tag"] for m in rig.tick([item(1), item(2, "Pay the fee")])] == ["sala-item:pier#2"]


@pytest.mark.parametrize("row, board, item_id", [
    ({"id": "board-a#7"}, "board-a", "7"),
    ({"id": "board-b#s12"}, "board-b", "s12"),
    ({"id": "9", "board": "board-c"}, "board-c", "9"),
])
def test_a_your_move_notice_names_the_board_and_the_item_whatever_host_its_url_has(rig, row, board, item_id):
    got = rig.tick([{"subject": "Sign the form", "url": "https://other.example.test/", **row}])
    assert [(m["board"], m["item"], m["url"]) for m in got] == [(board, item_id, "https://other.example.test/")]


def test_a_your_move_notice_with_no_known_board_carries_no_item(rig):
    got = rig.tick([{"id": "board-tmp-box-3", "subject": "Sign the form", "url": ""}, {"id": "5", "subject": "Pay", "url": ""}])
    assert got and all("board" not in m and "item" not in m for m in got)


def test_the_items_already_there_when_a_browser_subscribes_are_not_news(tmp_path, monkeypatch, service):
    r = Rig(tmp_path, monkeypatch, service)
    r.store.add(r.browser.sub)
    assert r.tick(None) == [] and r.tick([item(1)]) == [] and r.tick([item(1)]) == []
    assert len(r.tick([item(1), item(2)])) == 1


def test_a_list_that_cannot_be_read_forgets_nothing(rig):
    rig.tick([item(1)])
    assert rig.tick(None, later=3600) == []
    assert rig.tick([item(1)]) == []


# ── each board has its own first read ────────────────────────────────────────
class Boards:
    """The home board and one other, "dock", behind the real list cache, and one round of the notifier's loop over them. A board's value is
    its items' numbers, or None while it does not answer; "dock" is in the boards file once `listed`."""

    def __init__(self, rig, tmp_path, listed=True):
        self.rig, self.listed = rig, listed
        self.answers = {"home": [], "dock": []}
        (tmp_path / "token").write_text("made-up-token\n")
        (tmp_path / "url").write_text("http://home.invalid\n")
        other = IR.Board("dock", url="http://dock.invalid", token_file=tmp_path / "token")
        self.cache = YM.YourMoveCache(tmp_path / "token", tmp_path / "url", None, fetch=self.fetch,
                                      boards=lambda: {"dock": other} if self.listed else {}, home_name="home")

    def fetch(self, url, token):
        name = url.removeprefix("http://").removesuffix(".invalid")
        if self.answers[name] is None:
            raise RuntimeError("no answer")
        return {"items": [{"shown": f"{name}#{n}", "subject": f"{name} {n}", "url": ""} for n in self.answers[name]]}

    def round(self, **answers) -> list[str]:
        self.answers.update(answers)
        once = iter([False, True])
        stop = asyncio.Event()
        stop.set()
        st = SimpleNamespace(your_move_cache=self.cache, push_stop=stop, shutting_down=SimpleNamespace(is_set=lambda: next(once)))

        async def go():
            await self.cache._swr.refresh_now(self.cache._refresh)
            await NF.notify_loop(st, self.rig.notifier)

        self.rig.clock += 600     # apart, so that no two share a ring
        before = len(self.rig.service.got)
        asyncio.run(go())
        return [self.rig.browser.read(body)["tag"].removeprefix("sala-item:") for _, _, body in self.rig.service.got[before:]]


def test_a_board_unreachable_at_the_first_read_does_not_ring_what_it_holds(tmp_path, monkeypatch, service):
    r = Rig(tmp_path, monkeypatch, service)
    r.store.add(r.browser.sub)
    boards = Boards(r, tmp_path)
    assert boards.round(home=[1], dock=None) == []
    assert boards.round(dock=[1, 2]) == []
    assert boards.round(dock=[1, 2, 3]) == ["dock#3"]


def test_a_board_added_later_does_not_ring_what_it_holds(tmp_path, monkeypatch, service):
    r = Rig(tmp_path, monkeypatch, service)
    r.store.add(r.browser.sub)
    boards = Boards(r, tmp_path, listed=False)
    assert boards.round(home=[1], dock=[1, 2]) == []
    boards.listed = True
    assert boards.round() == []
    assert boards.round(home=[1, 2], dock=[1, 2, 3]) == ["home#2", "dock#3"]


def test_the_first_item_of_a_board_that_was_read_empty_rings(tmp_path, monkeypatch, service):
    r = Rig(tmp_path, monkeypatch, service)
    r.store.add(r.browser.sub)
    boards = Boards(r, tmp_path)
    assert boards.round() == []
    assert boards.round(dock=[1]) == ["dock#1"]


# ── what is asked of the owner, not only which items ─────────────────────────
def decision(ask: str, rev: int = 1) -> dict:
    return {**item(1), "kind": "decision", "askId": ask, "rev": rev}


def step(rev: int) -> dict:
    return {**item(1), "kind": "step", "rev": rev}


@pytest.fixture
def steps(rig):
    """The step line the board holds for each item, as the notifier reads it; None: it cannot be read."""
    lines = {"pier#1": "Sign page 2"}
    rig.notifier.step_of = lambda item_id, other_board: lines.get(item_id)
    return lines


def tags(messages: list[dict]) -> list[str]:
    return [m["tag"] for m in messages]


def test_an_answered_item_that_comes_back_with_a_new_question_is_pushed(rig):
    assert len(rig.tick([decision("which plan?")])) == 1
    assert rig.tick([]) == []
    assert tags(rig.tick([decision("which date?", rev=2)], later=360)) == ["sala-item:pier#1"]


def test_a_new_question_on_a_listed_item_is_pushed(rig):
    rig.tick([decision("which plan?")])
    assert len(rig.tick([decision("which date?", rev=2)])) == 1
    assert rig.tick([decision("which date?", rev=2)]) == []


def test_a_step_that_becomes_a_decision_is_pushed_and_so_is_a_new_step_after_it(rig, steps):
    assert len(rig.tick([step(1)])) == 1
    assert len(rig.tick([decision("which plan?", rev=2)])) == 1
    steps["pier#1"] = "Send the signed copy"
    assert len(rig.tick([step(3)])) == 1


@pytest.mark.parametrize("readable", [True, False])
def test_the_same_question_never_rings_twice_whatever_stood_between(rig, steps, readable):
    if not readable:
        del steps["pier#1"]
    assert len(rig.tick([decision("which plan?")])) == 1
    assert len(rig.tick([step(2)])) == 1
    assert rig.tick([decision("which plan?", rev=3)]) == []
    if readable:
        assert rig.tick([step(4)]) == [], "nor does the same step"
    assert len(rig.tick([decision("which date?", rev=5)])) == 1
    assert rig.tick([decision("which plan?", rev=6)]) == []


def test_an_unsaid_ask_that_is_forgotten_leaves_the_earlier_ones_remembered(rig):
    rig.set(quiet="13:00-14:00")
    assert len(rig.tick([decision("which plan?")])) == 1
    rig.clock = at(13, 30)
    assert rig.tick([decision("which date?", rev=2)]) == []
    rig.clock = at(14, 1)
    assert rig.tick([]) == []
    assert len(rig.tick([decision("which date?", rev=2)])) == 1
    assert rig.tick([decision("which plan?", rev=3)]) == []


@pytest.mark.parametrize("away", [False, True])
def test_a_new_step_on_a_known_item_is_pushed(rig, steps, away):
    rig.tick([step(1)])
    if away:
        rig.tick([])
    steps["pier#1"] = "Send the signed copy"
    assert len(rig.tick([step(2)], later=360)) == 1
    assert rig.tick([step(2)]) == []


def test_a_note_on_an_item_is_not_a_new_ask(rig, steps):
    rig.tick([decision("which plan?")])
    assert rig.tick([decision("which plan?", rev=2)]) == []
    rig.tick([step(3)])
    assert rig.tick([step(4)]) == []
    assert rig.tick([{**step(5), "subject": "Sign the form (urgent)"}]) == []


@pytest.mark.parametrize("kind", ["decision", "step"])
def test_the_same_ask_back_after_its_board_was_unreachable_is_not_pushed_again(rig, steps, kind):
    row = decision("which plan?") if kind == "decision" else step(1)
    assert len(rig.tick([row, item(2)])) == 2
    assert rig.tick([item(2)], later=60, boards=()) == []
    assert rig.tick([item(2)], later=1200, boards=()) == []
    assert rig.tick([row, item(2)]) == []


def test_a_step_that_cannot_be_read_rings_for_a_new_item_and_is_read_again(rig, steps):
    del steps["pier#1"]
    assert len(rig.tick([step(1)])) == 1
    assert rig.tick([step(1)]) == []
    steps["pier#1"] = "Sign page 2"
    assert rig.tick([step(1)]) == [], "learning its words is not a new step"
    del steps["pier#1"]
    assert rig.tick([step(2)]) == [], "not known to be new yet"
    steps["pier#1"] = "Send the signed copy"
    assert len(rig.tick([step(2)])) == 1


def test_a_step_is_read_only_when_its_item_was_written(rig):
    reads = []
    rig.notifier.step_of = lambda item_id, other_board: reads.append(item_id) or "Sign page 2"
    for rev in (1, 1, 1, 2, 2):
        rig.tick([step(rev)])
    assert len(reads) == 2


def test_an_item_held_by_quiet_hours_and_unlisted_when_they_end_rings_when_it_is_back(rig):
    rig.set(quiet="13:00-14:00")
    rig.clock = at(13, 30)
    assert rig.tick([decision("which plan?")]) == []
    rig.clock = at(14, 1)
    assert rig.tick([]) == []
    assert len(rig.tick([decision("which plan?")])) == 1


def test_the_remembered_asks_are_bounded_and_a_listed_one_is_never_dropped(rig, monkeypatch):
    monkeypatch.setattr(NF, "ASKS_MAX", 3)
    for n in range(1, 8):
        rig.tick([item(n)], boards=())      # no board read: nothing counts as having left
    state = json.loads((rig.settings.state_dir / NF.STATE_FILE).read_text())
    assert list(state["asks"]) == ["pier#5", "pier#6", "pier#7"]
    many = [item(n) for n in range(10, 15)]
    assert len(rig.tick(many)) == 5 and rig.tick(many) == []


def test_a_change_on_the_board_reaches_the_phone(rig, tmp_path):
    """The board's own answers, through the list's cache and the item read, to the notifier."""
    board = {"ask": "", "step": "Sign page 2", "updated": 1.0, "asked": []}

    class Board(BaseHTTPRequestHandler):
        def do_GET(self):
            board["asked"].append(self.path)
            row = {"shown": "pier#1", "subject": "The form", "url": "", "ask": board["ask"], "updated": board["updated"]}
            doc = {"items": [row]} if self.path == "/client/your-move" else {"state": "your-move", "step": board["step"]}
            body = json.dumps(doc).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Board)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        (tmp_path / "token").write_text("made-up-token\n")
        (tmp_path / "url").write_text(f"http://127.0.0.1:{server.server_port}\n")
        cache = YM.YourMoveCache(tmp_path / "token", tmp_path / "url", None, boards=dict)
        rig.notifier.step_of = IP.ItemReader(tmp_path / "token", tmp_path / "url").owner_step

        def pushed(**change) -> list[dict]:
            board.update(change, updated=board["updated"] + 1)

            async def read():
                await cache._swr.refresh_now(cache._refresh)
                return cache.watched(), cache.items()

            watched, shown = asyncio.run(read())
            assert set(shown[0]) == {"id", "subject", "url", "kind", "rev"}, "the page gets the revision and no other watch-only field"
            return rig.tick(watched)

        assert len(pushed()) == 1
        assert pushed() == []
        assert len(pushed(step="Send the signed copy")) == 1
        assert len(pushed(ask="Which plan?")) == 1
        assert pushed() == []
        assert "/client/items/pier%231" in board["asked"]
    finally:
        server.shutdown()
        server.server_close()


def test_the_final_answer_to_a_typed_turn_is_pushed_once(rig):
    rig.settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
    (rig.settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {"demo-id-1": {
        "id": "demo-id-1", "name": NAME, "aliases": [], "project": None, "role": None, "state": "live", "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": [{"id": SID}]}}}))
    got = rig.answered("[answer] **Two** things are left.\n\nThe first is the form.")
    assert got == [{"title": NAME, "body": "Two things are left.", "tag": "sala-chat:demo-id-1", "url": f"s/demo-id-1?notice={got[0]['id']}#m={got[0]['id']}", "id": got[0]["id"]}]   # the id both in the tag and the url, not the name
    assert rig.tick() == []


def outsiders_turn(rig, sid: str) -> None:
    """The transcript of a run sala never registered: a typed turn and its final answer."""
    stamp = datetime.fromtimestamp(rig.clock, UTC).isoformat().replace("+00:00", "Z")
    reply = {"role": "assistant", "id": "m-o", "model": "claude-x", "stop_reason": "end_turn",
             "content": [{"type": "text", "text": "[answer] The word."}]}
    lines = ({"uuid": "o-1", "type": "user", "origin": {"kind": "human"}, "promptSource": "typed",
              "message": {"role": "user", "content": "say the word"}},
             {"uuid": "o-2", "type": "assistant", "message": reply})
    other = rig.transcript.with_name(f"{sid}.jsonl")
    other.write_text("".join(json.dumps({"timestamp": stamp, **d}) + "\n" for d in lines))
    os.utime(other, (rig.clock, rig.clock))


@pytest.mark.parametrize("replies", ["chat", "mine", "all"])
def test_a_session_sala_never_registered_is_never_pushed(rig, replies):
    """A claude nobody registered (another tmux server, a throwaway): a typed turn, a reply and a question card ring
    nothing, the registered session beside it rings."""
    rig.set(replies=replies)
    sid, pid = "99999999-8888-7777-6666-555555555555", os.getppid()
    (rig.registry.parent / f"{pid}.json").write_text(json.dumps({
        "pid": pid, "sessionId": sid, "name": "Demo throwaway reply", "cwd": CWD, "status": "idle",
        "tmux": "throwaway:@0.%0", "procStart": S.proc_start(pid)}))
    outsiders_turn(rig, sid)
    assert [m["title"] for m in rig.answered("[answer] Two things are left.")] == [NAME]


@pytest.mark.parametrize("up", [True, False], ids=["session-up", "session-down"])
@pytest.mark.parametrize("tmux", ["throwaway:@0.%0", f"{NAME}:@0.%0"], ids=["name", "pane"])
def test_a_run_outside_the_sessions_pane_is_not_taken_for_it_by_name_or_pane(rig, monkeypatch, tmux, up):
    """The row's conversation is not recorded yet. A run on a private server has the session's pane id (%0), so it
    reads as its tmux session, or it copies its name: it rings nothing, whether the registered session's claude is up
    (and rings) or not."""
    monkeypatch.setattr(S, "fleet_pane_pids", lambda socket_name="": {NAME: os.getpid()})     # the session's own pane
    rig.register(conversation="an-earlier-conversation")
    # a process that is not under the pane: its shell is gone, so it is nobody's child here
    run = int(subprocess.run(["sh", "-c", "sleep 600 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True,
                             check=True).stdout)
    try:
        sid = "99999999-8888-7777-6666-555555555555"
        name = NAME if tmux.startswith("throwaway") else "Demo throwaway reply"
        (rig.registry.parent / f"{run}.json").write_text(json.dumps({
            "pid": run, "sessionId": sid, "name": name, "cwd": CWD, "status": "idle", "tmux": tmux,
            "procStart": S.proc_start(run)}))
        outsiders_turn(rig, sid)
        if not up:
            rig.registry.unlink()
        got = rig.answered("[answer] Two things are left.")
        assert len(got) == int(up) and "The word" not in json.dumps(got)
    finally:
        os.kill(run, signal.SIGKILL)


@pytest.mark.parametrize("row", [{"conversation": "an-earlier-conversation"}, {"name": "the-new-name"}],
                         ids=["new-conversation", "renamed"])
def test_a_registered_session_is_pushed_after_a_new_conversation_or_a_rename(rig, monkeypatch, row):
    monkeypatch.setattr(S, "fleet_pane_pids", lambda socket_name="": {NAME: os.getppid()})     # its own pane
    rig.register(**row)
    assert len(rig.answered("[answer] Two things are left.")) == 1


def test_the_chat_session_is_called_by_its_name_and_opens_the_chat(rig, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_CHAT_NAME", "Pier")
    rig.typed()
    uid = rig.reply("[answer] Two things are left.")
    rig.hooks_passed()
    assert [(m["title"], m["url"]) for m in rig.tick()] == [("Pier", f"chat?notice={uid}#m={uid}")]


# ── the chat session: what its thread shows ──────────────────────────────────
@pytest.fixture
def chat(rig, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return rig


def said(rig, text) -> list[dict]:
    """A reply, its Stop hooks passed, and the tick after."""
    rig.reply(text)
    rig.hooks_passed()
    return rig.tick()


@pytest.mark.parametrize("value,sent", [("", 1), ("chat", 1), ("mine", 0), ("all", 1), ("off", 0)])
def test_a_reply_marked_for_the_owner_in_the_chat(chat, value, sent):
    chat.set(replies=value)
    chat.delivered("from: helper\nThe build finished.")
    got = said(chat, "[for Rowan] urgent: The build is ready for you.") + chat.tick(later=NF.RECORD_WAIT_S)    # "all" waits for the hook's record
    assert len(got) == sent, got
    if sent:
        assert got[0]["body"] == "The build is ready for you." and got[0]["url"] == f"chat?notice={got[0]['id']}#m={got[0]['id']}"


def test_the_chat_sends_the_answer_to_a_typed_turn_once(chat):
    chat.typed()
    assert [m["body"] for m in said(chat, "All done.")] == ["All done."]
    assert chat.tick(later=600) == []


def test_a_turn_the_chat_keeps_back_never_notifies(chat):
    chat.delivered("from: helper\nThe build finished.")
    assert said(chat, "[answer] Noted.") == []
    assert chat.tick(later=THREAD_PAST) == [] and chat.tick(later=600) == []


def test_a_turn_of_progress_lines_and_a_final_reply_rings_once_on_the_final_reply(chat):
    chat.typed()
    chat.session("busy")
    chat.reply("Let me look.", stop="tool_use")
    first = chat.tick()
    chat.reply("Found it, now the fix.", stop="tool_use")
    chat.reply("Fix written, running the tests.", stop="tool_use")
    second = chat.tick()
    chat.session("idle")
    final = said(chat, "All done.")
    assert first == [] and second == []
    assert [m["body"] for m in final] == ["All done."]
    assert final[0]["tag"] == f"sala-chat:{NAME}"
    assert chat.tick(later=THREAD_PAST) == [] and chat.tick(later=600) == []


def test_a_finished_turn_with_progress_lines_before_the_final_reply_in_one_tick_rings_once(chat):
    chat.typed()
    chat.reply("Let me look.", stop="tool_use")
    chat.reply("Found it, now the fix.", stop="tool_use")
    chat.reply("Fix written.", stop="tool_use")
    assert [m["body"] for m in said(chat, "All done.")] == ["All done."]
    assert chat.tick(later=THREAD_PAST) == [] and chat.tick(later=600) == []


def test_an_open_turn_rings_nothing_yet_and_its_final_reply_rings_once(chat):
    chat.typed()
    chat.session("busy")
    chat.reply("Let me look.", stop="tool_use")
    chat.hooks_passed()
    assert chat.tick() == [] and chat.tick(later=THREAD_PAST) == []
    chat.session("idle")
    assert [m["body"] for m in said(chat, "All done.")] == ["All done."]
    assert chat.tick(later=600) == []


def test_each_turn_of_the_chat_rings_once_on_its_own_final_reply(chat):
    chat.typed("first question")
    chat.reply("Looking at the first.", stop="tool_use")
    one = said(chat, "First done.")
    chat.typed("second question")
    chat.reply("Looking at the second.", stop="tool_use")
    two = said(chat, "Second done.")
    assert [m["body"] for m in one] == ["First done."] and [m["body"] for m in two] == ["Second done."]
    assert chat.tick(later=THREAD_PAST) == [] and chat.tick(later=600) == []


def test_a_final_reply_the_thread_does_not_draw_yet_keeps_the_chat_waiting_while_the_progress_lines_stay_silent(chat):
    chat.typed()
    chat.reply("Let me look.", stop="tool_use")
    chat.reply("All done.")
    assert chat.tick() == [], "the thread does not show the final reply yet"
    assert [m["body"] for m in chat.tick(later=TH.BARE_WAIT)] == ["All done."]


QUESTION = {"questions": [{"header": "Plan", "question": "Which plan do we take?\nBoth are ready.", "options": [{"label": "A"}, {"label": "B"}]}]}


@pytest.mark.parametrize("tool,given,body", [
    ("AskUserQuestion", QUESTION, "Which plan do we take?"),
    ("SendUserFile", {"files": ["/srv/demo/work/build_log.txt"]}, "build_log.txt"),
    ("SendUserFile", {"files": ["/srv/demo/work/build_log.txt"], "caption": "The log of the build"}, "The log of the build"),
    ("SendUserFile", {"files": ["/srv/demo/work/chart.png"]}, "chart.png"),
])
def test_a_question_card_and_a_sent_file_are_sent_once(chat, tool, given, body):
    chat.typed()
    chat.call(tool, given)
    assert [m["body"] for m in chat.tick()] == [body]
    assert chat.tick(later=600) == []


def test_the_owners_own_messages_and_the_answer_to_a_question_never_notify(chat):
    chat.typed("please look at the build")
    chat.call("AskUserQuestion", QUESTION)
    chat.tick()
    chat.answer_given(QUESTION, "A")
    chat.typed("and the tests too")
    assert chat.tick(later=THREAD_PAST) == []


def test_the_progress_lines_and_questions_of_a_turn_the_chat_keeps_back_never_notify(chat):
    chat.delivered("from: helper\nThe build finished.")
    chat.reply("Let me look.", stop="tool_use")
    chat.call("AskUserQuestion", QUESTION)
    assert chat.tick(later=THREAD_PAST) == []


@pytest.mark.parametrize("value", ["mine", "all"])
def test_the_other_settings_send_no_progress_line_and_no_question_in_the_chat(chat, value):
    chat.set(replies=value)
    chat.session("busy")
    chat.typed()
    chat.reply("Let me look.", stop="tool_use")
    chat.call("AskUserQuestion", QUESTION)
    assert chat.tick(later=THREAD_PAST) == []


def test_the_chat_waits_for_the_stop_hooks_as_the_thread_does(chat):
    chat.typed()
    chat.reply("All done.")
    assert chat.tick() == [], "the thread does not show it yet"
    assert [m["body"] for m in chat.tick(later=TH.BARE_WAIT)] == ["All done."], "no hooks ran: the thread shows it after a short wait"


def test_a_reply_a_stop_hook_refused_never_notifies(chat):
    chat.typed()
    chat.reply("First try.")
    chat.refused()
    assert chat.tick(later=THREAD_PAST) == []
    assert [m["body"] for m in said(chat, "Second try.")] == ["Second try."]


def test_a_pre_answer_the_chat_shows_is_sent_and_a_newer_reply_replaces_it(chat):
    chat.typed()
    first = said(chat, "[pre-answer] A first look.")
    chat.delivered("from: helper\nHere is what I found.")
    second = said(chat, "[for Rowan] urgent: It is the second one.")    # a plain mark would be held: the strip has no open row here, so the first look is an answer to the gate
    assert [m["body"] for m in first + second] == ["A first look.", "It is the second one."]
    assert first[0]["tag"] == second[0]["tag"]


def test_an_urgent_follow_up_the_causal_rule_draws_is_sent(chat, monkeypatch):
    chat.typed()
    said(chat, "[pre-answer] Looking.")
    chat.delivered("from: helper\nHere is what I found.")
    uuid = chat.reply("[for Rowan] urgent: It is the second one.")
    chat.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert [m["body"] for m in chat.tick()] == ["It is the second one."]


NOTHING_TAILS = ["Nothing to tell Rowan right now. Still measuring.", "Nothing to report. The wider search is still running.", "Nothing to tell Rowan right now."]


@pytest.mark.parametrize("text", NOTHING_TAILS)
def test_a_nothing_to_tell_reply_to_a_peers_turn_the_chat_draws_never_notifies(chat, monkeypatch, text):
    """The real case: a peer's message starts a turn, the causal rule draws its reply (it digests an open row), and the reply says there is nothing to tell the owner."""
    chat.typed()
    said(chat, "[pre-answer] Looking.")
    chat.delivered("from: helper\nHere is what I found.")
    uuid = chat.reply("[answer] " + text)
    chat.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert chat.tick() == []
    assert chat.tick(later=600) == []


@pytest.mark.parametrize("text", ["[answer]\n\nWrite-up: Wrote the plan.\nBoard:\n- ops#4: no change, reason", "[pre-answer]\n\nWrite-up: none, nothing new\nBoard: no change, not touched"])
def test_a_label_and_footer_only_reply_to_a_peers_turn_the_chat_draws_never_notifies(chat, monkeypatch, text):
    chat.typed()
    said(chat, "[pre-answer] Looking.")
    chat.delivered("from: helper\nHere is what I found.")
    uuid = chat.reply(text)
    chat.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert chat.tick() == []
    assert chat.tick(later=600) == []


def test_a_nothing_to_tell_reply_to_what_the_owner_typed_still_notifies(chat):
    chat.typed()
    assert [m["body"] for m in said(chat, "[answer] Nothing to tell Rowan right now. Still measuring.")] == ["Nothing to tell Rowan right now. Still measuring."]


def test_an_urgent_reply_to_a_peers_turn_notifies_whatever_it_opens_with(chat, monkeypatch):
    chat.typed()
    said(chat, "[pre-answer] Looking.")
    chat.delivered("from: helper\nHere is what I found.")
    uuid = chat.reply("[for Rowan] urgent: Nothing to tell you about the build, but the disk is full.")
    chat.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert len(chat.tick()) == 1


def test_a_nothing_to_tell_follow_up_to_a_peers_turn_never_notifies_in_another_session(rig, monkeypatch):
    rig.typed()
    rig.reply("[pre-answer] Looking.")
    rig.hooks_passed()
    rig.tick()
    rig.delivered("from: helper\nHere is what I found.")
    uuid = rig.reply("[answer] Nothing to tell Rowan right now. Still measuring.")
    rig.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert rig.tick(later=NF.RECORD_WAIT_S) == []


def task_notice(rig):
    """A background task's notice starts a turn, as the transcript writes it."""
    return rig._line({"type": "user", "isMeta": True, "origin": {"kind": "task-notification"},
                      "message": {"role": "user", "content": "<task-notification>\n<task-id>t1</task-id>\n<status>completed</status>\n<summary>Agent finished</summary>\n</task-notification>"}})


STARTS = {"peer": lambda rig: rig.delivered("from: helper\nHere is what I found."), "task": task_notice}
ACKS = ["[answer] The export is finished and the files are in place.", "[answer] The deploy you asked about is done.", "[for Rowan]\n[answer]\nThe export is finished."]


@pytest.mark.parametrize("start", sorted(STARTS))
@pytest.mark.parametrize("text", ACKS)
def test_a_reply_of_a_turn_the_owner_did_not_start_never_notifies_unless_urgent(chat, monkeypatch, start, text):
    """The turn's starter decides, never the words: an acknowledgement the chat draws stays a waiting row and rings nothing."""
    chat.typed()
    said(chat, "[pre-answer] Looking.")
    STARTS[start](chat)
    uuid = chat.reply(text)
    chat.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert chat.tick() == []
    assert chat.tick(later=600) == []


@pytest.mark.parametrize("start", sorted(STARTS))
def test_an_urgent_reply_of_a_turn_the_owner_did_not_start_notifies(chat, monkeypatch, start):
    chat.typed()
    said(chat, "[pre-answer] Looking.")
    STARTS[start](chat)
    uuid = chat.reply("[answer] [for Rowan] urgent: The disk is full and the export stopped.")
    chat.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert [m["body"] for m in chat.tick()] == ["The disk is full and the export stopped."]


def test_an_acknowledgement_to_what_the_owner_typed_notifies(chat):
    chat.typed()
    assert [m["body"] for m in said(chat, "[answer] The export is finished and the files are in place.")] == ["The export is finished and the files are in place."]


@pytest.mark.parametrize("start", sorted(STARTS))
def test_in_another_session_a_reply_of_a_turn_the_owner_did_not_start_rings_only_when_urgent(rig, monkeypatch, start):
    rig.set(replies="all")
    rig.typed()
    rig.reply("[pre-answer] Looking.")
    rig.hooks_passed()
    rig.tick()
    STARTS[start](rig)
    plain = rig.reply("[answer] The export is finished and the files are in place.")
    rig.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({plain}))
    assert rig.tick(later=NF.RECORD_WAIT_S) == []
    STARTS[start](rig)
    urgent = rig.reply("[answer] [for Rowan] urgent: The disk is full.")
    rig.hooks_passed()
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({urgent}))
    assert [m["body"] for m in rig.tick(later=NF.RECORD_WAIT_S)] == ["The disk is full."]


@pytest.mark.parametrize("value,sent", [("on", 1), ("off", 0)])
def test_a_scheduled_reply_in_the_chat_follows_its_own_setting(chat, value, sent):
    chat.set(scheduled=value)
    chat.delivered("from: timer\n[scheduled-turn] the report")
    assert len(said(chat, "Three items need you.")) == sent


def test_two_replies_between_two_ticks_ring_once(chat):
    chat.delivered("from: timer\n[scheduled-turn] the report")
    chat.reply("First part.")
    assert [m["body"] for m in said(chat, "Second part.")] == ["Second part."]


# ── one event, one ring ──────────────────────────────────────────────────────
@pytest.mark.parametrize("item_first", [True, False])
def test_an_item_and_a_reply_that_both_open_the_chat_ring_once(chat, item_first):
    bare = {"id": "pier#9", "subject": "Sign the form", "url": ""}
    if item_first:
        first = chat.tick([bare])
        chat.typed()
        chat.reply("Please sign the form.")
        chat.hooks_passed()
        second = chat.tick([bare])
    else:
        chat.typed()
        first = said(chat, "Please sign the form.")
        second = chat.tick([bare])
    assert [m.get("silent", False) for m in first + second] == [False, True]


def test_an_item_with_a_page_of_its_own_rings_beside_the_reply(chat):
    chat.typed()
    got = said(chat, "Please sign the form.") + chat.tick([item(1)])
    assert len(got) == 2 and not any(m.get("silent") for m in got)


def test_a_newer_answer_of_the_same_conversation_has_the_same_tag(rig):
    first = rig.answered("[answer] one")
    second = rig.answered("[answer] two")
    assert first[0]["tag"] == second[0]["tag"] and second[0]["body"] == "two"


def test_text_on_the_way_to_a_tool_call_is_not_pushed(rig):
    rig.typed()
    rig.reply("Let me look.", stop="tool_use")
    rig.session("busy")
    assert rig.tick(later=600) == []


def test_a_reply_while_the_session_still_works_waits_for_it_to_stop(rig):
    rig.typed()
    rig.reply("[answer] Done.")
    rig.session("busy")
    assert rig.tick() == []
    rig.session("idle")
    assert [m["body"] for m in rig.tick()] == ["Done."]


def test_a_labelled_pre_answer_is_not_pushed(rig):
    assert rig.answered("[pre-answer] A first look: two things.") == []
    assert rig.tick(later=600) == []


def test_a_reply_the_stop_hook_recorded_as_a_pre_answer_is_not_pushed(rig):
    rig.typed()
    rig.reply("A first look.")
    rig.record("pre-answer")
    assert rig.tick(later=5) == [] and rig.tick(later=600) == []


def test_an_unlabelled_reply_is_pushed_as_soon_as_the_hook_records_an_answer(rig):
    rig.typed()
    rig.reply("All done.")
    assert rig.tick() == [], "no record yet"
    rig.record("answer")
    assert [m["body"] for m in rig.tick()] == ["All done."]


def test_an_unlabelled_reply_with_no_record_is_pushed_after_a_wait(rig):
    rig.typed()
    rig.reply("All done.")
    assert rig.tick(later=NF.RECORD_WAIT_S - 5) == []
    assert [m["body"] for m in rig.tick(later=10)] == ["All done."]


def test_a_stub_reply_is_nothing_to_see(rig):
    assert rig.answered("[answer] No response requested.") == []


def test_a_reply_that_only_says_there_is_nothing_to_tell_is_nothing_to_see(rig):
    text = "[pre-answer]\nNothing to report.\n\nWrite-up: none, nothing to write\nBoard: no change, nothing moved"
    assert NF.first_line(text, "Rowan") == ""
    assert NF.first_line("[pre-answer]\nNothing to report. Still measuring.", "Rowan") == "Nothing to report. Still measuring."
    assert rig.answered(text) == []


def test_a_reply_to_a_turn_nobody_typed_is_not_pushed_by_default(rig):
    rig.delivered("from: helper\nThe build finished.")
    rig.reply("[answer] Noted.")
    assert rig.tick() == []


def test_the_urgent_answer_that_follows_a_pre_answer_is_pushed_when_the_chat_draws_it(rig, monkeypatch):
    rig.typed()
    rig.reply("[pre-answer] Looking.")
    rig.delivered("from: helper\nHere is what I found.")
    uuid = rig.reply("[answer] [for Rowan] urgent: It is the second one.")
    monkeypatch.setattr(CC, "draw", lambda *a, **k: frozenset({uuid}))
    assert [m["body"] for m in rig.tick()] == ["It is the second one."]


def test_a_scheduled_turns_reply_is_pushed(rig):
    rig.delivered("from: timer\n[scheduled-turn] the morning report")
    rig.reply("Three items need you today.")
    assert [(m["title"], m["body"]) for m in rig.tick()] == [(NAME, "Three items need you today.")]


def test_a_reply_from_before_the_subscription_is_not_news(tmp_path, monkeypatch, service):
    r = Rig(tmp_path, monkeypatch, service)
    r.typed()
    r.reply("[answer] Old news.")
    r.clock += 60
    r.subscribe()
    assert r.tick() == []


def test_a_restart_does_not_send_a_reply_again(rig):
    assert len(rig.answered()) == 1
    rig.notifier = NF.Notifier(rig.settings, rig.store, rig.presence, now=lambda: rig.clock, grace=0)
    assert rig.tick() == []


def test_right_after_a_start_nothing_is_sent_until_the_pages_have_had_time_to_report(rig):
    rig.notifier = NF.Notifier(rig.settings, rig.store, rig.presence, now=lambda: rig.clock)
    assert rig.answered() == []
    assert len(rig.tick(later=NF.START_GRACE_S)) == 1


# ── a visible page ───────────────────────────────────────────────────────────
def test_a_visible_page_suppresses_and_what_it_saw_is_not_sent_later(rig):
    rig.presence.beat("phone", True)
    assert rig.answered() == [] and rig.tick([item(1)]) == []
    rig.presence.beat("phone", False)
    assert rig.tick([item(1)]) == []


def test_a_visible_beat_touches_the_file_a_deploy_reads(tmp_path):
    c = TestClient(create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=tmp_path / "claude",
                                       tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])))
    viewed = tmp_path / "viewed"
    assert c.post("/api/push/presence", json={"page": "p", "visible": False}).status_code == 200 and not viewed.exists()
    assert c.post("/api/push/presence", json={"page": "p", "visible": True}).status_code == 200
    assert viewed.exists() and viewed.stat().st_mode & 0o077 == 0 and viewed.read_bytes() == b""


def test_presence_expires_by_itself(rig):
    rig.presence.beat("desk", True)
    rig.clock += NF.PRESENCE_TTL_S + 1
    assert len(rig.answered()) == 1


def test_one_visible_page_is_enough(rig):
    rig.presence.beat("desk", True)
    rig.presence.beat("phone", True)
    rig.presence.beat("phone", False)
    assert rig.answered() == []


# ── quiet hours ──────────────────────────────────────────────────────────────
QUIET = "04:00-08:00"


@pytest.mark.parametrize("hour", [0, 5, 12, 23])
def test_by_default_there_are_no_quiet_hours(rig, hour):
    rig.clock = at(hour, 10, day=15)
    assert len(rig.answered()) == 1


def test_quiet_hours_hold_everything_and_send_it_once_combined_when_they_end(rig):
    rig.set(quiet=QUIET)
    rig.clock = at(5, day=15)
    assert rig.answered("[answer] first") == []
    assert rig.answered("[answer] second") == []
    assert rig.tick([item(1)]) == [] and rig.tick([item(1), item(2, "Pay the fee")]) == []
    rig.clock = at(7, 59, day=15)
    assert rig.tick([item(1), item(2, "Pay the fee")], later=0) == []
    got = rig.tick([item(1), item(2, "Pay the fee")], later=120)
    assert len(got) == 1, got
    assert got[0]["title"] == "3 updates" and got[0]["tag"] == "sala-quiet" and got[0]["url"] == "chat"
    assert "second" in got[0]["body"] and "first" not in got[0]["body"], "one line a conversation, the newest"
    assert "Sign the form" in got[0]["body"] and "Pay the fee" in got[0]["body"]
    assert rig.tick([item(1), item(2)]) == []


def test_one_thing_held_is_sent_as_itself(rig):
    rig.set(quiet=QUIET)
    rig.clock = at(5, day=15)
    rig.answered("[answer] only this")
    rig.clock = at(8, 1, day=15)
    assert [(m["body"], m["tag"]) for m in rig.tick()] == [("only this", f"sala-chat:{NAME}")]


def test_an_item_done_during_quiet_hours_is_not_sent(rig):
    rig.set(quiet=QUIET)
    rig.clock = at(5, day=15)
    rig.tick([item(1)])
    rig.clock = at(8, 1, day=15)
    assert rig.tick([]) == []


@pytest.mark.parametrize("value,hour,held", [("off", 5, False), ("22:00-06:00", 23, True), ("22:00-06:00", 5, True),
                                             ("22:00-06:00", 12, False), ("12:00-13:00", 12, True), ("", 5, False), ("nonsense", 5, False)])
def test_the_quiet_setting(rig, value, hour, held):
    rig.set(quiet=value)
    rig.clock = at(hour, 10, day=15)
    assert (rig.answered() == []) is held


# ── each setting ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("value,sent", [("on", 1), ("off", 0), ("", 1)])
def test_the_your_move_setting(rig, value, sent):
    rig.set(yourmove=value)
    assert len(rig.tick([item(1)])) == sent


@pytest.mark.parametrize("value,mine,other", [("chat", 1, 1), ("mine", 1, 1), ("all", 1, 1), ("off", 0, 0), ("", 1, 1)])
def test_the_replies_setting_in_a_session_that_is_not_the_chat(rig, value, mine, other):
    rig.set(replies=value)
    assert len(rig.answered()) == mine
    rig.delivered("from: helper\nThe build finished.")
    rig.reply("[answer] [for Rowan] urgent: The build failed.")
    assert len(rig.tick()) == other


@pytest.mark.parametrize("value,sent", [("on", 1), ("off", 0)])
def test_the_scheduled_setting_is_its_own(rig, value, sent):
    rig.set(scheduled=value, replies="off")
    rig.delivered("from: timer\n[scheduled-turn] the report")
    rig.reply("All quiet.")
    assert len(rig.tick()) == sent


@pytest.mark.parametrize("value", ["kind", "KIND", "nonsense"])
def test_preview_kind_carries_no_text_of_any_reply_item_or_session(rig, value):
    rig.set(preview=value)
    reply = rig.answered("[answer] SECRETWORD in the reply")
    rig.delivered("from: timer\n[scheduled-turn] the report")
    rig.reply("SECRETWORD in the report")
    report = rig.tick()
    moved = rig.tick([item(1, "SECRETWORD in the item")])
    assert [(m["title"], m["body"]) for m in reply + report + moved] == [("sala", "New reply"), ("sala", "Scheduled report"), ("sala", "Your move")]
    assert "SECRETWORD" not in json.dumps(reply + report + moved)


def test_preview_kind_holds_for_the_combined_message(rig):
    rig.set(preview="kind", quiet=QUIET)
    rig.clock = at(5, day=15)
    rig.answered("[answer] SECRETWORD one")
    rig.tick([item(1, "SECRETWORD two")])
    rig.clock = at(8, 1, day=15)
    got = rig.tick([item(1, "SECRETWORD two")])
    assert got == [{"title": "2 updates", "body": "Your move 1, New reply 1", "tag": "sala-quiet", "url": "chat"}]


def test_a_korean_browser_is_told_in_korean(rig):
    rig.set(preview="kind")
    rig.browser.sub["lang"] = "ko"
    rig.store.add(rig.browser.sub)
    assert rig.answered()[0]["body"] == NF.WORDS["ko"]["reply"]


# ── subscriptions ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("status,kept", [(410, 0), (404, 0), (500, 1), (429, 1)])
def test_a_subscription_the_service_says_is_gone_is_removed(rig, status, kept):
    rig.service.status = status
    rig.answered()
    assert len(rig.store.subscriptions()) == kept


def test_the_log_says_each_send_and_failure_with_no_text_and_no_endpoint(rig, caplog):
    with caplog.at_level(logging.INFO):
        rig.answered("[answer] SECRETWORD fine", question="SECRETWORD asked")
        rig.service.status = 500
        rig.answered("[answer] SECRETWORD refused")
        rig.service.close()
        rig.answered("[answer] SECRETWORD unreachable")
    text = caplog.text
    assert "push sent: kind=reply" in text and "status=500" in text and "error=URLError" in text
    assert "SECRETWORD" not in text and "secret-endpoint-token" not in text


def test_with_no_subscription_nothing_is_read_written_or_sent(tmp_path, monkeypatch, service):
    r = Rig(tmp_path, monkeypatch, service)
    monkeypatch.setattr(S, "read_live_sessions", lambda *_: pytest.fail("read the sessions"))
    r.typed()
    r.reply("[answer] Done.")
    assert r.tick([item(1)]) == [] and r.tick([item(1), item(2)]) == []
    assert not list(r.settings.state_dir.glob("push-*"))


# ── the routes ───────────────────────────────────────────────────────────────
@pytest.fixture
def client(rig):
    rig.store.remove(rig.browser.sub["endpoint"])
    (rig.settings.state_dir / WP.KEY_FILE).unlink(missing_ok=True)
    app = create_app(rig.settings)
    return TestClient(app), app


def browser_json(endpoint="https://push.example.test/send/abc") -> dict:
    b = Browser(endpoint)
    return {"endpoint": endpoint, "keys": {"p256dh": b.sub["p256dh"], "auth": b.sub["auth"]}}


def test_the_routes_save_and_remove_a_subscription_and_give_out_only_the_public_key(client, rig):
    c, _ = client
    assert c.get("/api/push").json() == {"active": False}
    assert not (rig.settings.state_dir / WP.KEY_FILE).exists(), "asking whether anyone listens makes no key"
    key = c.get("/api/push/key").json()
    assert set(key) == {"publicKey"} and len(WP.unb64u(key["publicKey"])) == 65
    assert c.get("/api/push/key").json() == key, "the key is kept"
    assert c.post("/api/push/subscribe", json={"subscription": browser_json(), "lang": "ko"}).status_code == 200
    assert c.get("/api/push").json() == {"active": True}
    assert [s["lang"] for s in rig.store.subscriptions()] == ["ko"]
    assert c.post("/api/push/unsubscribe", json={"endpoint": browser_json()["endpoint"]}).status_code == 200
    assert c.get("/api/push").json() == {"active": False}


@pytest.mark.parametrize("bad", [None, {}, {"endpoint": "https://push.example.test/x"}, browser_json("http://push.example.test/x"),
                                 {"endpoint": "https://push.example.test/x", "keys": {"p256dh": "AAAA", "auth": "AAAA"}}])
def test_only_a_push_subscription_is_saved(client, rig, bad):
    c, _ = client
    assert c.post("/api/push/subscribe", json={"subscription": bad}).status_code == 400
    assert rig.store.subscriptions() == []


@pytest.mark.parametrize("host", [
    "127.0.0.1", "127.0.0.1:8443", "localhost", "LocalHost.", "push.localhost", "169.254.169.254", "0.0.0.0", "127.1", "2130706433",
    "0x7f000001", "192.0.2.7", "198.18.0.1", "240.0.0.1", "[::1]", "[fe80::1]", "[fd00::1]", "[::ffff:127.0.0.1]", "%31%32%37.0.0.1",
    "push.example.test@127.0.0.1"])
def test_an_endpoint_on_this_machine_or_a_private_network_is_refused(client, rig, host):
    c, _ = client
    assert c.post("/api/push/subscribe", json={"subscription": browser_json(f"https://{host}/send/abc")}).status_code == 400
    assert rig.store.subscriptions() == []


@pytest.mark.parametrize("host", ["fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com",
                                  "wns2-par02p.notify.windows.com", "93.184.216.34", "[2606:4700::1111]"])
def test_an_endpoint_of_a_push_service_is_saved(host):
    assert WP.parse_subscription(browser_json(f"https://{host}/send/abc")) is not None


def test_a_page_reports_that_it_is_visible_and_another_site_cannot(client):
    c, app = client
    assert c.post("/api/push/presence", json={"page": "p1", "visible": True}).status_code == 200
    assert app.state.notifier.presence.visible()
    assert c.post("/api/push/presence", json={"page": "p1", "visible": False}).status_code == 200
    assert not app.state.notifier.presence.visible()
    assert c.post("/api/push/presence", json={"page": "", "visible": True}).status_code == 400
    other = {"Origin": "https://elsewhere.example.test"}
    assert c.post("/api/push/subscribe", json={"subscription": browser_json()}, headers=other).status_code == 403


# ── one phone, one ring ──────────────────────────────────────────────────────
CHROME = " AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 "
UA = {"phone": "Mozilla/5.0 (Linux; Android 10; K)" + CHROME + "Mobile Safari/537.36",
      "tablet": "Mozilla/5.0 (Linux; Android 10; K)" + CHROME + "Safari/537.36",
      "desktop": "Mozilla/5.0 (X11; Linux x86_64)" + CHROME + "Safari/537.36",
      "webview": "Mozilla/5.0 (Linux; Android 15; Pixel; wv)" + CHROME + "Mobile Safari/537.36"}


def register(c, name: str, ua: str, **more) -> bool:
    r = c.post("/api/push/subscribe", json={"subscription": browser_json(f"https://push.example.test/send/{name}"), **more},
               headers={"User-Agent": UA[ua]})
    assert r.status_code == 200, r.text
    return r.json()["saved"]


def held(rig) -> dict:
    return {s["endpoint"].rsplit("/", 1)[1]: s.get("device") for s in rig.store.subscriptions()}


def unmarked(rig, name: str) -> None:
    """A subscription as it was saved before devices were marked."""
    sub = WP.parse_subscription(browser_json(f"https://push.example.test/send/{name}"))
    del sub["device"]
    rig.store.add(sub)


@pytest.mark.parametrize("ua,device", [("phone", "phone"), ("tablet", "browser"), ("desktop", "browser")])
def test_a_browsers_subscription_is_marked_by_what_it_runs_on(client, rig, ua, device):
    c, _ = client
    assert register(c, "a", ua) is True
    assert held(rig) == {"a": device}


def test_only_the_page_in_the_app_can_say_it_is_the_app(client, rig):
    c, _ = client
    register(c, "yes", "webview", app=True)
    register(c, "words", "desktop", app="true")
    assert held(rig) == {"yes": "app", "words": "browser"}


def test_the_apps_subscription_replaces_the_phone_browsers_and_keeps_the_desktops(client, rig):
    c, _ = client
    unmarked(rig, "old-phone")
    unmarked(rig, "old-desktop")
    register(c, "phone", "phone")
    register(c, "desktop", "desktop")
    assert register(c, "app", "webview", app=True) is True
    assert held(rig) == {"desktop": "browser", "app": "app"}


def test_a_phone_browser_is_not_saved_while_the_app_has_notifications(client, rig):
    c, _ = client
    register(c, "app", "webview", app=True)
    assert register(c, "phone", "phone") is False
    assert held(rig) == {"app": "app"}
    c.post("/api/push/unsubscribe", json={"endpoint": "https://push.example.test/send/app"})
    assert register(c, "phone", "phone") is True, "with the app off, the phone's browser may ring again"
    assert held(rig) == {"phone": "phone"}


def test_a_dropped_desktop_comes_back_when_its_page_saves_again(client, rig):
    c, _ = client
    unmarked(rig, "old-phone")
    unmarked(rig, "old-desktop")
    register(c, "app", "webview", app=True)
    assert held(rig) == {"app": "app"}
    assert register(c, "old-desktop", "desktop") is True
    assert register(c, "old-phone", "phone") is False
    register(c, "app", "webview", app=True)     # the app saving again, as each start does, leaves the desktop alone
    assert held(rig) == {"old-desktop": "browser", "app": "app"}


def test_registering_is_logged_once_and_without_the_endpoint(client, rig, caplog):
    c, _ = client
    caplog.set_level(logging.INFO)
    unmarked(rig, "secret-old")
    caplog.clear()
    register(c, "secret-app", "webview", app=True)
    register(c, "secret-app", "webview", app=True)
    register(c, "secret-phone", "phone")
    c.post("/api/push/unsubscribe", json={"endpoint": "https://push.example.test/send/secret-app"})
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("push")]
    assert said == ["push: registered: device=app service=push.example.test replaced=1",
                    "push: phone browser not registered, the app has notifications: service=push.example.test",
                    "push: unregistered"]


TERMINAL_PAGE = r"""
const sent = [];
globalThis.window = { addEventListener: () => {} };
globalThis.document = { documentElement: { dataset: {} }, hidden: false, addEventListener: () => {} };
globalThis.setInterval = () => 0;
globalThis.fetch = async (path, options) => {
  if (options && options.method === "POST") sent.push([path, JSON.parse(options.body).visible]);
  return { ok: true, json: async () => ({ active: true }) };
};
for (const file of process.argv.slice(1)) require(file);
setImmediate(() => console.log(JSON.stringify(sent)));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_full_size_terminal_page_says_it_is_visible(client):
    c, _ = client
    page = c.get("/terminal")
    assert page.status_code == 200
    scripts = [STATIC / name for name in re.findall(r'<script src="static/([\w.-]+)\?', page.text)]
    beating = [str(f) for f in scripts if "api/push/presence" in f.read_text()]
    out = subprocess.run(["node", "-e", TERMINAL_PAGE, *beating], capture_output=True, text=True, timeout=30, check=True).stdout
    assert json.loads(out) == [["api/push/presence", True]]


# ── the service worker ───────────────────────────────────────────────────────
WORKER = r"""
const handlers = {}, shown = [], opened = [], focused = [];
const windows = [{ url: "https://sala.example.test/s/open", focus: () => focused.push("open") }];
globalThis.self = {
  addEventListener: (name, f) => { handlers[name] = f; },
  skipWaiting: () => {},
  registration: { scope: "https://sala.example.test/", showNotification: async (title, options) => shown.push([title, options]) },
  clients: { claim: async () => {}, matchAll: async () => windows, openWindow: async (u) => opened.push(u) },
};
require(process.argv[1]);
const run = async (name, event) => { let p; handlers[name]({ ...event, waitUntil: (x) => { p = x; } }); await p; };
(async () => {
  await run("push", { data: { json: () => ({ title: "T", body: "B", tag: "sala-chat:x", url: "s/x" }) } });
  await run("push", { data: null });
  await run("push", { data: { json: () => ({ title: "T", silent: true }) } });
  for (const url of ["chat", "s/open", "https://board.example.test/pier/1"]) await run("notificationclick", { notification: { close: () => {}, data: { url } } });
  console.log(JSON.stringify({ names: Object.keys(handlers).sort(), shown, opened, focused }));
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_service_worker_shows_a_push_and_a_tap_opens_its_address():
    out = subprocess.run(["node", "-e", WORKER, str(STATIC / "sw.js")], capture_output=True, text=True, timeout=30, check=True).stdout
    got = json.loads(out)
    assert got["names"] == ["activate", "install", "notificationclick", "push"]
    title, options = got["shown"][0]
    assert title == "T" and options["body"] == "B" and options["tag"] == "sala-chat:x" and options["data"] == {"url": "s/x"} and options["renotify"] is True
    assert got["shown"][1][0] == "sala", "a push that cannot be read still shows"
    assert got["shown"][2][1]["silent"] is True and got["shown"][2][1]["renotify"] is False
    assert got["opened"] == ["https://sala.example.test/chat", "https://board.example.test/pier/1"] and got["focused"] == ["open"]


# ── the chat session: what the chat store holds for the owner ────────────────
@pytest.fixture
def stored(rig, monkeypatch):
    """The chat session read from the chat store (SALA_CHAT_FROM unset). The rig's clock is a fixed day, so the store's window is widened to keep its lines."""
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    root = rig.settings.sala_state_dir

    def put(kind: str, text: str, later: float = 0.5):
        ms = int((rig.clock + later) * 1000)
        if kind == "typed":
            CS.write_input(root, NAME, text, "web", ts_ms=ms)
        elif kind == "delivered":
            CS.write_input(root, NAME, text, "hook-prompt", ts_ms=ms)
        else:
            CS.write_reply(root, NAME, text, ts_ms=ms)

    rig.put = put
    rig.tick()      # the first read of the store: what is there now is not news
    return rig


def test_a_relayed_answer_the_transcript_hid_rings_once(stored):
    stored.put("typed", "any news?")
    stored.put("delivered", "Another Claude session sent a message:\nfrom: helper\n\nThe build finished.")
    stored.put("reply", "The build is green.")
    got = stored.tick()
    assert [(m["body"], m["url"]) for m in got] == [("The build is green.", "chat")]
    assert stored.tick() == [] and stored.tick(later=600) == []


def test_a_reply_to_sessions_only_rings_nothing(stored):
    stored.put("delivered", "Another Claude session sent a message:\nfrom: helper\n\nping")
    stored.put("reply", "[sessions only] Noted, nothing for the owner.")
    assert stored.tick() == []
    stored.put("reply", "[sessions only] Still nothing.")
    assert stored.tick() == []


def test_a_sent_message_rings_from_the_store_and_never_as_a_transcript_reply(stored):
    stored.put("typed", "is it done?")
    stored.typed("is it done?")      # a transcript the thread is drawn from, with no message of the sent words
    stored.hooks_passed()
    rid = CS.write_send(stored.settings.sala_state_dir, NAME, "Deploy done.", send="answer", owner="Rowan", ts_ms=int((stored.clock + 0.6) * 1000))[0]
    assert [(m["body"], m["url"]) for m in stored.tick()] == [("Deploy done.", f"chat?notice={quote(rid, safe='')}#m={quote(rid, safe='')}")]      # no transcript line is waited for
    assert stored.tick(later=600) == []


def _sends(stored, *messages):
    """Each (kind, words[, interim]) of `messages` sent by `sala chat send`, with a tick after each: the bodies rung."""
    rung = []
    for kind, words, *interim in messages:
        named = tuple(r["seq"] for r in CS.lines(stored.settings.sala_state_dir, NAME) if r.get("src") == "send")      # as other topics: one of them may wait
        CS.write_send(stored.settings.sala_state_dir, NAME, words, send=kind, interim=bool(interim), reason="writes fail" if kind == "urgent" else "", owner="Rowan",
                      ts_ms=int((stored.clock + 0.1) * 1000), other_topic=named)
        rung += [m["body"] for m in stored.tick()]
    return rung


def test_a_correction_rings_with_its_new_words(stored):
    stored.put("typed", "status?", later=0)
    assert _sends(stored, ("answer", "Answer A.")) == ["Answer A."]
    root = stored.settings.sala_state_dir
    shown = next(r["seq"] for r in CS.lines(root, NAME) if r.get("src") == "send")
    stored.put("typed", "and now?", later=0.2)
    rid = CS.write_send(root, NAME, "Answer B.", send="answer", owner="Rowan", ts_ms=int((stored.clock + 0.6) * 1000),
                        replaces=(shown,))[0]
    # the message keeps the line
    assert next(r for r in CS.lines(root, NAME) if r["id"] == rid)["body"].startswith("Correction to the answer of ")
    assert [m["body"] for m in stored.tick()] == ["Answer B."]


def test_an_answer_and_an_urgent_send_ring_and_a_waiting_one_does_not(stored):
    stored.put("typed", "status?", later=0)
    got = _sends(stored, ("answer", "Answer A."), ("answer", "Answer B."), ("urgent", "Urgent C."))
    assert got == ["Answer A.", "Urgent C."], got
    waiting = [r["id"] for r in CS.lines(stored.settings.sala_state_dir, NAME) if r["body"] == "Answer B."]
    SUP.add(stored.settings.sala_state_dir, waiting, stored.clock, key="released")
    assert stored.tick() == [] and stored.tick(later=600) == []      # the tap shows it; he is looking at it


@pytest.mark.parametrize("tapped", [False, True], ids=["shows", "tapped"])
def test_a_send_that_waits_behind_a_refused_reply_rings_when_it_shows(stored, tapped):
    stored.put("typed", "status?", later=0)
    stored.put("reply", "The build is green.", later=0.05)
    stored.tick()
    assert _sends(stored, ("answer", "Green, and deployed.")) == []      # it waits: nothing yet says the reply was sent back
    root = stored.settings.sala_state_dir
    if tapped:
        SUP.add(root, [r["id"] for r in CS.lines(root, NAME) if r["body"] == "Green, and deployed."], stored.clock, key="released")
        assert stored.tick() == []
    CS.void_last(root, NAME)      # the next Stop says the reply was refused
    assert [m["body"] for m in stored.tick()] == ([] if tapped else ["Green, and deployed."])
    assert stored.tick(later=600) == []


def test_news_never_rings(stored):
    stored.put("typed", "status?", later=0)
    assert _sends(stored, ("news", "A release went out.")) == []


@pytest.mark.parametrize("started", ["Another Claude session sent a message:\nfrom: helper\n\nThe build finished.", "<task-notification>done</task-notification>"],
                         ids=["peer", "notice"])
def test_a_send_rings_whatever_started_the_turn(stored, started):
    stored.put("delivered", started, later=0)
    assert _sends(stored, ("answer", "The build is green.")) == ["The build is green."]


def _send(stored, words, kind="answer", **declared) -> str:
    """One `sala chat send` of `words` just after the rig's clock: its line id."""
    return CS.write_send(stored.settings.sala_state_dir, NAME, words, send=kind, reason="writes fail" if kind == "urgent" else "", owner="Rowan",
                         ts_ms=int((stored.clock + 0.1) * 1000), **declared)[0]


def _seq(stored, rid) -> int:
    return next(r["seq"] for r in CS.lines(stored.settings.sala_state_dir, NAME) if r["id"] == rid)


def test_a_notice_still_out_takes_the_words_of_the_answer_that_replaced_it_without_sound(stored):
    stored.put("typed", "when is the deploy?", later=0)
    a = _send(stored, "Deploy at three.")
    [first] = stored.tick()
    _send(stored, "Deploy moved to five.", replaces=(_seq(stored, a),))      # it waits on its ready row: it rings nothing of its own
    got = stored.tick()
    assert [(m["body"], m["tag"], m.get("silent"), m["url"]) for m in got] == [("Deploy moved to five.", first["tag"], True, first["url"])]
    assert stored.tick() == [] and stored.tick(later=600) == []


def test_a_replacement_that_rings_is_not_sent_a_second_time(stored):
    stored.put("typed", "when is the deploy?", later=0)
    a = _send(stored, "Deploy at three.")
    stored.tick()
    b = _send(stored, "Deploy is off.", kind="urgent", replaces=(_seq(stored, a),))
    [got] = stored.tick()
    assert got["body"].endswith("Deploy is off.") and not got.get("silent") and got["url"] == f"chat?notice={quote(b, safe='')}#m={quote(b, safe='')}"
    assert stored.tick() == [] and stored.tick(later=600) == []


def test_two_replies_between_two_ticks_ring_once_and_a_later_one_rings_again(stored):
    stored.put("typed", "status?")
    stored.put("reply", "First part.", later=0.2)
    stored.put("reply", "Second part.", later=0.4)
    assert [m["body"] for m in stored.tick()] == ["Second part."]
    stored.put("reply", "One more thing.")
    assert [m["body"] for m in stored.tick()] == ["One more thing."]


def test_a_scheduled_turns_reply_follows_its_own_setting_in_the_store_path(stored):
    stored.put("delivered", "[scheduled-turn] morning report")
    stored.put("reply", "Report: all quiet.")
    stored.set(scheduled="off")
    assert stored.tick() == []
    stored.set(scheduled="on")
    stored.put("delivered", "[scheduled-turn] evening report")
    stored.put("reply", "Report: still quiet.")
    assert [(m["body"]) for m in stored.tick()] == ["Report: still quiet."]


@pytest.mark.parametrize("tool,given,body", [
    ("AskUserQuestion", QUESTION, "Which plan do we take?"),
    ("SendUserFile", {"files": ["/srv/demo/work/build_log.txt"], "caption": "The log of the build"}, "The log of the build"),
    ("SendUserFile", {"files": ["/srv/demo/work/chart.png"]}, "chart.png"),
])
def test_a_question_card_and_a_sent_file_ring_once_when_the_replies_come_from_the_store(stored, tool, given, body):
    stored.typed()
    stored.call(tool, given)
    assert [m["body"] for m in stored.tick()] == [body]
    assert stored.tick(later=600) == []


def test_an_api_errors_line_rings_once_when_the_replies_come_from_the_store(stored):
    stored.typed()
    stored._line({"type": "assistant", "isApiErrorMessage": True, "message": {"role": "assistant", "model": "<synthetic>", "stop_reason": "stop_sequence",
                                                                           "content": [{"type": "text", "text": "API Error: the service is overloaded"}]}})
    assert [m["body"] for m in stored.tick()] == ["API Error: the service is overloaded"]
    assert stored.tick(later=600) == []


def test_a_final_text_reply_rings_once_whether_the_transcript_or_the_store_line_comes_first(stored):
    stored.typed()
    stored.reply("All done.")
    stored.hooks_passed()
    assert [m["body"] for m in stored.tick()] == ["All done."]       # the store has no file yet: the transcript rings it
    stored.put("reply", "All done.")
    assert stored.tick() == [] and stored.tick(later=THREAD_PAST) == []     # the store line that comes after is no second ring


# ── one ring per message: across a restart, and as the transcript grows ──────
def test_a_peer_turns_quiet_reply_stays_quiet_when_the_transcript_grows_past_the_window_that_tells_its_turn(stored, monkeypatch):
    """The thread page holds 60 messages, the turn window only the newest bytes of the transcript: a message of the page whose turn has left the window is
    told by no turn, and was rung as a message of no turn once its turn's silence (a peer's plain reply) no longer held."""
    stored.delivered(PEER)
    stored.put("delivered", PEER, later=0.1)
    quiet = stored.reply("[for Rowan] The build is green, no action needed.")
    stored.put("reply", "[for Rowan] The build is green, no action needed.", later=0.2)
    stored.hooks_passed()
    assert stored.tick() == []
    for n in range(3):
        stored.typed("Question %d. " % n + "x" * 3000)
        stored.put("typed", "Question %d. " % n + "x" * 3000, later=0.1)
        stored.reply("Answer %d." % n)
        stored.put("reply", "Answer %d." % n, later=0.2)
        stored.hooks_passed()
    monkeypatch.setattr(CT, "WINDOW_FIRST", 8000)
    path = stored.transcript
    lines = CT._read_window(path, path.stat().st_size, CT.WINDOW_FIRST)
    seen = {r["uuid"] for t in CT.build_turns(lines) for r in t.replies}
    assert len(CT.build_turns(lines)) >= 2 and quiet not in seen, "the quiet reply's turn is out of the window the notifier reads"
    got = stored.tick()
    assert [m["body"] for m in got] == ["Answer 2."], "only the owner's newest reply rings; the quiet one never does"
    assert stored.tick(later=600) == []


def test_a_reply_rings_once_across_a_restart(stored):
    stored.typed()
    uid = stored.reply("All done.")
    stored.hooks_passed()
    assert [m["body"] for m in stored.tick()] == ["All done."]
    again = NF.Notifier(stored.settings, WP.Store(stored.settings.state_dir), NF.Presence(clock=lambda: stored.clock), now=lambda: stored.clock, grace=0)
    before = len(stored.service.got)
    stored.clock += 1
    again.tick([])
    stored.clock += 600
    again.tick([])
    assert len(stored.service.got) == before, "a reply the state on disk knows rings no second time"
    done = json.loads((stored.settings.state_dir / "push-state.json").read_text())["done"]
    assert uid in done


def test_the_done_record_outlives_the_read_window_of_the_chat_thread(stored):
    """An id leaves the record only after the notifier would no longer look at the message (older than the floor), never before."""
    stored.typed()
    uid = stored.reply("All done.")
    stored.hooks_passed()
    stored.tick()
    stored.tick(later=NF.MAX_AGE_S - 600)
    assert uid in json.loads((stored.settings.state_dir / "push-state.json").read_text())["done"]
    assert stored.tick() == []


def test_a_reply_push_names_its_message_in_its_payload_and_its_link(stored):
    stored.typed()
    uid = stored.reply("All done.")
    stored.hooks_passed()
    got = stored.tick()
    assert [(m["id"], m["url"]) for m in got] == [(uid, f"chat?notice={uid}#m={uid}")]


def test_a_reply_the_store_rings_names_the_threads_message(stored):
    stored.typed()
    stored.put("typed", "status?", later=0.1)
    uid = stored.reply("The build is green.")
    stored.put("reply", "The build is green.", later=0.2)
    stored.hooks_passed()
    got = stored.tick()
    assert [(m["body"], m["id"], m["url"]) for m in got] == [("The build is green.", uid, f"chat?notice={uid}#m={uid}")]


# ── the ring rule of a store reply is main's table (notify.Notifier._store_rings) ──
PEER = "Another Claude session sent a message:\nfrom: helper\n\nThe build finished."


def test_a_reply_of_a_turn_the_owner_typed_rings(stored):
    stored.put("typed", "is the build done?")
    stored.put("reply", "Yes, it is done.")
    assert [m["body"] for m in stored.tick()] == ["Yes, it is done."]


def test_a_scheduled_turns_reply_rings(stored):
    stored.put("delivered", "[scheduled-turn] morning report")
    stored.put("reply", "Report: all quiet.")
    assert [m["body"] for m in stored.tick()] == ["Report: all quiet."]


def test_a_plain_reply_of_a_turn_a_peer_started_rings_nothing_and_still_counts(stored):
    stored.put("delivered", PEER)
    stored.put("reply", "[for Rowan] The build is green, no action needed.")
    assert stored.tick() == []
    assert CU.store_count_since(stored.settings.sala_state_dir, NAME, 0) == 1


def test_an_urgent_reply_of_a_turn_a_peer_started_rings(stored):
    stored.put("delivered", PEER)
    stored.put("reply", "[for Rowan] urgent: the disk is full.")
    assert len(stored.tick()) == 1


def test_a_message_delivered_into_a_turn_the_owner_typed_does_not_make_it_a_peers_turn(stored):
    stored.put("typed", "is the build done?", later=0.1)
    stored.put("delivered", PEER, later=0.2)
    stored.put("reply", "Yes, the build is done.", later=0.3)
    assert [m["body"] for m in stored.tick()] == ["Yes, the build is done."]


def test_the_owner_speaking_into_a_peers_turn_makes_it_theirs(stored):
    stored.put("delivered", PEER, later=0.1)
    stored.put("typed", "tell me more", later=0.2)
    stored.put("reply", "The build had 3 steps.", later=0.3)
    assert len(stored.tick()) == 1


def test_a_store_that_cannot_be_read_hands_the_tick_to_the_transcript_and_says_so_once(stored, caplog):
    root = stored.settings.sala_state_dir
    d = CS._dir(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{NAME}.jsonl").mkdir()          # a store that cannot be opened
    stored.typed()
    with caplog.at_level(logging.WARNING):
        got = said(stored, "All done.") + stored.tick(later=THREAD_PAST) + stored.tick()
    assert [m["body"] for m in got] == ["All done."]
    assert len([r for r in caplog.records if "chat store could not be read" in r.getMessage()]) == 1
    assert stored.tick(later=600) == []


# ── the store's ring rule is the transcript's: one table, run through both ──
TASK = "<task-notification><summary>Background command finished</summary></task-notification>"
SCHEDULED = "[scheduled-turn] morning report"
URGENT = "[for Rowan] urgent: the disk is full."
RUNG = "the disk is full."         # what its push says: the mark is cut
FEEDBACK = "Stop hook feedback:\nsay it again"
# (what is said and written, what rings): ("typed" | "peer" | "feedback" | "reply", text); one tick at the end
ROWS = {
    "typed reply": ([("typed", "status?"), ("reply", "Done.")], ["Done."]),
    "peer plain": ([("peer", PEER), ("reply", "The build is green.")], []),
    "peer urgent": ([("peer", PEER), ("reply", URGENT)], [RUNG]),
    "peer for owner plain": ([("peer", PEER), ("reply", "[for Rowan] The build is green, no action needed.")], []),
    "urgent for another name": ([("peer", PEER), ("reply", "[for Mara] urgent: the disk is full.")], []),
    "urgent too short": ([("peer", PEER), ("reply", "[for Rowan] urgent: no")], []),
    "urgent on the second line": ([("peer", PEER), ("reply", "Checked.\n[for Rowan] urgent: the disk is full.")], []),
    "task plain": ([("peer", TASK), ("reply", "The command finished.")], []),
    "task urgent": ([("peer", TASK), ("reply", URGENT)], [RUNG]),
    "stackshot plain": ([("peer", "[stackshot message] from board-x\n\nnote"), ("reply", "Noted.")], []),
    "peer then typed": ([("peer", PEER), ("reply", "Plain."), ("typed", "and?"), ("reply", "Answer.")], ["Answer."]),
    "typed then peer": ([("typed", "and?"), ("reply", "Answer."), ("peer", PEER), ("reply", "Plain.")], ["Answer."]),
    "scheduled plain": ([("peer", SCHEDULED), ("reply", "Report: all quiet.")], ["Report: all quiet."]),
    "scheduled then closed": ([("peer", SCHEDULED), ("reply", "Report: all quiet."), ("peer", PEER), ("reply", "Plain.")], ["Report: all quiet."]),
    "split replies": ([("typed", "status?"), ("reply", "First."), ("reply", "Second.")], ["Second."]),
    "many between ticks": ([("typed", "a?"), ("reply", "One."), ("typed", "b?"), ("reply", "Two."), ("typed", "c?"), ("reply", "Three.")], ["Three."]),
    "hook feedback after a peer turn then plain": ([("peer", PEER), ("reply", "Plain."), ("feedback", FEEDBACK), ("reply", "Plain again.")], []),
    "reply with no input line after a peer turn": ([("peer", PEER), ("reply", "Plain."), ("reply", "Plain too.")], []),
    "scheduled with a from header": ([("peer", "from: helper\n[scheduled-turn] morning report"), ("reply", "Report: all quiet.")], ["Report: all quiet."]),
    "scheduled with a stackshot header": ([("peer", "[stackshot message] from board-x\n[scheduled-turn] morning report"), ("reply", "Report: all quiet.")], ["Report: all quiet."]),
    "scheduled with sala's mark": ([("sala", "<!-- sala --> [scheduled-turn] morning report"), ("reply", "Report: all quiet.")], ["Report: all quiet."]),
    "sessions only in a typed turn": ([("typed", "status?"), ("reply", "[sessions only] Filed.")], ["[sessions only] Filed."]),
}


def _run_row(rig, steps, mode):
    root = rig.settings.sala_state_dir
    for kind, text in steps:
        if mode == "transcript":
            if kind == "typed":
                rig.typed(text)
            elif kind == "reply":
                rig.reply(text)
                rig.hooks_passed()
            elif kind == "feedback":
                rig.refused()
            else:
                rig.delivered(text)
        elif kind in ("typed", "reply"):
            rig.put(kind, text)
        else:
            rig.put("delivered", text)
    return [m["body"] for m in rig.tick(later=THREAD_PAST)]


@pytest.mark.parametrize("mode", ["transcript", "store"])
@pytest.mark.parametrize("row", list(ROWS))
def test_the_store_rings_what_the_transcript_rings(row, mode, request):
    rig = request.getfixturevalue("chat" if mode == "transcript" else "stored")
    steps, rings = ROWS[row]
    assert _run_row(rig, steps, mode) == rings


def test_an_urgent_reply_written_while_the_store_cannot_be_read_rings_once_when_it_can_again(stored):
    root = stored.settings.sala_state_dir
    path = CS._dir(root) / f"{NAME}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to("/srv/none/store.jsonl")                      # a store that cannot be read
    assert stored.tick() == []
    path.unlink()
    CS.write_input(root, NAME, PEER, "hook-prompt", ts_ms=int((stored.clock + 0.5) * 1000))
    CS.write_reply(root, NAME, URGENT, ts_ms=int((stored.clock + 0.6) * 1000))   # the store is whole again
    assert [m["body"] for m in stored.tick()] == [RUNG]
    assert stored.tick() == [] and stored.tick(later=600) == []


def test_the_first_read_of_a_store_after_a_deploy_rings_an_urgent_reply_nobody_rang_once(rig, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    root = rig.settings.sala_state_dir
    ms = int(rig.clock * 1000)
    CS.write_input(root, NAME, PEER, "hook-prompt", ts_ms=ms + 500)
    CS.write_reply(root, NAME, URGENT, ts_ms=ms + 600)
    assert [m["body"] for m in rig.tick()] == [RUNG]
    assert rig.tick() == [] and rig.tick(later=600) == []


def test_the_first_read_of_a_store_after_a_deploy_does_not_ring_again_what_the_transcript_rang(rig, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setenv("SALA_CHAT_FROM", "transcript")
    rig.typed("status?")
    rig.reply("Done.")
    rig.hooks_passed()
    assert [m["body"] for m in rig.tick(later=THREAD_PAST)] == ["Done."]
    root = rig.settings.sala_state_dir
    ms = int((rig.clock - THREAD_PAST) * 1000)                    # when the transcript's reply was written
    CS.write_input(root, NAME, "status?", "web", ts_ms=ms)
    CS.write_reply(root, NAME, "Done.", ts_ms=ms + 2000)         # the Stop hook's line, a moment after the transcript's
    monkeypatch.delenv("SALA_CHAT_FROM")
    assert rig.tick() == [] and rig.tick(later=600) == []


def test_a_stop_hook_feedback_line_of_a_peers_turn_does_not_make_the_next_plain_reply_ring(stored):
    stored.put("delivered", PEER)
    stored.put("reply", "Plain.")
    stored.put("delivered", FEEDBACK)                  # written as the terminal's own input, the way the real writer does
    stored.put("reply", "Plain again.")
    assert stored.tick() == []
    rows = [json.loads(ln) for ln in (CS._dir(stored.settings.sala_state_dir) / f"{NAME}.jsonl").read_text().splitlines()]
    assert any(r["from"] == "user" and r["body"].startswith("Stop hook feedback:") for r in rows)       # the premise: the writer stores it as the owner's


# ── the real order of a refused reply: the store line is ok until the next Stop voids it ──
class Both:
    """One chat session written the way the real hooks write it: the transcript line first, the store line after.
    `mode` picks which of the two the notifier reads; the events and the ticks are the same."""

    def __init__(self, rig, mode, monkeypatch):
        self.rig, self.mode = rig, mode
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
        if mode == "transcript":
            monkeypatch.setenv("SALA_CHAT_FROM", "transcript")
        else:
            monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
            monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
        self.root = rig.settings.sala_state_dir
        self.last = None
        rig.tick()

    def _ms(self):
        return int((self.rig.clock + 0.5) * 1000)

    def typed(self, text="status?"):
        self.rig.typed(text)
        CS.write_input(self.root, NAME, text, "web", ts_ms=self._ms())

    def delivered(self, text):
        self.rig.delivered(text)
        CS.write_input(self.root, NAME, text, "hook-prompt", ts_ms=self._ms())

    def reply(self, text):
        if self.last == "reply":
            CS.void_last(self.root, NAME)            # the next Stop runs with stop_hook_active and voids the refused one
        self.rig.reply(text)
        CS.write_reply(self.root, NAME, text, ts_ms=self._ms())
        self.last = "reply"

    def passed(self):
        self.rig.hooks_passed()

    def refused(self):
        self.rig.refused()
        CS.write_input(self.root, NAME, "Stop hook feedback:\nsay it again", "hook-prompt", ts_ms=self._ms())
        self.last = "feedback"

    def tick(self, later=1.0):
        return [m["body"] for m in self.rig.tick(later=later)]


@pytest.fixture(params=["transcript", "store"])
def both(request, rig, monkeypatch):
    return Both(rig, request.param, monkeypatch)


def test_a_reply_a_stop_hook_refused_rings_nothing_until_the_retry_on_either_path(both):
    both.typed()
    both.reply("First try.")
    assert both.tick() == []
    both.refused()
    assert both.tick() == []
    both.reply("Second try.")
    assert both.tick() == []
    both.passed()
    assert both.tick() == ["Second try."]
    assert both.tick(later=THREAD_PAST) == []


def test_an_urgent_peer_reply_a_stop_hook_refused_rings_nothing_until_the_retry_on_either_path(both):
    both.delivered(PEER)
    both.reply(URGENT)
    assert both.tick() == []
    both.refused()
    assert both.tick() == []
    both.reply(URGENT)
    both.passed()
    assert both.tick() == [RUNG]
    assert both.tick(later=THREAD_PAST) == []


def test_a_reply_whose_stop_hooks_passed_rings_before_a_later_refusal_on_either_path(both):
    both.typed()
    both.reply("First try.")
    both.passed()
    assert both.tick() == ["First try."]
    both.refused()
    both.reply("Second try.")
    both.passed()
    assert both.tick() == ["Second try."]


def test_what_the_transcript_rang_is_not_rung_again_when_the_store_is_read_again_after_it_failed(both):
    if both.mode == "transcript":
        pytest.skip("the store path only")
    rig = both.rig
    path = CS._dir(both.root) / f"{NAME}.jsonl"
    both.delivered(PEER)
    both.reply(URGENT)
    both.passed()
    saved = path.read_bytes()
    path.unlink()
    path.symlink_to("/srv/none/store.jsonl")                      # the store cannot be read: the transcript path rings
    assert both.tick() == [RUNG]
    path.unlink()
    path.write_bytes(saved)                                       # the store is whole again
    assert both.tick() == [] and both.tick(later=THREAD_PAST) == []


# ── a store that cannot be read, or that is not there, between two ticks ─────
@pytest.fixture
def stored_both(rig, monkeypatch):
    return Both(rig, "store", monkeypatch)


def _break(both):
    """The store file replaced by a link to nothing (a file that is there and cannot be read); the bytes it held are returned for healing."""
    path = CS._dir(both.root) / f"{NAME}.jsonl"
    saved = path.read_bytes()
    path.unlink()
    path.symlink_to("/srv/none/store.jsonl")
    return path, saved


def _heal(path, saved):
    path.unlink()
    path.write_bytes(saved)


def _say(both, kind):
    if kind == "typed":
        both.typed()
        both.reply("A.")
        return "A."
    both.delivered(PEER)
    both.reply(URGENT)
    return RUNG


@pytest.mark.parametrize("kind", ["typed", "urgent"])
def test_a_reply_rung_from_the_store_is_not_rung_again_when_the_store_cannot_be_read(stored_both, kind):
    both = stored_both
    body = _say(both, kind)
    both.passed()
    assert both.tick() == [body]
    path, saved = _break(both)
    assert both.tick() == [] and both.tick(later=THREAD_PAST) == []


@pytest.mark.parametrize("kind", ["typed", "urgent"])
def test_a_reply_the_transcript_rang_while_the_store_could_not_be_read_is_not_rung_when_it_can(stored_both, kind):
    both = stored_both
    body = _say(both, kind)
    both.passed()
    path, saved = _break(both)                         # unreadable before the reply is rung at all
    assert both.tick() == [body]
    _heal(path, saved)
    assert both.tick() == [] and both.tick(later=THREAD_PAST) == []


@pytest.mark.parametrize("kind", ["typed", "urgent"])
def test_a_store_that_breaks_and_heals_gives_one_ring_in_all(stored_both, kind):
    both = stored_both
    body = _say(both, kind)
    both.passed()
    rung = both.tick()
    path, saved = _break(both)
    rung += both.tick()
    _heal(path, saved)
    rung += both.tick() + both.tick(later=THREAD_PAST)
    assert rung == [body]


@pytest.mark.parametrize("kind", ["typed", "urgent"])
def test_a_reply_with_no_store_file_rings_from_the_transcript_in_store_mode(rig, monkeypatch, kind):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    rig.tick()
    if kind == "typed":
        rig.typed()
        rig.reply("A.")
    else:
        rig.delivered(PEER)
        rig.reply(URGENT)
    rig.hooks_passed()
    assert not (CS._dir(rig.settings.sala_state_dir) / f"{NAME}.jsonl").exists()
    assert [m["body"] for m in rig.tick()] == ["A." if kind == "typed" else RUNG]
    assert rig.tick() == [] and rig.tick(later=THREAD_PAST) == []


def test_a_store_file_that_appears_after_the_transcript_rang_the_reply_rings_nothing_more(rig, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    rig.tick()
    rig.typed()
    rig.reply("A.")
    rig.hooks_passed()
    assert [m["body"] for m in rig.tick(later=THREAD_PAST)] == ["A."]       # no store file: the transcript rings
    root = rig.settings.sala_state_dir
    ms = int((rig.clock - THREAD_PAST) * 1000)
    CS.write_input(root, NAME, "what is left to do?", "web", ts_ms=ms)
    CS.write_reply(root, NAME, "A.", ts_ms=ms + 2000)                       # the store file appears with the same reply
    assert rig.tick() == [] and rig.tick(later=THREAD_PAST) == []


def test_a_reply_notification_is_tagged_by_the_session_id_so_a_rename_replaces_it(tmp_path):
    from types import SimpleNamespace
    from sala_web.notify import Notifier
    notifier = SimpleNamespace(settings=SimpleNamespace(sala_state_dir=tmp_path))
    before = Notifier._reply_event(notifier, SimpleNamespace(name="old-name", agent_id="a1b2c3d4e5f6"), "reply", "u1", "text")
    after = Notifier._reply_event(notifier, SimpleNamespace(name="new-name", agent_id="a1b2c3d4e5f6"), "reply", "u2", "text")
    assert before["tag"] == after["tag"] == "sala-chat:a1b2c3d4e5f6"
    assert Notifier._reply_event(notifier, SimpleNamespace(name="solo", agent_id=None), "reply", "u3", "text")["tag"] == "sala-chat:solo"   # no registry row: the name


WORKER_TAP = r"""
const handlers = {}, posted = [], opened = [], focused = [];
const open = process.argv[2] === "open";
const windows = open ? [{ url: "https://sala.example.test/chat", focus: () => focused.push("chat"), postMessage: (m) => posted.push(m) }] : [];
globalThis.self = {
  addEventListener: (name, f) => { handlers[name] = f; },
  skipWaiting: () => {},
  registration: { scope: "https://sala.example.test/", showNotification: async () => {} },
  clients: { claim: async () => {}, matchAll: async () => windows, openWindow: async (u) => opened.push(u) },
};
require(process.argv[1]);
const run = async (name, event) => { let p; handlers[name]({ ...event, waitUntil: (x) => { p = x; } }); await p; };
(async () => {
  await run("notificationclick", { notification: { close: () => {}, data: { url: "chat#m=abc-1", id: "abc-1" } } });
  console.log(JSON.stringify({ posted, opened, focused }));
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_tap_with_a_message_id_posts_the_open_window_and_brings_it_forward():
    out = subprocess.run(["node", "-e", WORKER_TAP, str(STATIC / "sw.js"), "open"], capture_output=True, text=True, timeout=30, check=True).stdout
    got = json.loads(out)
    assert got == {"posted": [{"source": "sala", "kind": "open-message", "url": "chat#m=abc-1", "id": "abc-1"}], "opened": [], "focused": ["chat"]}


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_tap_with_a_message_id_and_no_open_window_opens_the_full_link():
    out = subprocess.run(["node", "-e", WORKER_TAP, str(STATIC / "sw.js"), "none"], capture_output=True, text=True, timeout=30, check=True).stdout
    assert json.loads(out) == {"posted": [], "opened": ["https://sala.example.test/chat#m=abc-1"], "focused": []}


def test_each_reply_notice_links_to_another_document(tmp_path):
    """The Android app loads a tapped link and waits for the page: a link that differs from the open page by its fragment alone loads none."""
    from types import SimpleNamespace
    notifier = SimpleNamespace(settings=SimpleNamespace(sala_state_dir=tmp_path))
    s = SimpleNamespace(name="solo", agent_id="a1b2c3d4e5f6")
    links = [NF.render([NF.Notifier._reply_event(notifier, s, "reply", uid, "text", uid)], "line", "en")["url"] for uid in ("u1", "u2")]
    documents = [link.partition("#")[0] for link in links]
    assert len({*documents, "s/a1b2c3d4e5f6"}) == 3, links
    assert [link.partition("#")[2] for link in links] == ["m=u1", "m=u2"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
@pytest.mark.parametrize("at", ["chat", "chat?notice=old"])
def test_a_tap_on_a_reply_notice_focuses_the_chat_window_whatever_notice_opened_it(at):
    script = WORKER_TAP.replace("https://sala.example.test/chat\"", f"https://sala.example.test/{at}\"").replace('"chat#m=abc-1"', '"chat?notice=abc-1#m=abc-1"')
    out = subprocess.run(["node", "-e", script, str(STATIC / "sw.js"), "open"], capture_output=True, text=True, timeout=30, check=True).stdout
    got = json.loads(out)
    assert got["opened"] == [] and got["focused"] == ["chat"] and got["posted"][0]["url"] == "chat?notice=abc-1#m=abc-1"


def test_the_page_reads_a_pushed_link_against_its_base_not_the_address_it_is_on():
    """A link is relative to the app's root (`chat#m=..`, `s/<id>#m=..`); a session's page sits a folder below it, where the address would turn it into /s/chat."""
    page = (STATIC / "app.js").read_text(encoding="utf-8")
    line = next(ln for ln in page.splitlines() if "SalaAddress.read(new URL(String(d.url" in ln)
    assert "document.baseURI" in line and "location.href" not in line


# ── the board's proxy ────────────────────────────────────────────────────────
PROXY_KEY = "fake-key-for-tests-0003"


def through_the_proxy(chat_at_root: bool) -> dict:
    """The headers of a write as the board's proxy passes it on: the browser's Host and Origin are replaced by this server's own name, the proxy
    adds the owner, its key and the prefix (and the chat-root mark while its pages are at the root)."""
    return {"Host": "sala.example.test", "Origin": "https://sala.example.test", "X-Forwarded-User": "owner@example.test",
            "X-Stackshot-Proxy-Key": PROXY_KEY, "X-Forwarded-Prefix": "/sessions", **({"X-Forwarded-Chat-Root": "1"} if chat_at_root else {})}


@pytest.fixture
def behind_a_board(client, tmp_path, monkeypatch):
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text(PROXY_KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    monkeypatch.setenv("SALA_BOARD_URL", "https://board.example.test")
    return client[0]


def subscribe_with(c, headers: dict, app: bool):
    r = c.post("/api/push/subscribe", json={"subscription": browser_json(), **({"app": True} if app else {})}, headers=headers)
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("chat_at_root", [False, True])
@pytest.mark.parametrize("app", [False, True])
def test_a_page_behind_the_boards_proxy_gets_the_framed_address(behind_a_board, rig, app, chat_at_root):
    subscribe_with(behind_a_board, through_the_proxy(chat_at_root), app)
    assert [s.get("framed", True) for s in rig.store.subscriptions()] == [True]


def test_another_origin_is_unframed_until_it_subscribes_through_the_proxy(behind_a_board, rig):
    direct = {k: v for k, v in through_the_proxy(True).items() if k not in ("X-Stackshot-Proxy-Key", "X-Forwarded-User")}
    subscribe_with(behind_a_board, direct, app=True)
    assert [s.get("framed", True) for s in rig.store.subscriptions()] == [False], "no key: the forwarded headers alone prove nothing"
    subscribe_with(behind_a_board, through_the_proxy(True), app=True)
    assert [s.get("framed", True) for s in rig.store.subscriptions()] == [True], "the record marked before is replaced"
