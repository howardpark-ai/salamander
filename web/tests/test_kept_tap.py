"""A tap on another machine's session that meets a restart is kept and asked again, and never carried out twice
(static/address.js, run in node on a clock of its own). All values are invented."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ADDRESS_JS = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static" / "address.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node is not installed")

# `answers` are taken in order and the last one stays: [status, body], or "drop" for a connection error
HARNESS = """
const vm = require("vm"), code = require("fs").readFileSync(%s, "utf8");
const run = async ({ url, init, answers, chatFar }) => {
  let clock = 0, asked = 0;
  const said = [];
  const real = async () => {
    asked++;
    const a = answers.length > 1 ? answers.shift() : answers[0];
    if (a === "drop") throw new TypeError("connection");
    return new Response(JSON.stringify(a[1]), { status: a[0] });
  };
  const window = { fetch: real }, location = new URL("https://sala.example.test/");
  const tag = { href: location.href }, document = { querySelector: () => tag, baseURI: tag.href };
  const history = { state: null, replaceState() {}, pushState() {} };
  vm.runInNewContext(code, { window, document, location, history, URL, Map, Response, TypeError,
    Date: { now: () => clock }, setTimeout: (fn, ms) => { clock += ms; queueMicrotask(fn); } });
  window.SalaHost.opening = (on) => said.push(on);
  window.SalaHost.chatFar = () => !!chatFar;
  let status = 0, body = null;
  try { const r = await window.fetch(url, init); status = r.status; body = await r.json(); } catch { status = -1; }
  return { status, body, asked, said, clock };
};
run(%s).then((got) => console.log(JSON.stringify(got)));
"""

VERSION = [502, {"why": "version"}]
UNREACHABLE = [502, {"why": "unreachable"}]
UNKNOWN = [502, {"why": "unknown"}]
OK = [200, {"ok": True}]
CHANGED = [409, {"changed": True}]


def tap(path, *answers, body=None, chat_far=False, **init):
    if body is not None:
        init |= {"method": "POST", "body": json.dumps(body)}
    case = {"url": path, "init": init, "answers": list(answers), "chatFar": chat_far}
    script = HARNESS % (json.dumps(str(ADDRESS_JS)), json.dumps(case))
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


DIALOG = "api/s/5/dialog?host=vm-a"
SEND = "api/s/5/send?host=vm-a"


def test_a_tap_that_never_arrived_is_asked_again_and_says_opening_meanwhile():
    got = tap(DIALOG, VERSION, UNREACHABLE, OK, body={"key": "1"})
    assert (got["status"], got["asked"], got["said"]) == (200, 3, [True, False])


@pytest.mark.parametrize("answer", ["drop", UNKNOWN, [502, None]], ids=["connection", "lost", "gateway"])
def test_a_write_that_may_have_arrived_and_carries_no_id_is_not_asked_again(answer):
    for path in (DIALOG, SEND, "api/s/5/stop?host=vm-a"):
        got = tap(path, answer, OK, body={"text": "1"})
        assert (got["asked"], got["said"]) == (1, []), path


@pytest.mark.parametrize("path,body", [
    (SEND, {"text": "once", "sendId": "abcdef12"}),
    ("api/outbox/ada?host=vm-a", {"text": "once", "cid": "abcdef12"}),
    ("api/read?host=vm-a", {"name": "ada"}),
])
def test_a_write_the_receiver_remembers_is_asked_again_after_a_lost_answer(path, body):
    got = tap(path, "drop", UNKNOWN, OK, body=body)
    assert (got["status"], got["asked"]) == (200, 3)


def test_an_upload_is_posted_again_only_when_it_never_arrived():
    upload = "api/upload?host=vm-a"   # each one that arrives is stored, so a lost answer is not repeated
    for answer in ("drop", UNKNOWN):
        assert tap(upload, answer, OK, method="POST", body={})["asked"] == 1
    got = tap(upload, UNREACHABLE, OK, method="POST", body={})
    assert (got["status"], got["asked"]) == (200, 2)


def test_the_chat_s_reply_open_is_kept_only_where_the_chat_is_on_another_machine():
    far = tap("api/chat/open", "drop", OK, body={"uuid": "u1"}, chat_far=True)
    assert (far["status"], far["asked"]) == (200, 2)
    near = tap("api/chat/open", "drop", OK, body={"uuid": "u1"})
    assert (near["status"], near["asked"]) == (-1, 1)


def test_a_request_of_this_machine_and_a_poll_are_not_held():
    assert tap("api/s/5/dialog", UNREACHABLE, OK, body={"key": "1"})["asked"] == 1
    assert tap(DIALOG, UNREACHABLE, OK, poll=True)["asked"] == 1


def test_an_answer_that_the_thing_changed_is_not_asked_again():
    got = tap(DIALOG, CHANGED, OK, body={"key": "1"})
    assert (got["status"], got["asked"]) == (409, 1)


def test_after_twenty_seconds_the_error_stands():
    got = tap("api/s/5/transcript?host=vm-a", UNREACHABLE)
    assert (got["status"], got["body"]["why"], got["said"]) == (502, "unreachable", [True, False])
    assert got["asked"] > 5 and 15000 < got["clock"] <= 20000


def test_a_send_that_may_have_arrived_is_not_given_up_as_nothing_done():
    got = tap(SEND, UNKNOWN, UNREACHABLE, body={"text": "once", "sendId": "abcdef12"})
    assert (got["status"], got["body"]["why"]) == (502, "unknown")
