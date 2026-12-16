"""Which client the owner's message was sent from (clientkind.py), kept on the request ledger and told to the session.

Held here:
  - client_from_user_agent names the three kinds (PC web, mobile web, the Android app with its version) and `unknown`, from User-Agent strings of real
    requests (the sign-in access log of a live install: a PC Chrome, an Android Chrome, an iPhone Safari; the app's string is the Android Chrome one with the
    ` salaapp/0.5.2` token the app appends, as web/tests/test_v3_app_version_ui.py has it);
  - a send from a known client types the message with one `sent from:` line after it, the page's copy of the message has no such line, and the ledger row
    carries the client (kind, version, label, a User-Agent cut to 200 characters; no address, cookie or token);
  - an unknown client, a slash command and a `!` command are typed as they were;
  - the ledger rows of today (no `client`) still fold, and tools/ledger_replay.py still runs on them.
All words and names are invented; the User-Agent strings are real."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from sala_web import chatledger as LG
from sala_web import clientkind as CK
from sala_web import outbox as OB
from sala_web import tz as TZ
from helpers_outbox_send import NAME as SEND_NAME, env, until                  # noqa: F401  (env is a fixture)

PC = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
ANDROID = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.2 Mobile/15E148 Safari/604.1"
APP = ANDROID + " salaapp/0.5.2"
TOOLS = Path(__file__).resolve().parent.parent / "tools"


def test_the_android_app_is_told_by_its_token_and_names_its_version():
    c = CK.client_from_user_agent(APP)
    assert (c["kind"], c["app_version"], c["label"]) == ("android-app", "0.5.2", "Android app 0.5.2")
    assert c["ua"] == APP


def test_an_android_chrome_without_the_token_is_mobile_web_and_has_no_app_version():
    c = CK.client_from_user_agent(ANDROID)
    assert (c["kind"], c["app_version"], c["label"]) == ("mobile-web", None, "mobile web (Chrome, Android)")


def test_an_iphone_safari_is_mobile_web():
    c = CK.client_from_user_agent(IPHONE)
    assert (c["kind"], c["label"]) == ("mobile-web", "mobile web (Safari, iOS)")


def test_a_windows_chrome_is_pc_web():
    c = CK.client_from_user_agent(PC)
    assert (c["kind"], c["app_version"], c["label"]) == ("pc-web", None, "PC web (Chrome, Windows)")


@pytest.mark.parametrize("ua", [None, "", "   ", "curl/8.5.0", "python-httpx/0.27", "testclient"])
def test_no_user_agent_or_a_script_is_unknown(ua):
    c = CK.client_from_user_agent(ua)
    assert (c["kind"], c["app_version"], c["label"]) == ("unknown", None, "unknown client")


def test_the_web_build_the_page_sends_joins_the_label_and_a_bad_one_is_dropped():
    c = CK.client_from_user_agent(PC, "r123-abc")
    assert c["web_build"] == "r123-abc" and c["label"] == "PC web (Chrome, Windows), web build r123-abc"
    for bad in ("", "x y", "<b>", "a" * 41):
        got = CK.client_from_user_agent(PC, bad)
        assert "web_build" not in got and "web build" not in got["label"]


def test_the_user_agent_kept_is_cut_to_200_characters_with_no_control_characters():
    c = CK.client_from_user_agent(PC + " x" * 300 + "\x00\n")
    assert len(c["ua"]) <= CK.UA_MAX and "\x00" not in c["ua"] and "\n" not in c["ua"]


def test_stamp_and_unstamp_round_trip_and_never_stamp_twice():
    c = CK.client_from_user_agent(APP)
    s = CK.stamp("made up words", c)
    assert s == "made up words\n\n<system-reminder>sent from: Android app 0.5.2</system-reminder>"
    assert CK.unstamp(s) == "made up words" and CK.stamp(s, c) == s
    assert OB.norm_text(s) == OB.norm_text("made up words")


# ---------- the send ----------

def post(env, ua, text="made up words", build=None, **kw):
    headers = {"User-Agent": ua, **({"X-Sala-Build": build} if build else {})}
    return env.client.post(f"/api/outbox/{SEND_NAME}", json={"text": text, **kw}, headers=headers)


def ledger_open(env):
    rows = LG.rows(env.settings.sala_state_dir, int(time.time() * 1000), zone=TZ.zone())
    return [r for r in rows if r["id"].startswith("o:")]


@pytest.fixture
def chat_env(env, monkeypatch):                                          # noqa: F811
    monkeypatch.setenv("SALA_CHAT_SESSION", SEND_NAME)
    return env


@pytest.mark.parametrize("ua,label", [(APP, "Android app 0.5.2"), (ANDROID, "mobile web (Chrome, Android)"), (PC, "PC web (Chrome, Windows)")])
def test_a_send_from_a_known_client_types_one_sent_from_line_after_the_message(chat_env, ua, label):
    r = post(chat_env, ua)
    assert r.status_code == 200, r.text
    assert chat_env.pane.submitted == [f"made up words\n\n<system-reminder>sent from: {label}</system-reminder>"]
    assert r.json()["message"]["text"] == "made up words"                   # the page never sees the line
    assert [m["text"] for m in chat_env.msgs()] == ["made up words"]


def test_the_ledger_row_of_a_send_carries_the_client(chat_env):
    assert post(chat_env, APP, build="r9-test").status_code == 200
    [row] = ledger_open(chat_env)
    c = row["client"]
    assert (c["kind"], c["app_version"], c["web_build"]) == ("android-app", "0.5.2", "r9-test")
    assert c["label"] == "Android app 0.5.2, web build r9-test" and c["ua"] == APP and len(c["ua"]) <= 200
    assert set(c) == {"kind", "app_version", "label", "ua", "web_build"}   # no address, cookie or token
    assert row["h"] == LG.text_hash("made up words")                       # joins the transcript line, which holds the line's text cut as the page shows it


def test_an_unknown_client_is_recorded_and_the_message_is_typed_as_it_was(chat_env):
    assert post(chat_env, "curl/8.5.0").status_code == 200
    assert chat_env.pane.submitted == ["made up words"]
    [row] = ledger_open(chat_env)
    assert row["client"]["kind"] == "unknown"


def test_a_slash_command_is_typed_as_it_was(chat_env):
    assert post(chat_env, APP, text="/compact").status_code == 200
    assert chat_env.pane.submitted == ["/compact"]


def test_a_bang_command_is_refused_here_as_before_and_nothing_is_typed(chat_env):
    assert post(chat_env, APP, text="!ls").status_code == 400
    assert chat_env.pane.submitted == []


def test_an_edit_types_the_new_text_with_the_line_of_the_edit(chat_env):
    chat_env.pane.mode = "dialog"
    first = post(chat_env, PC).json()["message"]
    r = chat_env.client.post(f"/api/outbox/{SEND_NAME}/{first['id']}/edit", json={"text": "other made up words"}, headers={"User-Agent": APP})
    assert r.status_code == 200 and r.json()["message"]["text"] == "other made up words"
    chat_env.pane.mode = "idle"
    assert until(lambda: chat_env.pane.submitted)
    assert chat_env.pane.submitted == ["other made up words\n\n<system-reminder>sent from: Android app 0.5.2</system-reminder>"]


# ---------- rows of today ----------

def test_a_row_with_no_client_still_folds_and_the_replay_tool_still_runs_on_it(tmp_path):
    root = tmp_path / "state"
    now = int(time.time() * 1000)
    day = LG.RC.day_of(now, TZ.zone())
    d = root / "chat-record" / "ledger"
    d.mkdir(parents=True)
    old = {"kind": "open", "id": "o:aaaa", "ts": now - 1000, "src": "web", "session": "me", "h": "0123456789ab", "c": "ba9876543210"}
    (d / f"{day}.jsonl").write_text(json.dumps(old) + "\n")
    LG.append(root, [LG.event("open", "o:bbbb", now, src="web", session="me", client=CK.client_from_user_agent(APP))], TZ.zone())
    rows = {r["id"]: r for r in LG.rows(root, now, zone=TZ.zone())}
    assert "client" not in rows["o:aaaa"] and rows["o:bbbb"]["client"]["label"] == "Android app 0.5.2"
    (root / "chat-record").mkdir(exist_ok=True)
    out = subprocess.run([sys.executable, str(TOOLS / "ledger_replay.py"), "--state-dir", str(root), "--day", day], capture_output=True, text=True, timeout=60)
    assert out.returncode in (0, 1) and "Traceback" not in out.stderr, out.stderr[-600:]


def test_a_stamp_inside_a_folded_paste_wrapper_is_still_taken_off():
    wrapped = '<pasted_content id="1">hello\n\n<system-reminder>sent from: PC web (Chrome, Linux)</system-reminder></pasted_content>'
    assert OB.norm_text(wrapped) == OB.norm_text("hello") == "hello"


@pytest.mark.parametrize("text, want", [
    ('a<pasted_content id="1">b</pasted_content>c', "a b c"),
    ('see:<pasted_content id="2">x</pasted_content>', "see: x"),
    ('<pasted_content id="3">lead</pasted_content> then more', "lead then more"),
    ('<pasted_content id="4">\nline one\n\nline two\n</pasted_content>\nafter', "line one line two after"),
    ("plain  text\twith   spaces", "plain text with spaces"),
    ('two <pasted_content>p</pasted_content><pasted_content id="5">q</pasted_content>r', "two p q r"),
])
def test_norm_text_of_an_unstamped_message_is_what_it_always_was(text, want):
    assert OB.norm_text(text) == want
    assert OB.norm_text(want) == want
