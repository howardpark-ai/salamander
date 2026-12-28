#!/usr/bin/env bash
# Where sala reads stackshot's project record and roles list from (lib/stackshot_record.py, `record_file_r` in lib/common.sh, docs/stackshot-contracts.md interface 20).
# stackshot is asked FIRST, by its address, through its client (`get projects-record` for the record, `get roles` for the list, under a timeout, stdin closed); the file copy
# the puller writes is read ONLY when stackshot cannot be reached, and its age is said (the refusal, the source line, one line in salamander-record.log). A stub client
# (no network, no real stackshot) answers from files this suite writes, or is down, hangs, or answers what sala cannot read. Checked:
#   the shell reader (project_record_agent, project_for_name, retire_project_of, rename_record_plan, record_note) · the Python reader (lib/stackshot_record.py as a command and
#   as bgagents.py uses it) · a live answer beats a file copy that says something else, and a file copy is never read while stackshot answers · stackshot down, hanging, not JSON,
#   with no record to give: the file copy, its age said, the log line (one per five minutes, not one per read) · a stale copy answers nothing and says so · the answer kept for a few
#   seconds (one ask for many reads) and a failed ask kept as long · the one copy a rename reads for both its names · SALA_RECORD_LIVE=off and no client: the file alone, no ask ·
#   a stackshot that predates `get projects-record` (404 no such read): `get state-files` is read once instead, its `projects` member is the record, one log line says so, no error;
#   a stackshot that is merely down is not asked twice.
# Isolated HOME in a temp folder (locked while the suite runs, removed at the end), no tmux, no process started but bash, python3 and the stub (a `sleep` it starts ends by itself).
# Usage: bash tests/recordlive.sh   (exit 0 = pass; under a minute)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r bgagents.py; export LIB_BGAGENTS_PY_DIR=$LIB_DIR
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r stackshot_record.py; export LIB_STACKSHOT_RECORD_PY=$LIB_FILE
T=""
trap '[ -n "$T" ] && rm -rf "$T"' EXIT
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-reclive.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
export HOME="$T/home"; mkdir -p "$HOME/.claude" "$HOME/.config/salamander" "$HOME/.local/state/stackshot"
unset SALA_STACKSHOT_DIR SALA_STACKSHOT_CLIENT STACKSHOT_CLIENT SALA_RECORD_LIVE SALA_RECORD_LIVE_TIMEOUT SALA_RECORD_PIN
export SALA_RECORD_LIVE_TTL=0 XDG_STATE_HOME="$HOME/.local/state"
FILE_REC="$HOME/.local/state/stackshot/projects.json"; FILE_ROLES="$HOME/.local/state/stackshot/roles.json"
LIVE_REC="$HOME/ss-projects.json"; LIVE_ROLES="$HOME/ss-roles.json"; CALLS="$HOME/ss-calls.txt"; MODE="$HOME/ss-mode"; LOG="$HOME/.claude/salamander-record.log"
has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }

# the stub stackshot client: `get projects-record` gives the record itself ($LIVE_REC), `get state-files` gives {"projects": <$LIVE_REC>} (what an older stackshot has), `get roles` gives
# $LIVE_ROLES; every call is logged with whether stdin was closed;
# $MODE: ok (default) | down (exit 1, "[0] not reached") | hang (sleeps 30 s) | junk (exit 0, not JSON) | norecord (no record in the answer)
#        | old (an older stackshot: `get projects-record` is "[404] no such read", the client's own line and exit 1; state-files answers) | olddown (as old, and state-files is not reached)
cat > "$HOME/fake-ss.py" <<'PY'
import json, os, select, sys, time
home = os.environ["HOME"]; a = sys.argv[1:]
closed = bool(select.select([sys.stdin], [], [], 0)[0])      # stdin at its end (/dev/null) is readable at once; an open, idle pipe is not
open(home + "/ss-calls.txt", "a").write(" ".join(a) + (" stdin-closed" if closed else " stdin-open") + "\n")
mode = open(home + "/ss-mode").read().strip() if os.path.exists(home + "/ss-mode") else "ok"
if mode == "down": sys.stderr.write("stackshot: not reached [0] connection refused\n"); sys.exit(1)
if mode == "hang": time.sleep(30)
if mode == "junk": print("this is not json"); sys.exit(0)
if a == ["get", "projects-record"]:
    if mode in ("old", "olddown"): print("[404] no such read: registry | rules | brief | roles | state-files | project"); sys.exit(1)
    print(json.dumps(None if mode == "norecord" else json.load(open(home + "/ss-projects.json")))); sys.exit(0)
if a == ["get", "state-files"]:
    if mode == "olddown": sys.stderr.write("stackshot: state-files not read [0] URLError: connection refused\n"); sys.exit(1)
    print(json.dumps({"host": "stub", "generated": "2026-01-01T00:00:00Z", "projects": None if mode == "norecord" else json.load(open(home + "/ss-projects.json")), "fleet": {}, "versions": None, "advertised_commit": ""})); sys.exit(0)
