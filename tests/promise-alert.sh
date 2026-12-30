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
lib_r common.sh; export LIB_COMMON=$LIB_FILE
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
if sys.argv[1] != "message":   # job-failed / job-ok: an unknown unit is pending until a run past its grace
    open(os.path.join(d, "jobs"), "a").write(" ".join(sys.argv[1:]) + "\n")
    if mode == "vm-down": print("stackshot: %s not sent [0] URLError" % sys.argv[1], file=sys.stderr); sys.exit(1)
    if sys.argv[1] == "job-failed":
        runs = sum(l.startswith("job-failed " + sys.argv[2] + " ") for l in open(os.path.join(d, "jobs")))
        if runs < 2: print("stackshot: job-failed noted, no item yet (1 failed run(s) so far)", file=sys.stderr)
        else: print("demo#7")
    sys.exit(0)
open(os.path.join(d, "attempts"), "a").write(sys.argv[2] + "\n")
if mode in ("vm", "vm-down") or mode == "vm-one" and sys.argv[2] == "demo-back":
    print("[403] Refused: this call is not open to a VM's board token."); sys.exit(1)
if mode == "vm-one": print("[403] not a member of this board"); sys.exit(1)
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

# a VM's board token may send no message at all: the alert is filed as a job alert, and --over closes it
export SALA_ALERT_MESSAGE_TO="demo-back,demo-two"; : > "$T/jobs"
jobs() { [ -e "$T/jobs" ] && cat "$T/jobs"; }
over() { $A --over demo-alone >/dev/null 2>&1; }
send refuse; check "another refusal files no job alert" "$rc:$(jobs)" "5:"
send vm-one; check "one name refused for another reason: no job alert" "$rc:$(jobs)" "5:"
send unsure; check "a possibly delivered message files no job alert" "$rc:$(jobs)" "0:"
over; check "nothing was filed, so --over calls nothing" "$?:$(jobs)" "0:"
send vm
unit=$(jobs | awk 'NR==1 {print $2}')
check "every name refused as a VM's token: delivered as a job alert" "$rc:$out" "0:job alert $unit"
check "the unit names the kind and the session" "$(sed -E 's/\.[0-9]+$//' <<<"$unit")" "sala-promise.demo-alone"
check "one job-failed, with the session's project" \
    "$(jobs | awk '{print $1, $2, $5}' | xargs)" "job-failed $unit projects/demo"
