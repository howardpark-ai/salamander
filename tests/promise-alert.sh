#!/usr/bin/env bash
# tests/promise-alert.sh — who is told that a promised answer never showed (lib/promise-alert.sh, lib/promise_lead.py; the record and the overdue alert are
# web/tests/test_promise_panel.py). One temporary tree with a registry and a project record of its own: nothing reaches a real pane, board or Slack.
#   --who   the project's lead, else the session that spawned it, never the session itself
#   send    nobody to tell, or a lead with no live pane: exit 5, so the caller tries again
# Usage: bash tests/promise-alert.sh   (exit 0 = pass; a few seconds). The temporary tree is locked while the suite runs and removed at its end.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
. "$ROOT/tests/lib.sh"
lib_r promise-alert.sh; export LIB_PROMISE_ALERT=$LIB_FILE
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-promise-alert.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null
trap 'exec 8<&-; rm -rf "$T"' EXIT
export HOME=$T/home SALA_CONFIG=/dev/null XDG_STATE_HOME=$T/state SALA_STATE_DIR=$T/state/salamander
export SALA_LOG_DIR=$T/log
export SALA_RECORD_LIVE=off SALA_PROJECT_RECORD=$T/projects.json SALA_ROSTER_FILE=$T/roster.json
unset SALA_STACKSHOT_DIR TMUX
export TMUX_TMPDIR=$T; export SALA_TMUX_SOCKET=$T/tmux-$EUID/sala-promise-alert   # no server is started: a pane lookup finds nothing, never the box's own
mkdir -p "$HOME" "$SALA_STATE_DIR"
fail=0
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: wanted [$3], got [$2]"; fail=1; fi; }

python3 - "$SALA_STATE_DIR/sessions.json" "$SALA_PROJECT_RECORD" <<'PY'
import json, sys, uuid
from datetime import datetime, timezone
def row(name, **more):
    return {"id": str(uuid.uuid4()), "name": name, "aliases": [], "project": "projects/demo", "role": "back", "state": "live",
            "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": [], **more}
rows = [row("demo-worker", spawned_by="demo-boss"), row("demo-alone", spawned_by="demo-alone"),
        row("demo-front", spawned_by="demo-boss", project="projects/led"), row("demo-lead", spawned_by="demo-boss", project="projects/led")]
json.dump({"schema": 1, "sessions": {r["id"]: r for r in rows}}, open(sys.argv[1], "w"))
led = {"id": "prj_1", "key": "projects/led", "type": "project", "agents": {"demo-front": {"front": True}, "demo-lead": {"front": False}}}
json.dump({"schema": 1, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "by_key": {"projects/led": "prj_1"}, "projects": {"prj_1": led}}, open(sys.argv[2], "w"))
PY

A="bash $LIB_PROMISE_ALERT"
check "--who names the lead of the project before the session that spawned it" "$($A --who demo-front </dev/null | xargs)" "demo-lead demo-boss"
check "--who never names the lead for its own promise" "$($A --who demo-lead </dev/null | xargs)" "demo-boss"
check "--who names the spawner when the project has no page" "$($A --who demo-worker </dev/null)" "demo-boss"
check "--who never names the session itself" "$($A --who demo-alone </dev/null)" ""
out=$(echo "a promise is overdue" | $A demo-alone 2>/dev/null); rc=$?
check "nobody to tell" "$rc:$out" "5:"
out=$(echo "a promise is overdue" | $A demo-worker 2>/dev/null); rc=$?
check "a lead with no live pane" "$rc:$out" "5:"

# a board message where no local lead can be reached (a VM): the fake client records `message <to> - --sender <label>` and its stdin
cat > "$T/client.py" <<'PY'
import os, sys, time
d = os.path.dirname(os.path.abspath(__file__))
mode = open(os.path.join(d, "mode")).read().strip()
open(os.path.join(d, "attempts"), "a").write(sys.argv[2] + "\n")
if mode == "refuse": print("[403] not a member of this board"); sys.exit(1)
if mode == "unsure": print("[0] TimeoutError: timed out"); sys.exit(1)
if mode == "down": print("[0] URLError: <urlopen error [Errno 111] Connection refused>"); sys.exit(1)
if mode == "hang": time.sleep(5)
open(os.path.join(d, "calls"), "a").write(" ".join(sys.argv[1:]) + "\n")
open(os.path.join(d, "body"), "w").write(sys.stdin.read())
PY
export SALA_STACKSHOT_CLIENT=$T/client.py SALA_ALERT_MESSAGE_TO="demo-alone demo-back" SALA_SESSION_URL='https://sala.example.test/s/{name}'
send() { echo "$1" > "$T/mode"; : > "$T/attempts"; out=$(echo "${2:-a promise is overdue}" | $A demo-alone 2>/dev/null); rc=$?; }
long="[sala promise] session demo-alone: $(printf 'x%.0s' {1..300})"
send up "$long. The next sentence is for a local lead only."
check "no local lead: a board message to the configured session, never to the session itself" "$rc:$out" "0:demo-back"
check "the message call" "$(cat "$T/calls")" "message demo-back - --sender sala-watch"
check "the first sentence, cut to 200 characters, then the session's link" "$(cat "$T/body")" "${long:0:200}"$'\n'"https://sala.example.test/s/demo-alone"
send up "[sala promise] session demo-alone: after 0.5 min none: r:a.b:1. Get each answer into the chat."
check "a short first sentence goes whole, the instructions after it left out" "$(head -1 "$T/body")" "[sala promise] session demo-alone: after 0.5 min none: r:a.b:1"
export SALA_ALERT_MESSAGE_TO="demo-back,demo-two"
send refuse
check "a clear refusal: the next name is tried, and exit 5 so it is tried again" "$rc:$(xargs < "$T/attempts")" "5:demo-back demo-two"
check "the refusal's reason is in the watch log" "$(grep -c 'was refused.*not a member of this board' "$SALA_LOG_DIR/salamander-watch.log")" "2"
send down
check "an unreachable server is a clear refusal: nothing left this machine" "$rc" "5"
send unsure
check "no answer after the send: possibly delivered, no resend, no next name" "$rc:$(xargs < "$T/attempts")" "0:demo-back"
export SALA_ALERT_SEND_TIMEOUT=1; send hang; unset SALA_ALERT_SEND_TIMEOUT
check "a send cut off by the timeout: possibly delivered too" "$rc:$(xargs < "$T/attempts")" "0:demo-back"
: > "$T/glob-bait"; export SALA_ALERT_MESSAGE_TO='*'; echo up > "$T/mode"; : > "$T/attempts"
( cd "$T" && echo x | $A demo-alone >/dev/null 2>&1 )
check "a name is never expanded against the folder's files" "$(cat "$T/attempts")" "*"
exit "$fail"