if a == ["get", "roles"]:
    print(open(home + "/ss-roles.json").read()); sys.exit(0)
if a[:2] == ["get", "roster"]:
    f = home + "/ss-roster%s.json" % ("." + a[3] if len(a) == 4 and a[2] == "--board" else "")
    if not os.path.exists(f): print("[404] no such read: roster"); sys.exit(1)
    print(open(f).read()); sys.exit(0)
sys.stderr.write("stub: unexpected %s\n" % " ".join(a)); sys.exit(2)
PY

# mkrec <file> <age in seconds> <key:agent:front|back>… : a schema 1 project record written that many seconds ago, each agent on its project
cat > "$HOME/mkrec.py" <<'PY'
import datetime, json, sys
out, age = sys.argv[1], int(sys.argv[2])
gen = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=age)).strftime("%Y-%m-%dT%H:%M:%SZ")
d = {"schema": 1, "generated": gen, "projects": {}, "by_key": {}}
for spec in sys.argv[3:]:
    key, name, side = spec.split(":")
    pid = "prj_" + format(abs(hash(key)) % 16 ** 8, "08x")
    p = d["projects"].setdefault(pid, {"id": pid, "key": key, "keeper": "", "agents": {}}); d["by_key"][key] = pid
    p["agents"][name] = {"front": side == "front", "role": name.rsplit("-", 1)[-1], "mandate_line": "a line"}
json.dump(d, open(out, "w"))
PY
# mkroles <file> <age> <name:project:role>… : the roles list
cat > "$HOME/mkroles.py" <<'PY'
import datetime, json, sys
out, age = sys.argv[1], int(sys.argv[2])
gen = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=age)).strftime("%Y-%m-%dT%H:%M:%SZ")
d = {"generated": gen, "sessions": {}}
for spec in sys.argv[3:]:
    n, p, r = spec.split(":"); d["sessions"][n] = {"project": p, "role": r, "live": True}
json.dump(d, open(out, "w"))
PY
# mkroster <file> <board> <name:project:flags | place:project:board>… : a board's roster; flags: front surface keeper lead builder member, comma separated
cat > "$HOME/mkroster.py" <<'PY'
import datetime, json, sys
out, board = sys.argv[1], sys.argv[2]
d = {"schema": 1, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "board": board, "agents": {}, "projects": {}}
for spec in sys.argv[3:]:
    a, key, rest = spec.split(":")
    if a == "place": d["projects"][key] = {"board": rest, "id": ""}; continue
    f = rest.split(",")
    d["projects"].setdefault(key, {"board": board, "id": ""})
    e = d["agents"].setdefault(a, {"board": board, "kind": "agent", "front": False, "projects": []})
    if "front" in f: e["front"] = True
    if "surface" in f: e["kind"] = "surface"
    e["projects"].append({"project": key, "id": "", "front": "front" in f, "roles": [r for r in f if r in ("keeper", "lead", "builder")]})