true_time=$(jobs | python3 -c 'import sys, datetime as d
t = d.datetime.strptime(sys.stdin.read().split()[3], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=d.timezone.utc)
print(abs((d.datetime.now(d.timezone.utc) - t).total_seconds()) < 60)')
check "its time is the time it was sent, not a dated-back one" "$true_time" "True"
check "no word of the alert's text goes into the call" "$(jobs | grep -c overdue)" "0"
: > "$T/jobs"; send vm
check "a later alert while it is open goes to the same unit" "$(jobs | awk '{print $2}' | sort -u)" "$unit"
: > "$T/jobs"; echo vm-down > "$T/mode"; over; rc=$?
check "a job-ok that did not go: --over says so, the caller tries again" \
    "$rc:$(jobs | awk '{print $1, $2}')" "5:job-ok $unit"
: > "$T/jobs"; echo vm > "$T/mode"; over; rc=$?
check "the promise kept: job-ok closes it" "$rc:$(jobs | awk '{print $1, $2}')" "0:job-ok $unit"
: > "$T/jobs"; over; check "once" "$?:$(jobs)" "0:"
send vm-down
logged=$(grep -c 'job alert about demo-alone not filed' "$SALA_LOG_DIR/salamander-watch.log")
check "a job alert that did not go: exit 5, tried again, the reason logged" "$rc:$logged" "5:1"
over
: > "$T/jobs"; export SALA_JOB_ALERT_FALLBACK=projects/spare; echo vm > "$T/mode"
echo x | $A demo-unlisted >/dev/null 2>&1
check "a session with no project: the fallback setting" "$(jobs | awk 'NR==1 {print $5}')" "projects/spare"
: > "$T/jobs"; unset SALA_JOB_ALERT_FALLBACK; echo x | $A 'demo other$(id)' >/dev/null 2>&1
check "neither: '-'; a name is cut to safe characters" \
    "$(jobs | awk 'NR==1 {sub(/\.[0-9]+$/, "", $2); print $2, $5}')" "sala-promise.demo_other__id_ -"

# A POST THAT CANNOT GO OUT (lib/common.sh alert_unposted): the notify command is absent or fails and SALA_ALERT_MESSAGE_TO is set
export SALA_ALERT_MESSAGE_TO=demo-back; unset SALA_NOTIFY_CMD SALA_WATCH_NOTIFY_CMD SALA_JOB_ALERT_FALLBACK
P=$SALA_STATE_DIR/alert-post
lib() { bash -c '. "$LIB_COMMON"; "$@"' _ "$@"; }          # one call of a common.sh function
fresh() { rm -rf "$P" "$SALA_STATE_DIR/alert-jobs"; : > "$T/jobs"; : > "$T/attempts"; : > "$T/calls"; echo "${1:-vm}" > "$T/mode"; }
told() { wc -l < "$T/attempts" | tr -d ' '; }
units() { jobs | awk -v v="$1" '$1 == v {print $2}' | xargs; }
fresh; lib sala_post "🚨 *Zebra broke*" "token zebra-secret"
check "a post with no notify command is written down, not sent in the caller" "$(ls "$P" | wc -l | tr -d ' '):$(told)" "1:0"
lib alert_post_send
kind=$(ls "$P" | sed 's/\..*//')
check "a VM: the message is refused, one job alert named for the kind alone" "$(told):$(units job-failed)" "1:sala-alert-$kind"
check "no word of the post in the job call" "$(jobs | grep -ci zebra)" "0"
check "the post itself is kept here to be read" "$(grep -c zebra-secret "$SALA_LOG_DIR/salamander-unposted.log")" "1"
lib sala_post "🚨 *Zebra broke*" again; lib alert_post_send
check "a repeat is not told again" "$(told):$(units job-failed)" "1:sala-alert-$kind"
lib alert_post_expire; lib alert_job_flush
check "a one-off stays open inside 24 hours" "$(units job-ok)" ""
sed -i -E 's/[0-9]+$/1000/' "$P"/*; lib alert_post_expire; lib alert_job_flush
check "a one-off closes itself after 24 hours with no repeat" "$(units job-ok):$(ls "$P")" "sala-alert-$kind:"
fresh up; lib sala_post "⚠️ *Zebra*" x; lib alert_post_send
check "a machine that may message: the fixed words, no word of the post" \
    "$(told):$(grep -ci zebra "$T/body"):$(grep -c 'could not be posted' "$T/body"):$(units job-failed)" "1:0:1:"
ALERT_KIND=demo-kind ALERT_CAUSE=$'one\ntwo words' lib sala_post "⚠️ *x*"; lib alert_post_send
: > "$T/jobs"; lib alert_ended demo-kind one "two words"; lib alert_job_flush
check "a cause that ended after a message alone: nothing to close" "$(units job-ok):$(compgen -G "$P/demo-kind.*")" ":"
fresh; ALERT_KIND=demo-kind ALERT_CAUSE=$'one\ntwo' lib sala_post "⚠️ *x*"; lib alert_post_send
lib alert_ended demo-kind one; lib alert_job_flush
check "one of two causes ended: the item stays" "$(units job-ok)" ""
lib alert_ended demo-kind two; lib alert_job_flush
check "the last cause ended: closed" "$(units job-ok)" "sala-alert-demo-kind"
fresh refuse; lib sala_post "⚠️ *x*"; lib alert_post_send
check "another refusal files nothing and is tried again" "$(units job-failed):$(cut -d' ' -f1,2 "$P"/*)" ":queued 1"
for _ in {1..12}; do lib alert_post_send; done
check "and given up after SALA_ALERT_MESSAGE_TRIES" "$(ls "$P")" ""
fresh; lib sala_post "✅ *all well*"; check "good news is no alert" "$(ls "$P" 2>/dev/null)" ""
fresh; SALA_NOTIFY_CMD='cat >/dev/null' lib sala_post "🚨 *x*"; check "a notify command that works: nothing more" "$(ls "$P" 2>/dev/null)" ""
fresh; SALA_NOTIFY_CMD=false lib sala_post "🚨 *x*"; check "a notify command that fails: written down" "$(ls "$P" | wc -l | tr -d ' ')" "1"
fresh; SALA_ALERT_MESSAGE_TO='' lib sala_post "🚨 *x*"; check "nobody set to tell: nothing" "$(ls "$P" 2>/dev/null)" ""
fresh; bash "$ROOT/bin/salamander" alert "Zebra is down" >/dev/null 2>&1; rc=$?
bash "$ROOT/bin/salamander" watch --tell >/dev/null 2>&1
check "sala alert with no notify command: exit 3 as before, then the job alert from the watch" "$rc:$(units job-failed)" "3:sala-alert-alert"
fresh; SALA_NOTIFY_CMD=false bash "$ROOT/bin/salamander" alert "Zebra" >/dev/null 2>&1; rc=$?
check "sala alert with a failing command: exit 1 as before, written down" "$rc:$(ls "$P")" "1:alert.once"
export SALA_ALERT_MESSAGE_TO="demo-alone demo-back"

# THE RECORD FROM THE SERVER, and no file: the client is found where sala's own default puts it, with nothing exported. A copy of the script beside a common.sh
# whose inbox push is a stub says who has a local inbox.
fleet=$HOME/stackshot/stackshot/fleet; mkdir -p "$fleet" "$T/stub/lib"
cat > "$fleet/client.py" <<'PY'
import json, os, sys
from datetime import datetime, timezone
t = os.environ["STUB_DIR"]
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
if sys.argv[1] == "get":
    if os.path.exists(os.path.join(t, "no-record")): print("[403] not for this machine"); sys.exit(1)
    if sys.argv[2] == "projects-record":
        demo = {"id": "prj_2", "key": "projects/demo", "type": "project", "agents": {"demo-front": {"front": True}, "demo-lead": {"front": False}}}
        print(json.dumps({"schema": 1, "generated": now, "by_key": {"projects/demo": "prj_2"}, "projects": {"prj_2": demo}}))
    elif sys.argv[2] == "roster":
        on = lambda front, **m: {"board": "demo", "front": front, "kind": "agent", "projects": [{"project": "projects/demo", "front": front, **m}]}
        print(json.dumps({"schema": 1, "generated": now, "board": "demo", "fields": {"back": "demo-second"}, "projects": {"projects/demo": {"board": "demo", "id": "prj_2"}},
                          "agents": {"demo-front": on(True), "demo-lead": on(False, roles=["keeper"])}}))
    else:
        print(json.dumps({"sessions": {}}))
    sys.exit(0)
open(os.path.join(t, "attempts"), "a").write(sys.argv[2] + "\n")
if sys.argv[2] in os.environ.get("STUB_REFUSE", "").split(): print("[403] not a member of this board"); sys.exit(1)
PY
ln -s "$ROOT"/lib/* "$T/stub/lib/"; rm "$T/stub/lib/promise-alert.sh" "$T/stub/lib/common.sh"
cp "$LIB_PROMISE_ALERT" "$T/stub/lib/promise-alert.sh"
# shellcheck disable=SC2016
printf '. %q\n_inbox_push() { [ "$1" = "${STUB_LIVE:-}" ]; }\n' "$LIB_COMMON" > "$T/stub/lib/common.sh"
served() { env -u SALA_STACKSHOT_CLIENT -u SALA_STACKSHOT_DIR SALA_RECORD_LIVE=on SALA_RECORD_LIVE_TTL=0 SALA_PROJECT_RECORD="$T/no-file.json" \
    SALA_ROSTER_FILE="$T/no-roster.json" STUB_DIR="$T" SALA_ALERT_MESSAGE_TO=demo-backup bash "$T/stub/lib/promise-alert.sh" "$@"; }
tell() { : > "$T/attempts"; out=$(echo "a promise is overdue" | served "$1" 2>/dev/null); rc=$?; }
check "the server's record: the lead, the back session in the front's place, the spawner" "$(served --who demo-worker </dev/null | xargs)" "demo-lead demo-second demo-boss"
check "a late front agent: its back session first" "$(served --who demo-front </dev/null | xargs)" "demo-second demo-lead demo-boss"
STUB_LIVE=demo-lead tell demo-worker
check "a local lead: its inbox, no board message" "$rc:$out:$(cat "$T/attempts")" "0:demo-lead:"
tell demo-worker
check "a lead on another machine: a board message to it" "$rc:$out:$(xargs < "$T/attempts")" "0:demo-lead:demo-lead"
STUB_REFUSE=demo-lead tell demo-worker
check "the lead's refused: the configured name" "$rc:$out:$(xargs < "$T/attempts")" "0:demo-backup:demo-lead demo-backup"
STUB_REFUSE="demo-lead demo-backup" tell demo-worker
check "every send refused: exit 5" "$rc:$out" "5:"
: > "$T/no-record"
check "no record at all: the spawner is what is known" "$(served --who demo-worker </dev/null | xargs)" "demo-boss"
tell demo-alone
check "nobody known: the configured name" "$rc:$out:$(xargs < "$T/attempts")" "0:demo-backup:demo-backup"

# when a job-ok is held, and what follows a session (lib/common.sh _alert_job_held, alert_job_rename, alert_job_drop)
left() {  # <state lines…> -- <alert-jobs file=unit…> → the files left, then the units a job-ok was sent for
    # shellcheck source=/dev/null
    ( . "$LIB_COMMON"; SALA_STATE_DIR=$T/held; rm -rf "$T/held"; mkdir -p "$T/held/alert-jobs"; : > "$T/jobs"
      while [ "$1" != -- ]; do echo "$1" >> "$T/held/stuck.state"; shift; done; shift
      for kv in "$@"; do echo "${kv#*=}" > "$T/held/alert-jobs/${kv%%=*}"; done
      ${DO:-alert_job_flush} >/dev/null 2>&1
      echo "$(ls "$T/held/alert-jobs" | sed -E 's/\.[0-9]+\.over$/.over/' | xargs):$(awk \
          '$1 == "job-ok" {print $2}' "$T/jobs" | xargs)" )
}
echo up > "$T/mode"; now=$(date +%s); old="question.demo.$now.over=sala-question.demo.1"
check "an ended question: job-ok" "$(left -- "$old")" ":sala-question.demo.1"
check "a newer question of the session waits, not told yet: held, the alert open again" \
    "$(left s.demo.hash=h2 -- "$old")" "question.demo:"
check "a newer alert of the session holds the item: the old job-ok is not sent" \
    "$(left -- "$old" question.demo=sala-question.demo.2)" "question.demo:"
check "another session's question holds nothing" "$(left s.demo2.hash=h2 -- "$old")" ":sala-question.demo.1"
check "a rename takes the open and the ended alerts along" \
    "$(DO='alert_job_rename demo renamed' left -- "$old" promise.demo=sala-promise.demo.3)" \
    "promise.renamed question.renamed.over:"
check "a retired session's alerts are over, both kinds" \
    "$(DO='alert_job_drop demo' left -- question.demo=sala-question.demo.1 promise.demo=sala-promise.demo.3)" \
    "promise.demo.over question.demo.over:"
exit "$fail"
