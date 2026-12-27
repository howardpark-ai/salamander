"""Said-vouch (vouch.py): the owner's typed messages in a front agent's transcript are told to the board, once, with their exact text and time.

A stand-in server on 127.0.0.1 stands for the board and a stand-in key script for the pass (formpass.py), so the real call path runs (address file, pass, POST) and nothing
reaches the network or the real endpoint. Transcripts are built in a temporary folder. Every server is closed and every folder removed when a test ends."""

from __future__ import annotations

import json
import logging
import stat
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from sala_web import vouch as V

PASS = "ssp_standin-pass-for-the-test"
NEW_PASS = PASS + "-1"             # the one traded after the first forget
NOW = 1_800_000_000.0                 # the test's clock, epoch seconds
WORDS = "please approve the quarterly budget for the lantern project"


class Board:
    def __init__(self):
        self.calls: list[tuple[str, str, dict]] = []      # path, bearer, body
        self.status = 200
        self.first: list[int] = []                        # statuses answered before `status`, one per call
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                outer.calls.append((self.path, (self.headers.get("Authorization") or "").removeprefix("Bearer "), body))
                status = outer.first.pop(0) if outer.first else outer.status
                raw = json.dumps({"ok": True} if status == 200 else {"error": "no"}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture()
def world(tmp_path, monkeypatch):
    board = Board()
    url = tmp_path / "client.url"
    url.write_text(board.url + "\n")
    script = tmp_path / "standin_key.py"
    gone = tmp_path / "forgotten"          # one character per forget-pass: each one makes the next trade give another pass
    none_left = tmp_path / "no-new-pass"   # a test creates it: after a forget, no pass is traded
    script.write_text(f"""import pathlib, sys
gone = pathlib.Path({str(gone)!r})
n = len(gone.read_text()) if gone.exists() else 0
if sys.argv[1] == 'forget-pass':
    gone.write_text('x' * (n + 1))
elif sys.argv[1] == 'form-pass':
    if n and pathlib.Path({str(none_left)!r}).exists():
        sys.exit(1)
    print({PASS!r} + (f'-{{n}}' if n else ''))
""")
    script.chmod(stat.S_IRUSR | stat.S_IWUSR)
    monkeypatch.setenv("SALA_STACKSHOT_PASS", "on")
    monkeypatch.setenv("SALA_STACKSHOT_KEY_PY", str(script))
    transcript = tmp_path / "front-1.jsonl"
    transcript.write_text("")
    mono = Clock()
    v = V.Vouching(tmp_path / "state" / V.FILE_NAME, V.make_poster(url), now=lambda: NOW, mono=mono)
    try:
        yield SimpleNamespace(board=board, v=v, mono=mono, transcript=transcript, tmp=tmp_path, url=url)
    finally:
        board.close()


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def line(uuid: str, text: str, t: float = NOW - 5, origin: object = "human") -> str:
    d = {"type": "user", "uuid": uuid, "timestamp": iso(t), "message": {"role": "user", "content": text}}
    if origin == "human":
        d["origin"] = {"kind": "human"}
        d["promptSource"] = "typed"
    elif origin is not None:
        d["origin"] = origin
        d["isMeta"] = origin.get("kind") == "peer"
    return json.dumps(d)


def add(w, *lines: str) -> None:
    with w.transcript.open("a") as f:
        for ln in lines:
            f.write(ln + "\n")


def bodies(w) -> list[dict]:
    return [b for _p, _b, b in w.board.calls]


def test_a_human_typed_message_is_vouched_once_with_its_exact_text_and_time(world):
    w = world
    text = "  " + WORDS + "\n\n  and  keep   the   spacing  <b>as typed</b> é ü ñ "
    add(w, line("u1", text, NOW - 5))
    for _ in range(3):
        w.v.cycle([("front-1", w.transcript)])
    assert w.board.calls == [("/client/said-vouch", PASS, {"sender": "sala", "agent": "front-1", "text": text.strip(), "ts": int(NOW - 5)})]
    add(w, line("u2", "a second message from the owner", NOW - 1))
    w.v.cycle([("front-1", w.transcript)])
    assert [b["text"] for b in bodies(w)] == [text.strip(), "a second message from the owner"]


def test_a_message_typed_while_the_agent_was_busy_is_vouched(world):
    w = world
    d = {"type": "attachment", "uuid": "a1", "timestamp": iso(NOW - 3),
         "attachment": {"type": "queued_command", "prompt": WORDS, "origin": {"kind": "human"}}}
    add(w, json.dumps(d))
    w.v.cycle([("front-1", w.transcript)])
    assert [(b["text"], b["ts"]) for b in bodies(w)] == [(WORDS, int(NOW - 3))]


@pytest.mark.parametrize("what,ln", [
    ("peer", line("p", "Another Claude session sent a message:\nfrom: back-1\n" + WORDS, origin={"kind": "peer"})),
    ("task notification", line("t", "<task-notification>\n<summary>" + WORDS + "</summary>\n</task-notification>", origin={"kind": "task-notification"})),
    ("sala-typed", line("s", "<!-- sala --> " + WORDS)),
    ("plugin", line("g", WORDS, origin={"kind": "plugin"})),
    ("sdk prompt", json.dumps({"type": "user", "uuid": "k", "timestamp": iso(NOW - 5), "promptSource": "sdk", "message": {"role": "user", "content": WORDS}})),
    ("short", line("x", "ok  go\n ")),
    ("seven characters", line("x7", "a b c d e f g")),
    ("over 4000", line("big", "w" * 4001)),
    ("a bang command", json.dumps({"type": "user", "uuid": "b", "timestamp": iso(NOW - 5), "message": {"role": "user", "content": "<bash-input>ls -la /tmp/everything</bash-input>"}})),
    ("older than 15 minutes", line("old", WORDS, NOW - 16 * 60)),
])
def test_what_is_not_the_owners_typing_or_not_fit_is_not_vouched(world, what, ln):
    w = world
    add(w, ln)
    w.v.cycle([("front-1", w.transcript)])
    assert w.board.calls == [], what


def test_the_edges_of_the_length_rule_are_vouched(world):
    w = world
    add(w, line("e8", "a b c d e f g h"), line("e4000", "z" * 4000))
    w.v.cycle([("front-1", w.transcript)])
    assert [len(b["text"]) for b in bodies(w)] == [15, 4000]


@pytest.mark.parametrize("refusal", [401, 403])
def test_a_refused_pass_is_traded_and_the_message_sent_again_at_once(world, caplog, refusal):
    w = world
    w.board.first = [refusal]                    # the board restarted: the cached pass is gone
    add(w, line("u1", WORDS))
    with caplog.at_level(logging.INFO, logger="sala_web"):
        w.v.cycle([("front-1", w.transcript)])
    assert [bearer for _p, bearer, _b in w.board.calls] == [PASS, NEW_PASS]
    assert bodies(w)[0] == bodies(w)[1]
    assert w.v.delay == 0.0 and w.v.wait_until == 0.0
    assert w.v._load()["front-1"]["uuids"] == ["u1"]
    assert not [r for r in caplog.records if "said-vouch" in r.getMessage()]


def test_a_second_refusal_backs_off_once_after_two_sends(world, caplog):
    w = world
    w.board.status = 401
    add(w, line("u1", WORDS))
    with caplog.at_level(logging.INFO, logger="sala_web"):
        w.v.cycle([("front-1", w.transcript)])
        w.v.cycle([("front-1", w.transcript)])
    assert len(w.board.calls) == 2
    assert w.v.delay == V.BACKOFF_FIRST_S
    assert len([r for r in caplog.records if "said-vouch" in r.getMessage()]) == 1


def test_with_no_new_pass_the_first_refusal_stands(world, caplog):
    w = world
    (w.tmp / "no-new-pass").touch()
    w.board.first = [401]
    add(w, line("u1", WORDS))
    with caplog.at_level(logging.INFO, logger="sala_web"):
        w.v.cycle([("front-1", w.transcript)])
    assert len(w.board.calls) == 1
    assert w.v.delay == V.BACKOFF_FIRST_S
    msgs = [r.getMessage() for r in caplog.records if "said-vouch" in r.getMessage()]
    assert len(msgs) == 1 and "401" in msgs[0]


def test_a_404_logs_one_line_and_waits_instead_of_retrying(world, caplog):
    w = world
    w.board.status = 404
    add(w, line("u1", WORDS))
    with caplog.at_level(logging.INFO, logger="sala_web"):
        w.v.cycle([("front-1", w.transcript)])
        for _ in range(5):                       # the loop's next ticks: nothing goes out while it waits
            w.mono.t += 4
            w.v.cycle([("front-1", w.transcript)])
        assert len(w.board.calls) == 1
        w.mono.t += V.BACKOFF_FIRST_S            # the wait is over: one more try, and the wait grows
        w.v.cycle([("front-1", w.transcript)])
        assert len(w.board.calls) == 2 and w.v.delay == 2 * V.BACKOFF_FIRST_S
        for _ in range(10):
            w.mono.t += V.BACKOFF_MAX_S
            w.v.cycle([("front-1", w.transcript)])
        assert w.v.delay == V.BACKOFF_MAX_S
    lines = [r for r in caplog.records if "said-vouch" in r.getMessage()]
    assert len(lines) == 1 and "404" in lines[0].getMessage()
    w.board.status = 200                         # the board comes up: the message that waited is vouched, not lost
    w.mono.t += V.BACKOFF_MAX_S
    w.v.cycle([("front-1", w.transcript)])
    assert bodies(w)[-1]["text"] == WORDS and w.v.delay == 0


def test_a_network_error_and_a_missing_pass_back_off_too(world, caplog, monkeypatch):
    w = world
    add(w, line("u1", WORDS))
    w.board.close()
    with caplog.at_level(logging.INFO, logger="sala_web"):
        w.v.cycle([("front-1", w.transcript)])                      # nothing listens: 0
        w.mono.t += 4
        w.v.cycle([("front-1", w.transcript)])
        assert w.v.delay == V.BACKOFF_FIRST_S and w.v.wait_until > w.mono.t
        monkeypatch.setenv("SALA_STACKSHOT_PASS", "off")            # no pass: nothing is sent, and the machine token is never used
        w.mono.t += V.BACKOFF_FIRST_S
        w.v.cycle([("front-1", w.transcript)])
    assert len([r for r in caplog.records if "said-vouch" in r.getMessage()]) == 2


def test_a_403_logs_its_status_only_and_waits(world, caplog):
    w = world
    add(w, line("u1", WORDS))
    w.board.status = 403
    with caplog.at_level(logging.INFO, logger="sala_web"):
        w.v.cycle([("front-1", w.transcript)])
        w.v.cycle([("front-1", w.transcript)])       # still waiting: no second call
        assert len(w.board.calls) == 2               # sent, and once more with a new pass; a 403 holds the message: it is tried again after the wait
        w.mono.t += V.BACKOFF_FIRST_S
        w.board.status = 200
        w.v.cycle([("front-1", w.transcript)])
    assert [b["text"] for b in bodies(w)] == [WORDS, WORDS, WORDS]
    msgs = [r.getMessage() for r in caplog.records if "said-vouch" in r.getMessage()]
    assert len(msgs) == 1 and "403" in msgs[0] and WORDS not in msgs[0]


def test_a_400_skips_that_message_only_and_delays_no_one(world, caplog):
    w = world
    other = w.tmp / "front-2.jsonl"
    other.write_text(line("v1", WORDS + " b") + "\n")
    add(w, line("u1", WORDS))
    w.board.status = 400
    with caplog.at_level(logging.INFO, logger="sala_web"):
        w.v.cycle([("front-1", w.transcript), ("front-2", other)])
    assert [(b["agent"], b["text"]) for b in bodies(w)] == [("front-1", WORDS), ("front-2", WORDS + " b")]   # B was tried in the same cycle
    assert w.v.delay == 0.0 and w.v.wait_until == 0.0
    msgs = [r.getMessage() for r in caplog.records if "said-vouch" in r.getMessage()]
    assert len(msgs) == 2 and all("400" in m and WORDS not in m for m in msgs) and "front-1" in msgs[0]


def test_repeated_400s_never_raise_the_delay_and_the_message_is_not_resent(world):
    w = world
    w.board.status = 400
    for i in range(5):
        add(w, line(f"u{i}", WORDS + f" {i}"))
        w.v.cycle([("front-1", w.transcript)])
        assert w.v.delay == 0.0 and w.v.wait_until == 0.0
    assert len(w.board.calls) == 5
    w.v.cycle([("front-1", w.transcript)])
    w.v.cycle([("front-1", w.transcript)])
    assert len(w.board.calls) == 5                   # nothing is sent again
    w.board.status = 200
    add(w, line("u9", WORDS + " fine"))
    w.v.cycle([("front-1", w.transcript)])
    assert bodies(w)[-1]["text"] == WORDS + " fine" and len(w.board.calls) == 6


def test_a_message_with_no_uuid_does_not_block_the_next_one_and_no_empty_uuid_is_kept(world):
    w = world
    add(w, line("", WORDS + " one"))
    w.v.cycle([("front-1", w.transcript)])
    add(w, line("", WORDS + " two"))
    w.v.cycle([("front-1", w.transcript)])
    w.v.cycle([("front-1", w.transcript)])
    assert [b["text"] for b in bodies(w)] == [WORDS + " one", WORDS + " two"]
    assert "" not in w.v._load()["front-1"]["uuids"]


def test_only_front_agents_are_read():
    sessions = [SimpleNamespace(name="front-1", session_id="s1", agent_id=None, surface=None), SimpleNamespace(name="back-1", session_id="s2", agent_id=None, surface=None),
                SimpleNamespace(name="slack-1", session_id="s3", agent_id=None, surface="slack"), SimpleNamespace(name="own-1", session_id="s4", agent_id=None, surface=None),
                SimpleNamespace(name="front-2", session_id="s5", agent_id=None, surface=None)]
    roles = {"front-1": {"role": "front"}, "back-1": {"role": "back"}, "slack-1": {"role": "front"}, "s5": {"role": "front"}}
    got = V.front_targets(sessions, roles, lambda s: f"/t/{s.name}.jsonl")
    assert got == [("front-1", "/t/front-1.jsonl"), ("front-2", "/t/front-2.jsonl")]
    assert V.front_targets(sessions, roles, lambda s: None) == []       # no transcript, no target


def test_a_renamed_front_agent_is_found_by_its_id_and_an_entry_with_no_id_by_its_name():
    sessions = [SimpleNamespace(name="alpha-two", session_id="s1", agent_id="id-001", surface=None),
                SimpleNamespace(name="beta-one", session_id="s2", agent_id=None, surface=None),
                SimpleNamespace(name="gamma-one", session_id="s3", agent_id="id-003", surface=None)]
    roles = {"alpha-one": {"role": "front", "id": "id-001"},       # the entry carries the name the session had
             "beta-one": {"role": "front"},                        # sala could not read it: no id, found by name
             "gamma-one": {"role": "back", "id": "id-009"}}        # an id that is another session's: the name does not match it
    got = V.front_targets(sessions, roles, lambda s: f"/t/{s.name}.jsonl")
    assert got == [("alpha-two", "/t/alpha-two.jsonl"), ("beta-one", "/t/beta-one.jsonl")]


def test_a_front_agent_on_no_project_is_read_by_its_row():
    def session(name, row_role="front"):
        return SimpleNamespace(name=name, session_id=f"s-{name}", agent_id=None, surface=None, row_role=row_role)
    roster = {"fields": {"front": "acme-cos", "back": "acme-cos-back"},
              "agents": {"acme-cos": {"front": True, "projects": []}, "acme-cos-back": {"front": False, "projects": []},
                         "other-front": {"front": True, "projects": []}}}
    def paths(s):
        return f"/t/{s.name}.jsonl"
    both = [session("acme-cos"), session("acme-cos-back", "back")]
    assert V.front_targets(both, {}, paths, roster) == [("acme-cos", "/t/acme-cos.jsonl")]
    # another row that says front is not the board's front agent: refused, with or without its own flag
    others = [session("other-front"), session("stray"), session("acme-cos-back")]
    assert V.front_targets(others, {}, paths, roster) == []
    # the map's entry wins over the row; an entry of that name under another id means this session is not that agent
    assert V.front_targets([session("acme-cos")], {"acme-cos": {"role": "back"}}, paths, roster) == []
    other = session("acme-cos")
    other.agent_id = "id-1"
    assert V.front_targets([other], {"acme-cos": {"role": "front", "id": "id-9"}}, paths, roster) == []
    # no roster answer: nothing is read off a row
    assert V.front_targets([session("acme-cos")], {}, paths) == []


def test_a_restart_does_not_replay(world):
    w = world
    add(w, line("u1", WORDS))
    w.v.cycle([("front-1", w.transcript)])
    assert len(w.board.calls) == 1
    again = V.Vouching(w.v.state_path, V.make_poster(w.url), now=lambda: NOW, mono=w.mono)       # the process starts again, the state file stays
    again.cycle([("front-1", w.transcript)])
    assert len(w.board.calls) == 1
    add(w, line("u2", "typed after the restart, still new"))
    again.cycle([("front-1", w.transcript)])
    assert len(w.board.calls) == 2
    lost = V.Vouching(w.tmp / "other-state.json", V.make_poster(w.url), now=lambda: NOW, mono=w.mono)   # even with no state file, only the last 15 minutes can go out
    add(w, line("old", WORDS + " from long ago", NOW - 3600))
    lost.cycle([("front-1", w.transcript)])
    assert [b["text"] for b in bodies(w)].count(WORDS + " from long ago") == 0


def test_a_transcript_that_is_a_new_file_is_read_from_its_start_window(world):
    w = world
    add(w, line("u1", WORDS))
    w.v.cycle([("front-1", w.transcript)])
    other = w.tmp / "front-1-new.jsonl"           # /clear or a recycle: the agent's transcript is another file
    other.write_text(line("n1", "a message in the new transcript", NOW - 2) + "\n")
    w.v.cycle([("front-1", other)])
    assert [b["text"] for b in bodies(w)] == [WORDS, "a message in the new transcript"]


def test_a_line_still_being_written_waits(world):
    w = world
    full = line("u1", WORDS)
    with w.transcript.open("a") as f:
        f.write(full[:40])
    w.v.cycle([("front-1", w.transcript)])
    assert w.board.calls == []
    with w.transcript.open("a") as f:
        f.write(full[40:] + "\n")
    w.v.cycle([("front-1", w.transcript)])
    assert [b["text"] for b in bodies(w)] == [WORDS]


def test_neither_the_logs_nor_the_state_file_hold_the_words(world, caplog):
    w = world
    secret = "zebra-quartz-owner-words-4f9a2c"
    add(w, line("u1", secret + " " + WORDS), line("u2", "short"))
    with caplog.at_level(logging.DEBUG):
        for status in (404, 403, 400, 500, 200):
            w.board.status = status
            w.mono.t += V.BACKOFF_MAX_S
            add(w, line("u-" + str(status), secret + " more " + str(status)))
            w.v.cycle([("front-1", w.transcript)])
    state = w.v.state_path.read_text()
    assert secret not in state and PASS not in state and WORDS not in state
    assert secret not in caplog.text and PASS not in caplog.text and WORDS not in caplog.text and w.board.url not in caplog.text
    assert not any(w.tmp.glob("state/.said-vouch-*"))      # no temporary file is left beside the state file
    saved = json.loads(state)
    assert set(saved["agents"]["front-1"]) == {"file", "offset", "uuids"}
