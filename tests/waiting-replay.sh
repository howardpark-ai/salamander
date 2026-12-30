#!/usr/bin/env bash
# tests/waiting-replay.sh — tools/replay/waiting_replay.py over invented records: matching, lookups, groups, and nothing of the records' words in the output.
# Checks: an answer found through a promise record; two messages read before one send (a group, inferred); a transcript-only message answered by a guess; a
# store line rolled to a gz; delivered, command and click lines left out; the three lookup types with their replies; --since; a send tied by time; a bad line
# counted, not printed; no fixture word, name or path in any output, errors included; the inputs are left byte for byte.
# Isolated HOME, locked while the suite runs. Usage: bash tests/waiting-replay.sh   (exit 0 = pass; seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
export HOME=$(mktemp -d); export SALA_CONFIG="$HOME/config"
exec 9< "$HOME"; flock 9
cleanup() { rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
unset SALA_STATE_DIR SALA_PROJECTS SALA_CHAT_SESSION XDG_STATE_HOME
SCRIPT="$ROOT/tools/replay/waiting_replay.py" PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import datetime, gzip, hashlib, json, os, subprocess, sys

home, script = os.environ["HOME"], os.environ["SCRIPT"]
state = os.path.join(home, ".local", "state", "salamander")
projects = os.path.join(home, ".claude", "projects")
NAME, OLD, PEER, BOARDPEER = "zephyrlamp", "quillold", "otterdesk", "heronpost"
SID, TID = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
base = datetime.datetime.fromisoformat("2026-12-29T15:00:00+09:00")


def at(s):
    return (base + datetime.timedelta(seconds=s)).astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def ms(s):
    return int((base.timestamp() + s) * 1000)


def rid(n):
    return "r:%s:%d" % (NAME, n)


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def line(n, s, frm="user", body="", **more):
    return {"v": 1, "id": rid(n), "seq": n, "from": frm, "to": NAME if frm == "user" else "user", "kind": "text", "status": "ok", "body": body,
            "ts": ms(s), "src": "web" if frm == "user" else "send", **more}


def send(n, s, **more):
    return line(n, s, NAME, "marigold reply %d" % n, send="answer", **more)


old = [line(1, -90000, body="marigold ancient ask")]
store = [
    line(2, 0, body="marigold first ask"),
    send(3, 40, label="pre-answer"),
    send(4, 500, label="answer", kept=[rid(3)]),
    line(5, 1000, body="marigold second ask"),
    line(6, 1010, body="marigold third ask"),
    send(7, 1100, label="answer"),
    send(8, 2500, label="answer"),
    line(9, 2600, body="/compact"),
    line(10, 2601, body="[open-reply abcd1234]"),
    line(11, 2602, body="<!-- sala --> marigold typed by a script"),
    line(12, 2603, frm="user", body="Another Claude session sent a message: marigold", src="hook-prompt"),
]
folder = os.path.join(state, "chat-record", "store")
os.makedirs(folder)
with gzip.open(os.path.join(folder, SID + ".2026-12-28.1.jsonl.gz"), "wt", encoding="utf-8") as f:
    f.write("".join(json.dumps(d) + "\n" for d in old))
put(os.path.join(folder, SID + ".jsonl"), "".join(json.dumps(d) + "\n" for d in store) + "marigold not json\n")
put(os.path.join(state, "sessions.json"), json.dumps({"sessions": {
    SID: {"id": SID, "name": NAME, "aliases": [OLD], "state": "live", "transcripts": [{"id": TID}]},
    "33333333-3333-4333-8333-333333333333": {"id": "33333333-3333-4333-8333-333333333333", "name": PEER, "state": "live"}}}))
put(os.path.join(state, "chat-record", "promises", SID + ".3.json"), json.dumps(
    {"id": rid(3), "session": NAME, "sid": SID, "state": "closed", "why": "shown", "closed_by": rid(4), "text": "marigold promise", "asked": {"id": rid(2)}}))
put(os.path.join(state, "chat-rendered.log"), "%s\t%s\t%s\tassistant\tabc\tmarigold drawn\n" % ((base + datetime.timedelta(seconds=560)).isoformat(), OLD, rid(4)))

uid = [0]


def entry(s, kind, **more):
    uid[0] += 1
    return {"type": kind, "uuid": "u%d" % uid[0], "timestamp": at(s), **more}


def human(s, text):
    return entry(s, "user", origin={"kind": "human"}, message={"role": "user", "content": text})


def stamped(text, n):
    return "%s\n\n<system-reminder>sent from: PC web; msg %d</system-reminder>" % (text, n)


def peer(s, text):
    return entry(s, "user", isMeta=True, origin={"kind": "peer"}, message={"role": "user", "content": "Another Claude session sent a message:\n" + text})


def call(s, cid, name, inp):
    return entry(s, "assistant", message={"role": "assistant", "stop_reason": "tool_use", "content": [{"type": "tool_use", "id": cid, "name": name, "input": inp}]})


def result(s, cid, text):
    return entry(s, "user", message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": cid, "content": [{"type": "text", "text": text}]}]})


def final(s):
    return entry(s, "assistant", message={"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "marigold final"}]})


chat = {"command": "sala chat send --kind answer <<'MSG'\nmarigold\nMSG"}
transcript = [
    human(-90000, stamped("marigold ancient ask", 1)),
    final(-89990),
    human(2, stamped("marigold first ask", 2)),
    call(5, "toolu_agent", "Agent", {"prompt": "marigold dig"}),
    result(25, "toolu_agent", "marigold found"),
    call(26, "toolu_bg", "Task", {"prompt": "marigold dig", "run_in_background": True}),
    result(27, "toolu_bg", "Async agent launched successfully. agentId: abc123"),
    call(28, "toolu_sm", "SendMessage", {"recipient": PEER, "message": "marigold?"}),
    result(29, "toolu_sm", "ok"),
    call(30, "toolu_ask", "mcp__portal__execute", {"code": 'await codemode.stackshot_message({to: "%s", question: true, text: "marigold to: nobody"})' % BOARDPEER}),
    result(31, "toolu_ask", "sent, message id m-0123abcd"),
    call(32, "toolu_note", "mcp__stackshot__message", {"to": BOARDPEER, "text": "marigold note"}),
    result(33, "toolu_note", "sent, message id m-ffff0000"),
    call(39, "toolu_s1", "Bash", chat),
    result(41, "toolu_s1", "sent %s\npromise open: answer it with --to q:%s" % (rid(3), rid(3))),
    final(45),
    peer(100, "from: %s\nmarigold back" % PEER),
    entry(120, "user", origin={"kind": "task-notification"}, message={"role": "user", "content":
          "<task-notification><task-id>abc123</task-id><status>completed</status><summary>marigold</summary></task-notification>"}),
    peer(200, "[stackshot message] from %s · 15:03 · re m-0123abcd\nmarigold answer" % BOARDPEER),
    call(499, "toolu_s2", "Bash", chat),
    result(501, "toolu_s2", "sent " + rid(4)),
    final(510),
    human(1001, stamped("marigold second ask", 5)),
    entry(1010, "attachment", attachment={"type": "queued_command", "prompt": stamped("marigold third ask", 6), "origin": {"kind": "human"}, "delivery_id": "d-1"}),
    final(1110),
    human(2000, "marigold typed only in the pane"),
    entry(2005, "user", message={"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]}),
]
transcript.insert(-4, {"type": "queue-operation", "operation": "remove", "reason": "absorbed_mid_turn", "deliveryId": "d-1", "timestamp": at(1050)})
put(os.path.join(projects, "-invented-place", TID + ".jsonl"), "".join(json.dumps(d) + "\n" for d in transcript))


def digest():
    out = []
    for top in (state, projects):
        for folder_, _, files in os.walk(top):
            for name in sorted(files):
                with open(os.path.join(folder_, name), "rb") as f:
                    out.append((folder_, name, hashlib.sha256(f.read()).hexdigest()))
    return sorted(out)


def run(*args, **env):
    return subprocess.run([sys.executable, script, *args], capture_output=True, text=True, env={**os.environ, **env}, timeout=60)


fails = []


def check(what, ok):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


before = digest()
put(os.environ["SALA_CONFIG"], 'SALA_CHAT_SESSION="%s"   # invented\n' % NAME)
got = run()
out = got.stdout
rows = {c[1]: c for c in (l.split("\t") for l in out.splitlines()) if c[0] == "ROW"}
look = {c[2]: c for c in (l.split("\t") for l in out.splitlines()) if c[0] == "LOOKUP"}
# ROW columns: 1 id, 2 sent, 3 read, 4 source, 5 pairing, 6 turn, 7 first send, 8 answer, 9 method, 10 time, 11 delay, 12 drawn, 13 lookups, 14 running, 15 group
check("exit 0, nothing on stderr", got.returncode == 0 and got.stderr == "")
check("the rows: the owner's messages since the default time and no other line", sorted(rows) == ["#2", "#5", "#6", "t1"])
r = rows.get("#2", [""] * 16)
check("promise: the send that kept it answers", r[5] == "number" and r[8:10] == ["#4", "promise"] and r[11] == "500" and r[12] == "560")
check("promise: first send is the interim one", r[7] == "answer+interim:40")
check("lookups of the row, and those running at the first send", r[13] == "toolu_agent,toolu_bg,toolu_sm,toolu_ask" and r[14] == "3")
check("group: two messages before one send, the second read when it was taken in",
      rows.get("#5", [""] * 16)[8:10] == ["#7", "inferred"] and rows.get("#6", [""] * 16)[15] == "G1" and rows.get("#6", [""] * 16)[3].endswith("15:17:30+09:00")
      and "GROUP\tG1\tT4\t#7\t" in out)
r = rows.get("t1", [""] * 16)
check("transcript-only: a later unclaimed send is a guess", r[4:6] == ["transcript", "transcript-only"] and r[8:10] == ["#8", "guess"])
# LOOKUP columns: 1 type, 2 call, 3 turn, 4 start, 5 reply, 6 duration, 7 status, 8 matched by, 9 recipient, 10 message ids
check("agent: ended by its result", look.get("toolu_agent", [""] * 11)[6:9] == ["20", "completed", "result"])
check("background agent: ended by the notice with its agent id", look.get("toolu_bg", [""] * 11)[7:9] == ["completed", "task-id"])
check("SendMessage: the recipient's next line, a guess", look.get("toolu_sm", [""] * 11)[6:11] == ["72", "replied", "sender-guess", "r1", "-"])
check("stackshot question: replied by its re id", look.get("toolu_ask", [""] * 11)[7:11] == ["replied", "re-id", "r2", "m-0123abcd"])
check("a stackshot message with no question field is no lookup", "toolu_note" not in out)
check("unparsed line counted", "UNPARSED\tstore line not json\t1" in out)
check("summary of sends and lookups", "SUMMARY\tsends\ttotal=4\tanswer=3\tanswer+interim=1" in out and "lookups\tagent\ttotal=2\treplied=2" in out)
check("hand list", "HAND\tt1\t" in out and "transcript-only" in out)

early = run(state, NAME, "--since", "2026-12-01T00:00+09:00")
check("--since reaches the rolled line", "ROW\t#1\t" in early.stdout and early.returncode == 0)
until = run("--until", "2026-12-29T15:10+09:00")
check("--until", "ROW\t#2\t" in until.stdout and "ROW\t#5\t" not in until.stdout)
by_alias = run(state, OLD)
check("an old name finds the session", "ROW\t#2\t" in by_alias.stdout)

everything = [got, early, until, by_alias, run("--help"), run("--bogus-" + NAME), run("--since", home), run(os.path.join(home, "nothing"), NAME)]
put(os.path.join(state, "chat-record", "promises", "bad.json"), "[marigold")
everything.append(run())
os.remove(os.path.join(state, "chat-record", "promises", "bad.json"))
banned = ["marigold", NAME, OLD, PEER, BOARDPEER, home, "invented-place", TID, SID, "Traceback"]
leaked = sorted({w for p in everything for w in banned if w in p.stdout + p.stderr})
check("no fixture word, name or path in any output", not leaked)
check("no slash in any report", not any("/" in p.stdout for p in (got, early, until, by_alias)))
check("wrong calls end with an error code", [p.returncode for p in everything[5:8]] == [2, 2, 1])
check("the inputs are unchanged", digest() == before)
if fails:
    print(out + got.stderr)
    sys.exit(1)
PY