json.dump(d, open(out, "w"))
PY
mkroster() { python3 -I "$HOME/mkroster.py" "$@"; }
mkrec() { python3 -I "$HOME/mkrec.py" "$@"; }
mkroles() { python3 -I "$HOME/mkroles.py" "$@"; }
mode() { if [ "$1" = ok ]; then rm -f "$MODE"; else echo "$1" > "$MODE"; fi; }
calls() { local n; n=$(grep -c "^get $1" "$CALLS" 2>/dev/null); echo "${n:-0}"; }   # (grep -c prints 0 and exits 1)
reset() { : > "$CALLS"; rm -f "$LOG" "$MODE" "$HOME/.local/state/salamander/record-live"/*; }

# sx <script>: a fresh bash with lib/common.sh sourced under an empty config; the settings the caller exports are the suite's
sx() { SALA_CONFIG=/dev/null SALA_ROOT="$ROOT" SALA_PROJECT_RECORD="$FILE_REC" SALA_ROLES_FILE="$FILE_ROLES" bash -c '. "$LIB_COMMON"; '"$1" 2>&1; }
export SALA_STACKSHOT_CLIENT="$HOME/fake-ss.py"

echo "== stackshot answers: its answer is read, the file copy is not"
mkrec "$FILE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-oldcopy:back
mkrec "$LIVE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-newcomer:back
mkroster "$HOME/ss-roster.json" main alpha-main:projects/alpha:front alpha-newcomer:projects/alpha:builder; mkroles "$HOME/ss-roles.json" 5   # the roles list says which of them is retired
reset
got=$(sx 'project_record_agent "" alpha-newcomer; echo "rc=$?"')
[ "$got" = "listed on projects/alpha
rc=0" ] && ok "a name only stackshot lists: listed (rc 0), though the file copy does not have it" || bad "live-only name: '$got'"
got=$(sx 'project_record_agent "" alpha-oldcopy; echo "rc=$?"')
has "$got" "rc=3" && has "$got" "on no project of the record" && ok "a name only the file copy lists: not listed (rc 3): the copy is not read while stackshot answers" || bad "copy-only name: '$got'"
got=$(sx 'project_record_agent projects/alpha alpha-newcomer back; echo "rc=$?"')
has "$got" "rc=0" && ok "the spawn gate's own question (the name on the project's map, the role): answered from stackshot" || bad "gate question: '$got'"
[ "$(calls projects-record)" = 3 ] && ok "each read asked stackshot (the answer is not kept here: SALA_RECORD_LIVE_TTL=0)" || bad "ask count: $(calls projects-record)"
grep -q "get projects-record stdin-closed" "$CALLS" && ! grep -q "stdin-open" "$CALLS" && ok "every ask ran with stdin closed" || bad "stdin: $(cat "$CALLS")"
[ ! -s "$LOG" ] && ok "a live answer writes no log line" || bad "log on a live answer: $(cat "$LOG")"
got=$(sx 'record_note projects')
[ -z "$got" ] && ok "record_note is empty when stackshot answered" || bad "note on live: '$got'"
got=$(sx 'project_for_name alpha-newcomer; echo "rc=$?"')
[ "$got" = "projects/alpha
rc=0" ] && ok "project_for_name reads stackshot's answer too" || bad "project_for_name: '$got'"
rm -f "$HOME/ss-roster.json" "$HOME/ss-roles.json"   # the sections below are about the record and the roles list alone

echo "== stackshot cannot be reached: the file copy, its age said"
mkrec "$FILE_REC" 125 projects/alpha:alpha-main:front projects/alpha:alpha-oldcopy:back
for m in down junk norecord; do
    reset; mode "$m"
    got=$(sx 'project_record_agent "" alpha-oldcopy; echo "rc=$?"')
    has "$got" "rc=0" && ok "stackshot $m: the copy answers (alpha-oldcopy listed)" || bad "$m: '$got'"
    n=$(sx 'record_note projects')
    has "$n" "stackshot did not answer" && has "$n" "$FILE_REC is 2 min" && ok "stackshot $m: the note says it did not answer and the copy's age" || bad "$m note: '$n'"
    has "$(cat "$LOG" 2>/dev/null)" "is 2 min" && ok "stackshot $m: a line in salamander-record.log with the age" || bad "$m log: $(cat "$LOG" 2>/dev/null)"
done
reset; mode down
sx 'project_record_agent "" alpha-oldcopy >/dev/null; project_record_agent "" alpha-main >/dev/null; record_note projects >/dev/null'
[ "$(wc -l < "$LOG")" = 1 ] && ok "three reads in a row leave one log line, not three" || bad "log lines: $(wc -l < "$LOG")"
reset; mode junk
n=$(sx 'record_note projects'); has "$n" "not JSON" && ok "an answer that is not JSON: the note says so" || bad "junk note: '$n'"
reset; mode norecord
n=$(sx 'record_note projects'); has "$n" "no project record to give" && ok "an answer with no record in it: the note says so" || bad "norecord note: '$n'"
reset; mode hang
t0=$SECONDS; got=$(SALA_RECORD_LIVE_TIMEOUT=1 sx 'project_record_agent "" alpha-oldcopy; echo "rc=$?"'); t1=$((SECONDS - t0))
has "$got" "rc=0" && [ "$t1" -lt 10 ] && ok "stackshot hangs: given up after the timeout (${t1} s), the copy answers" || bad "hang: ${t1} s '$got'"
n=$(SALA_RECORD_LIVE_TIMEOUT=1 sx 'record_note projects'); has "$n" "no answer within 1 s" && ok "the note names the timeout" || bad "hang note: '$n'"

echo "== a copy that is too old answers nothing, and the refusal says why"
mkrec "$FILE_REC" 64800 projects/alpha:alpha-main:front
reset; mode down
got=$(sx 'project_record_agent "" alpha-main; echo "rc=$?"')
has "$got" "rc=1" && has "$got" "stale (written 648" && has "$got" "stackshot did not answer" && has "$got" "is 18 h old" && has "$got" "answers nothing" && ok "a stale copy: refused (rc 1) with the stale age, that stackshot was asked first, and the copy's age (18 h)" || bad "stale: '$got'"
rm -f "$FILE_REC"; reset; mode down
got=$(sx 'project_record_agent "" alpha-main; echo "rc=$?"')
has "$got" "rc=1" && has "$got" "no project record at $FILE_REC" && has "$got" "stackshot did not answer" && ok "no copy and no answer: refused, both said" || bad "no copy: '$got'"
mkrec "$FILE_REC" 5 projects/alpha:alpha-main:front

echo "== the answer is kept for a few seconds, a failed ask as long (SALA_RECORD_LIVE_TTL)"
reset; mode ok
sx 'SALA_RECORD_LIVE_TTL=60; for i in 1 2 3; do project_record_agent "" alpha-newcomer >/dev/null; done'
[ "$(calls projects-record)" = 1 ] && ok "three reads inside the keeping time: one ask" || bad "kept asks: $(calls projects-record)"
mkrec "$LIVE_REC" 5 projects/alpha:alpha-main:front
got=$(sx 'SALA_RECORD_LIVE_TTL=60; project_record_agent "" alpha-newcomer; echo "rc=$?"')
has "$got" "rc=0" && ok "within the keeping time the kept answer is read (what stackshot said a moment ago)" || bad "kept answer: '$got'"
got=$(sx 'project_record_agent "" alpha-newcomer; echo "rc=$?"')
has "$got" "rc=3" && ok "with no keeping time the next read asks again and sees the change" || bad "fresh ask: '$got'"
mkrec "$LIVE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-newcomer:back
reset; mode down
sx 'SALA_RECORD_LIVE_TTL=60; for i in 1 2 3; do project_record_agent "" alpha-main >/dev/null; done'
[ "$(calls projects-record)" = 1 ] && ok "a failed ask is kept as long: three reads, one ask (a dead server costs one wait, not three)" || bad "failed asks: $(calls projects-record)"

echo "== one copy for the two names of a rename"
reset; mode ok
mkrec "$LIVE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-newcomer:back
got=$(sx 'rename_record_plan alpha-newcomer alpha-renamed; echo "rc=$? hub=$RL_HUB why=$RL_WHY"')
has "$got" "rc=0 hub=projects/alpha" && ok "rename_record_plan: OLD on a project, NEW on none (from stackshot's answer)" || bad "rename plan: '$got'"
[ "$(calls projects-record)" = 1 ] && ok "the two names are read from one answer: stackshot is asked once" || bad "rename asks: $(calls projects-record)"
reset; mode down
got=$(sx 'rename_record_plan alpha-main alpha-renamed; echo "rc=$? hub=$RL_HUB"')
has "$got" "rc=0 hub=projects/alpha" && ok "stackshot down: the file copy decides the rename (OLD is on it)" || bad "rename on the copy: '$got'"

echo "== the roles list: stackshot first, the copy when it does not answer (retire_project_of)"
mkroles "$LIVE_ROLES" 5 gamma-worker:projects/live-project:back
mkroles "$FILE_ROLES" 130 gamma-worker:projects/copy-project:back
reset
got=$(sx 'retire_project_of gamma-worker; echo "$RETIRE_PROJ | $RETIRE_PROJ_SRC"')
[ "$got" = "projects/live-project | stackshot's roles list (client.py get roles)" ] && ok "retire: the project is the one stackshot's list gives, not the copy's" || bad "retire live: '$got'"
mode down
got=$(sx 'retire_project_of gamma-worker; echo "$RETIRE_PROJ | $RETIRE_PROJ_SRC"')
has "$got" "projects/copy-project |" && has "$got" "the file copy:" && has "$got" "is 2 min" && has "$got" "stackshot did not answer" && ok "retire, stackshot down: the copy's project, and the source line says it is a copy and how old" || bad "retire copy: '$got'"
mkroles "$FILE_ROLES" 64800 gamma-worker:projects/copy-project:back
got=$(sx 'retire_project_of gamma-worker; echo "[$RETIRE_PROJ] | $RETIRE_PROJ_SRC"')
has "$got" "[projects/copy-project]" && has "$got" "is 18 h old" && ok "retire, an 18 h copy: read as before (the name is all it asks), and the source line says how old the copy is" || bad "retire stale copy: '$got'"

echo "== the Python reader, as a command and as bgagents.py uses it"
mkrec "$LIVE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-newcomer:back
mkrec "$FILE_REC" 125 projects/alpha:alpha-main:front projects/alpha:alpha-oldcopy:back
mkroles "$LIVE_ROLES" 5 alpha-newcomer:projects/alpha:back
mkroles "$FILE_ROLES" 125 alpha-oldcopy:projects/alpha:back
reset
out=$(python3 -I "$LIB_STACKSHOT_RECORD_PY" resolve projects --fallback "$FILE_REC" --max-age 600 --client "$SALA_STACKSHOT_CLIENT" --state-dir "$HOME/.local/state/salamander" --log-dir "$HOME/.claude" --ttl 0); rc=$?
IFS=$'\t' read -r p s n w <<< "$out"
[ "$rc" = 0 ] && [ "$s" = live ] && [ -z "$n" ] && [ "$p" != "$FILE_REC" ] && python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d["schema"]==1 and "alpha-newcomer" in d["projects"][d["by_key"]["projects/alpha"]]["agents"] else 1)' "$p" && ok "the command: source live, a file holding stackshot's record (schema 1)" || bad "command live: rc=$rc '$out'"
mode down
out=$(python3 -I "$LIB_STACKSHOT_RECORD_PY" resolve projects --fallback "$FILE_REC" --max-age 600 --client "$SALA_STACKSHOT_CLIENT" --state-dir "$HOME/.local/state/salamander" --log-dir "$HOME/.claude" --ttl 0); rc=$?
IFS=$'\t' read -r p s n w <<< "$out"
[ "$rc" = 0 ] && [ "$s" = file ] && [ "$p" = "$FILE_REC" ] && has "$n" "is 2 min" && [ -n "$w" ] && ok "the command, stackshot down: source file, the copy's path, its age and why stackshot did not answer" || bad "command down: rc=$rc '$out'"
out=$(python3 -I "$LIB_STACKSHOT_RECORD_PY" resolve projects --fallback "$HOME/nothing.json" --max-age 600 --client "$SALA_STACKSHOT_CLIENT" --state-dir "$HOME/.local/state/salamander" --log-dir "$HOME/.claude" --ttl 0); rc=$?
IFS=$'\t' read -r p s n w <<< "$out"
[ "$rc" = 1 ] && [ "$s" = none ] && [ "$p" = "$HOME/nothing.json" ] && ok "the command, nothing to read: exit 1, source none, the copy's path still printed" || bad "command none: rc=$rc '$out'"
python3 -I "$LIB_STACKSHOT_RECORD_PY" resolve nothing >/dev/null 2>&1; [ $? = 2 ] && ok "a bad kind is a usage error (exit 2)" || bad "bad kind exit"
cat > "$HOME/bg.py" <<'PY'
import os, sys, time
sys.path.insert(0, sys.argv[1]); import bgagents
now = int(time.time())
print(bgagents.agent_on_map("projects/alpha", "alpha-newcomer", now), bgagents.agent_on_map("projects/alpha", "alpha-oldcopy", now))
print(bgagents.record_link("alpha-newcomer", "projects/alpha", "back", now)[0], bgagents.roles_link("alpha-newcomer", "projects/alpha", "back", now)[0])
print(bgagents.record_link("alpha-oldcopy", "projects/alpha", "back", now)[0], bgagents.roles_link("alpha-oldcopy", "projects/alpha", "back", now)[0])
PY
export SALA_PROJECT_RECORD="$FILE_REC" SALA_ROLES_FILE="$FILE_ROLES" SALA_STATE_DIR="$HOME/.local/state/salamander" SALA_LOG_DIR="$HOME/.claude"
mode ok; reset
got=$(python3 -I -S "$HOME/bg.py" "$LIB_BGAGENTS_PY_DIR"); [ "$got" = "True False
ok ok
no no" ] && ok "bgagents.py, stackshot answering: the project record (agent_on_map, link 1) and the roles list (link 2) are stackshot's, the copy's names are not on them" || bad "bgagents live: '$got'"
reset; mode down
got=$(python3 -I -S "$HOME/bg.py" "$LIB_BGAGENTS_PY_DIR"); [ "$got" = "False True
no no
ok ok" ] && ok "bgagents.py, stackshot down: the copies answer" || bad "bgagents down: '$got'"
mkrec "$FILE_REC" 64800 projects/alpha:alpha-main:front
reset; mode down
got=$(python3 -I -S -c 'import sys,time; sys.path.insert(0, sys.argv[1]); import bgagents; r = bgagents.record_link("alpha-main", "projects/alpha", "front", int(time.time())); print(r[0] + " | " + r[1])' "$LIB_BGAGENTS_PY_DIR")
has "$got" "cannot | it is stale (written" && has "$got" "stackshot did not answer" && has "$got" "is 18 h old" && ok "bgagents.py: a stale copy is a link that cannot answer, and the reason says stackshot was asked and the copy's age" || bad "bgagents stale: '$got'"
unset SALA_PROJECT_RECORD SALA_ROLES_FILE SALA_STATE_DIR SALA_LOG_DIR
mkrec "$FILE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-oldcopy:back

echo '== a stackshot that predates `get projects-record`: 404, then `get state-files` once, one log line, no error'
mkrec "$FILE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-oldcopy:back
mkrec "$LIVE_REC" 5 projects/alpha:alpha-main:front projects/alpha:alpha-newcomer:back
reset; mode old
got=$(sx 'project_record_agent "" alpha-newcomer; echo "rc=$?"')
[ "$got" = "listed on projects/alpha
rc=0" ] && ok "old stackshot: the record is read from state-files' projects member (a name only stackshot lists is listed)" || bad "old read: '$got'"
got=$(sx 'project_record_agent "" alpha-oldcopy; echo "rc=$?"')
has "$got" "rc=3" && ok "old stackshot: the file copy is not read while it answers" || bad "old copy: '$got'"
[ "$(calls projects-record)" = 2 ] && [ "$(calls state-files)" = 2 ] && ok "each read asked projects-record first, then state-files once (no repeat of either)" || bad "old calls: $(calls projects-record) / $(calls state-files)"
n=$(sx 'record_note projects'); [ -z "$n" ] && ok "old stackshot: no note (it answered)" || bad "old note: '$n'"
[ "$(wc -l < "$LOG")" = 1 ] && has "$(cat "$LOG")" "state-files" && has "$(cat "$LOG")" 'no `get projects-record` read yet' && ok "old stackshot: one log line says the older read was used" || bad "old log: $(cat "$LOG" 2>/dev/null)"
! has "$(cat "$LOG")" "did not answer" && ok "and it is not worded as a failure" || bad "old log reads as failure"
reset; mode old
sx 'SALA_RECORD_LIVE_TTL=60; for i in 1 2 3; do project_record_agent "" alpha-newcomer >/dev/null; done'
[ "$(calls projects-record)" = 1 ] && [ "$(calls state-files)" = 1 ] && ok "old stackshot inside the keeping time: one ask of each verb" || bad "old kept: $(calls projects-record) / $(calls state-files)"
reset; mode olddown
got=$(sx 'project_record_agent "" alpha-oldcopy; echo "rc=$?"; record_note projects')
has "$got" "rc=0" && has "$got" "stackshot did not answer" && has "$got" 'has no `get projects-record` read (404)' && has "$got" '`get state-files` failed' && ok "old stackshot that is also down: the copy answers, the note names both asks" || bad "olddown: '$got'"
reset; mode down
sx 'project_record_agent "" alpha-oldcopy >/dev/null'
[ "$(calls projects-record)" = 1 ] && [ "$(calls state-files)" = 0 ] && ok "a stackshot that is down (not a 404) is asked once, never with the older read" || bad "down calls: $(calls projects-record) / $(calls state-files)"
reset; mode old
out=$(python3 -I "$LIB_STACKSHOT_RECORD_PY" resolve projects --fallback "$FILE_REC" --max-age 600 --client "$SALA_STACKSHOT_CLIENT" --state-dir "$HOME/.local/state/salamander" --log-dir "$HOME/.claude" --ttl 0); rc=$?
IFS=$'\t' read -r p s n w <<< "$out"
[ "$rc" = 0 ] && [ "$s" = live ] && [ -z "$n" ] && python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d["schema"]==1 and "alpha-newcomer" in d["projects"][d["by_key"]["projects/alpha"]]["agents"] else 1)' "$p" && ok "the command, old stackshot: source live, the file holds the record itself (not the state-files wrapper)" || bad "command old: rc=$rc '$out'"
mkroles "$LIVE_ROLES" 5 gamma-worker:projects/live-project:back
reset; mode old
got=$(sx 'retire_project_of gamma-worker; echo "$RETIRE_PROJ"')
[ "$got" = "projects/live-project" ] && ok "old stackshot: the roles list is read as before (get roles is unchanged)" || bad "old roles: '$got'"
mode ok

echo "== no ask at all: SALA_RECORD_LIVE=off, and a box with no client"
reset; mode ok
got=$(SALA_RECORD_LIVE=off sx 'project_record_agent "" alpha-newcomer; echo "rc=$?"')
has "$got" "rc=3" && [ "$(calls projects-record)" = 0 ] && ok "SALA_RECORD_LIVE=off: the copy alone, stackshot is not asked" || bad "live off: '$got' calls=$(calls projects-record)"
got=$(SALA_STACKSHOT_CLIENT= sx 'project_record_agent "" alpha-oldcopy; echo "rc=$?"; record_note projects')
has "$got" "rc=0" && [ "$(calls projects-record)" = 0 ] && [ ! -s "$LOG" ] && ok "no client on the box: the copy is read, nothing is asked, nothing is logged (the copy is all there is)" || bad "no client: '$got' log=$(cat "$LOG" 2>/dev/null)"
has "$got" "$FILE_REC is" && ok "and the note still says how old the copy is" || bad "no client note: '$got'"

echo "== a project's lead is told by role, not by a -main name (project_for_name, the lead line of project_record_agent)"
unset SALA_CHAT_SESSION; export SALA_RECORD_LIVE=off
mkrec "$FILE_REC" 5 projects/alpha:alpha-main:back projects/alpha:boss-main:front projects/zed:zed-main:front
got=$(SALA_CHAT_SESSION=boss-main sx 'project_for_name alpha-newcomer; echo "rc=$?"')
[ "$got" = "projects/alpha
rc=0" ] && ok "SALA_CHAT_SESSION set: a back -main agent is the project's lead, its name owns alpha-*" || bad "set, back lead: '$got'"
got=$(SALA_CHAT_SESSION=boss-main sx 'project_record_agent projects/alpha alpha-newcomer | sed -n 2p; project_record_agent projects/alpha alpha-gone | sed -n 2p')
[ "$got" = "alpha-main
alpha-main" ] && ok "SALA_CHAT_SESSION set: the lead line names the back -main agent, not the front session" || bad "set, lead line: '$got'"
got=$(SALA_CHAT_SESSION=zed-main sx 'project_for_name zed-builder; echo "rc=$?"')
has "$got" "rc=1" && ok "SALA_CHAT_SESSION set: the front session's own -main name owns no project" || bad "set, front -main: '$got'"
got=$(sx 'project_for_name zed-builder; echo "rc=$?"; project_for_name alpha-newcomer; echo "rc=$?"')
has "$got" "projects/zed" && has "$got" "rc=1" && ! has "$got" "projects/alpha" && ok "unset: a front row ending in -main still owns its prefix, a back one does not (unchanged)" || bad "unset: '$got'"
unset SALA_RECORD_LIVE

echo "== who is front and who is lead: stackshot's roster of the project's own board (lib/roster.py)"
ROSTER="$HOME/ss-roster.json"; OTHER="$HOME/ss-roster.other.json"; COPY="$HOME/.local/state/stackshot/roster.json"
recs="projects/alpha:alpha-engineer:back projects/alpha:alpha-helper:back projects/beta:beta-engineer:back projects/gamma:gamma-x-one:back projects/gamma:gamma-x-two:back projects/own:own-main:front projects/own:own-engineer:back projects/desk:desk-front:front"
mkrec "$LIVE_REC" 5 $recs; mkrec "$FILE_REC" 5 $recs; mkroles "$LIVE_ROLES" 5; mkroles "$FILE_ROLES" 5
base="desk-front:projects/desk:front alpha-engineer:projects/alpha:builder alpha-helper:projects/alpha:member own-engineer:projects/own:builder gm-engineer:projects/gamma:builder place:projects/beta:other"
mkroster "$ROSTER" main $base
mkroster "$OTHER" other other-front:projects/otherdesk:front beta-engineer:projects/beta:builder
# seats <project> → "<contact>|<kind>|<namer>", what the record check says of a name that is not on the project
seats() { local o; o=$(sx "project_record_agent projects/$1 ghost"); printf '%s|%s|%s' "$(sed -n 2p <<<"$o")" "$(sed -n 3p <<<"$o")" "$(sed -n 4p <<<"$o")"; }
is() { [ "$2" = "$3" ] && ok "$1" || bad "$1: got '$2', want '$3'"; }

reset
is "a project with no front agent of its own: the contact is its board's front agent, its name is still its builder's" "$(seats alpha)" "desk-front|board|alpha-engineer"
is "a project on another board: that board's roster is asked, and its front agent is the contact" "$(seats beta)" "other-front|board|beta-engineer"
grep -q "^get roster --board other stdin-closed" "$CALLS" && ok "the other board's roster was asked by name" || bad "calls: $(cat "$CALLS")"
is "a listed name's second line is the contact too" "$(sx 'project_record_agent projects/alpha alpha-helper' | sed -n 2p)" "desk-front"
is "a new name's project comes from the roster's builder, though the record has two background agents" "$(sx 'project_for_name gm-newbie')" "projects/gamma"
mkdir -p "$HOME/.local/bin"; printf '#!/bin/sh\n' > "$HOME/.local/bin/claude"; chmod +x "$HOME/.local/bin/claude"   # spawn looks for it before it suggests a name
got=$(env -u TMUX TMUX_TMPDIR="$T" SALA_CONFIG=/dev/null SALA_PROJECT_RECORD="$FILE_REC" SALA_ROLES_FILE="$FILE_ROLES" bash "$ROOT/bin/salamander" spawn --suggest-name --project projects/gamma --role back 2>&1)
case "$got" in gm-*) ok "a suggested name takes the prefix of the roster's builder" ;; *) bad "suggest-name: '$got'" ;; esac
! grep -q "roster fallback: project_record_agent projects/alpha" "$LOG" 2>/dev/null && ok "an answer the roster gives logs no fallback" || bad "fallback logged: $(cat "$LOG")"
got=$(SALA_CHAT_SESSION=desk-chat sx 'one_front_refuse desk-front projects/alpha >/dev/null 2>&1; echo $?; one_front_refuse other-front projects/beta >/dev/null 2>&1; echo $?; one_front_refuse desk-chat projects/beta >/dev/null 2>&1; echo $?' | paste -sd' ')
is "SALA_CHAT_SESSION set: --role front is open to the board's front agent and to that session" "$got" "0 0 0"
got=$(SALA_CHAT_SESSION=desk-chat sx 'one_front_refuse desk-front projects/beta >/dev/null 2>&1; echo $?; one_front_refuse alpha-engineer projects/alpha >/dev/null 2>&1; echo $?' | paste -sd' ')
is "and to nobody else: another board's front agent and a lead are refused" "$got" "1 1"

mkroster "$ROSTER" main $base own-main:projects/own:front
is "a project with its own front agent: that agent is the contact" "$(seats own)" "own-main||own-main"
is "a board that lists two front agents and no SALA_CHAT_SESSION: neither is picked, the contact is the lead" "$(seats alpha)" "alpha-engineer|lead|alpha-engineer"
is "two front agents: the one SALA_CHAT_SESSION names is the board's" "$(SALA_CHAT_SESSION=desk-front seats alpha)" "desk-front|board|alpha-engineer"

mkroster "$ROSTER" main $base alpha-helper:projects/alpha:keeper
is "the keeper is the lead before the builder" "$(seats alpha)" "desk-front|board|alpha-helper"
printf '{"generated": "%s", "sessions": {"alpha-helper": {"project": "projects/alpha", "role": "back", "retired": true}}}' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$LIVE_ROLES"
is "a retired keeper is passed over" "$(seats alpha)" "desk-front|board|alpha-engineer"
mkroles "$LIVE_ROLES" 5

mkroster "$ROSTER" main alpha-engineer:projects/alpha:builder alpha-helper:projects/alpha:member
reset
is "a board with no front agent: the contact is the project's lead" "$(seats alpha)" "alpha-engineer|lead|alpha-engineer"

echo "== the roster cannot be read: the record answers as before, and each use is logged"
rm -f "$ROSTER" "$OTHER"; reset
is "two background agents in the record: no lead, no contact" "$(seats alpha)" "||"
is "one background agent in the record: it is the contact" "$(seats beta)" "beta-engineer|lead|beta-engineer"
is "the record's front agent is still the contact" "$(seats own)" "own-main||own-main"
grep -q "roster fallback: project_record_agent projects/alpha: unreadable" "$LOG" && ok "the log names the reader, the project and why" || bad "log: $(cat "$LOG" 2>/dev/null)"
seats alpha >/dev/null; seats alpha >/dev/null
is "the same line is logged once an hour, not once a read" "$(grep -c "roster fallback: project_record_agent projects/alpha" "$LOG")" "1"
got=$(sx 'project_record_agent projects/own own-engineer back >/dev/null; echo $?')
is "a listed agent still passes the record check" "$got" "0"
got=$(SALA_CHAT_SESSION=desk-chat sx 'one_front_refuse desk-chat projects/alpha >/dev/null 2>&1; echo $?; one_front_refuse desk-front projects/alpha >/dev/null 2>&1; echo $?' | paste -sd' ')
is "SALA_CHAT_SESSION set and no roster: that session alone may be front, as before" "$got" "0 1"
mkroster "$COPY" main $base own-main:projects/own:front; reset; mode down; export SALA_CHAT_SESSION=desk-front
is "stackshot down: the roster's file copy answers" "$(seats alpha)" "desk-front|board|alpha-engineer"
unset SALA_CHAT_SESSION; mode ok; rm -f "$COPY"

echo "== what lib/roster.py is told: the settings as this shell reads them"
mkrec "$LIVE_REC" 5 projects/delta:delta-main:back projects/delta:delta-helper:back; reset
is "an invalid SALA_CHAT_SESSION counts as unset in lib/roster.py too: a back -main agent is no front" "$(SALA_CHAT_SESSION='not a name' seats delta)" "||"
mkrec "$LIVE_REC" 5 $recs
# cfg_seats <config line> → seats alpha under a config file holding that line, not exported
cfg_seats() { printf '%s\n' "$1" > "$HOME/roster.conf"; env -u SALA_ROSTER_FILE -u SALA_ROSTER_MAX_AGE SALA_CONFIG="$HOME/roster.conf" SALA_ROOT="$ROOT" SALA_PROJECT_RECORD="$FILE_REC" SALA_ROLES_FILE="$FILE_ROLES" bash -c '. "$LIB_COMMON"; project_record_agent projects/alpha ghost' 2>&1 | sed -n '2,4p' | paste -sd'|'; }
mkroster "$HOME/elsewhere-roster.json" main $base; reset; mode down
is "SALA_ROSTER_FILE set in the config file: lib/roster.py reads that copy" "$(cfg_seats "SALA_ROSTER_FILE=$HOME/elsewhere-roster.json")" "desk-front|board|alpha-engineer"
mkroster "$ROSTER" main $base; sed -i 's/"generated": "[^"]*"/"generated": "'"$(date -u -d '2 hours ago' +%Y-%m-%dT%H:%M:%SZ)"'"/' "$ROSTER"; reset
is "SALA_ROSTER_MAX_AGE set in the config file: a two hour old roster is still read" "$(cfg_seats SALA_ROSTER_MAX_AGE=86400)" "desk-front|board|alpha-engineer"
rm -f "$ROSTER" "$HOME/elsewhere-roster.json" "$HOME/roster.conf"

[ "$fail" = 0 ] && echo "recordlive: pass" || echo "recordlive: FAIL"
exit "$fail"
