#!/usr/bin/env bash
# The reply class record (lib/hook.sh, THE REPLY CLASS): `hook stop` appends one JSON line per turn to <state>/replyclass/<session id>.jsonl, the
# facts that tell a "pre-answer" turn (an open `sala motion` line, or background work) from an "answer".
# Checks: a pre-answer from an open line; from a background task; from a cron; an answer with neither; a done line not counted, a ready line counted;
# two turns keep two records and the file is replaced by a rename (a new inode, no temporary file left); a malformed payload, a payload without
# background_tasks and a row with no name leave the hook as it was (exit 0, nothing on stdout, the busy record as before) and write no record; a
# replyclass folder that cannot be written (a file in its place) leaves the hook's output and the busy record as before; pruning (a record and a file
# older than 14 days go on the next write, a fresh one stays).
# No tmux, no fake claude: the hook reads the payload, the registry row and the motion file. Isolated HOME, locked while the suite runs.
# Usage: bash tests/replyclass.sh   (exit 0 = pass; seconds)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_MOTION_DIR SALA_SET SALA_SET_SELF
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec 9< "$HOME"; flock 9      # the temp folder stays locked while the suite runs (systemd-tmpfiles ageing honors it)
cleanup() { rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
mkdir -p "$HOME/.claude/sessions" "$HOME/.local/state/salamander/motion"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off
SALA="$ROOT/bin/salamander"
STATE="$HOME/.local/state/salamander"; RC="$STATE/replyclass"
fail=0
row() {  # row <pid> <uuid> <name> — an idle registry row (a flip stamped at once, so no detached waiter is left behind)
    printf '{"pid":%s,"sessionId":"%s","name":"%s","status":"idle","statusUpdatedAt":%s000,"version":"9.9.9"}\n' "$1" "$2" "$3" "$(date +%s)" > "$HOME/.claude/sessions/$1.json"
}
stop_hook() { printf '%s' "$1" | "$SALA" hook stop; }
lines() { wc -l < "$RC/$1.jsonl" 2>/dev/null || echo 0; }
field() { python3 -I -c 'import json,sys; l=open(sys.argv[1]).read().splitlines()[int(sys.argv[3])]; print(json.loads(l)[sys.argv[2]])' "$RC/$1.jsonl" "$2" "${3:--1}"; }   # <uuid> <key> [line]
motion() { printf '{"v":1,"lines":[%s]}\n' "$2" > "$STATE/motion/$1.json"; }   # <name> <lines json>
U1=$(uuid 1); U2=$(uuid 2); U3=$(uuid 3); U4=$(uuid 4); U5=$(uuid 5)
NOW=$(date +%s)

echo "== the class from the facts"
row 101 "$U1" alpha; motion alpha '{"text":"look into the bug","at":1}'
out=$(stop_hook "{\"session_id\":\"$U1\",\"background_tasks\":[],\"session_crons\":[]}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && ok "an open line: exit 0, silent" || bad "rc=$rc out='$out'"
[ "$(field "$U1" class)" = pre-answer ] && [ "$(field "$U1" open_lines)" = 1 ] && [ "$(field "$U1" background)" = 0 ] && [ "$(field "$U1" session)" = "$U1" ] && [ "$(field "$U1" v)" = 1 ] \
    && ok "pre-answer from an open line (open_lines=1, background=0)" || bad "open line: $(cat "$RC/$U1.jsonl" 2>/dev/null)"
t=$(field "$U1" at); [ "$t" -ge "$NOW" ] && [ "$t" -le "$(( $(date +%s) + 1 ))" ] && ok "at is the epoch second of the Stop" || bad "at=$t"

row 102 "$U2" beta
stop_hook "{\"session_id\":\"$U2\",\"background_tasks\":[{\"id\":\"t1\",\"type\":\"shell\",\"status\":\"running\",\"description\":\"a build\"}],\"session_crons\":[]}" >/dev/null
[ "$(field "$U2" class)" = pre-answer ] && [ "$(field "$U2" open_lines)" = 0 ] && [ "$(field "$U2" background)" = 1 ] && ok "pre-answer from a background task (background=1)" || bad "task: $(cat "$RC/$U2.jsonl" 2>/dev/null)"
stop_hook "{\"session_id\":\"$U2\",\"background_tasks\":[],\"session_crons\":[{\"id\":\"c\",\"schedule\":\"0 9 * * *\",\"recurring\":true,\"prompt\":\"check\"}]}" >/dev/null
[ "$(field "$U2" class)" = pre-answer ] && [ "$(field "$U2" background)" = 1 ] && ok "pre-answer from a cron alone (background=1)" || bad "cron: $(cat "$RC/$U2.jsonl")"
stop_hook "{\"session_id\":\"$U2\",\"background_tasks\":[{\"id\":\"a\",\"type\":\"shell\"},{\"id\":\"b\",\"type\":\"shell\"}],\"session_crons\":[{\"id\":\"c\"}]}" >/dev/null
[ "$(field "$U2" background)" = 3 ] && ok "tasks and crons are added (3)" || bad "sum: $(field "$U2" background)"

row 103 "$U3" gamma
stop_hook "{\"session_id\":\"$U3\",\"background_tasks\":[],\"session_crons\":[]}" >/dev/null
[ "$(field "$U3" class)" = answer ] && [ "$(field "$U3" open_lines)" = 0 ] && [ "$(field "$U3" background)" = 0 ] && ok "answer: no line file, nothing in flight" || bad "answer: $(cat "$RC/$U3.jsonl" 2>/dev/null)"
motion gamma '{"text":"finished","at":1,"done":5},{"text":"  ","at":2}'
stop_hook "{\"session_id\":\"$U3\",\"background_tasks\":[]}" >/dev/null
[ "$(field "$U3" class)" = answer ] && [ "$(field "$U3" open_lines)" = 0 ] && ok "a done line and a blank line are not open lines" || bad "done: $(cat "$RC/$U3.jsonl")"
motion gamma '{"text":"waiting on the owner","at":1,"ready":9},{"text":"another","at":2}'
stop_hook "{\"session_id\":\"$U3\",\"background_tasks\":[]}" >/dev/null
[ "$(field "$U3" class)" = pre-answer ] && [ "$(field "$U3" open_lines)" = 2 ] && ok "a ready line is open: both counted (open_lines=2)" || bad "ready: $(cat "$RC/$U3.jsonl")"
motion gamma 'not json'
stop_hook "{\"session_id\":\"$U3\",\"background_tasks\":[]}" >/dev/null
[ "$(lines "$U3")" = 4 ] && [ "$(field "$U3" class)" = answer ] && ok "an unreadable line file reads as no lines; every Stop appended a record (4)" || bad "unreadable: lines=$(lines "$U3")"

echo "== atomic write: the file is replaced by a rename, no temporary file stays"
i1=$(stat -c %i "$RC/$U3.jsonl"); stop_hook "{\"session_id\":\"$U3\",\"background_tasks\":[]}" >/dev/null; i2=$(stat -c %i "$RC/$U3.jsonl")
[ "$i1" != "$i2" ] && ok "a new inode after the write (written beside, then renamed)" || bad "same inode $i1"
n=$(find "$RC" -name '.*' | wc -l); [ "$n" = 0 ] && ok "no temporary file left in the folder" || bad "$n temporary files"
python3 -I -c 'import json,sys; [json.loads(l) for l in open(sys.argv[1]).read().splitlines()]; assert open(sys.argv[1]).read().endswith("\n")' "$RC/$U3.jsonl" \
    && ok "every line parses, the file ends with a newline" || bad "file: $(cat "$RC/$U3.jsonl")"
echo stale > "$RC/.$U3.1-1"; stop_hook "{\"session_id\":\"$U3\",\"background_tasks\":[]}" >/dev/null; [ "$(lines "$U3")" = 6 ] && ok "a stray temporary file does not stop the write" || bad "stray: lines=$(lines "$U3")"
rm -f "$RC/.$U3.1-1"

echo "== the hook as it was: malformed input, no field, no name, an unwritable folder"
before=$(ls "$RC" | sort | tr '\n' ' ')
out=$(stop_hook 'not json {'); rc=$?; [ "$rc" = 0 ] && [ -z "$out" ] && [ "$(ls "$RC" | sort | tr '\n' ' ')" = "$before" ] && ok "malformed payload: exit 0, silent, no record" || bad "malformed rc=$rc out='$out'"
out=$(stop_hook "{\"session_id\":\"$U1\"}"); rc=$?; [ "$rc" = 0 ] && [ -z "$out" ] && [ "$(lines "$U1")" = 1 ] && ok "no background_tasks: exit 0, silent, no new record" || bad "no field rc=$rc lines=$(lines "$U1")"
out=$(stop_hook '{"session_id":"../x","background_tasks":[]}'); rc=$?; [ "$rc" = 0 ] && [ -z "$out" ] && [ "$(ls "$RC" | sort | tr '\n' ' ')" = "$before" ] && ok "a session id with a slash: exit 0, silent, no record" || bad "slash rc=$rc"
row 104 "$U4" ""; out=$(stop_hook "{\"session_id\":\"$U4\",\"background_tasks\":[]}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && [ ! -e "$RC/$U4.jsonl" ] && [ -s "$STATE/busy/$U4" ] && ok "a row with no name: no record (the lines cannot be known), the busy record as before" || bad "no name rc=$rc"
out=$(stop_hook "{\"session_id\":\"$U5\",\"background_tasks\":[]}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && [ ! -e "$RC/$U5.jsonl" ] && ok "no registry row: no record, exit 0, silent" || bad "no row rc=$rc"
mv "$RC" "$HOME/rc.saved"; echo "a file in the folder's place" > "$RC"
bt="$STATE/busy/$U1"; rm -f "$bt"
out=$(stop_hook "{\"session_id\":\"$U1\",\"background_tasks\":[],\"session_crons\":[]}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && [ -s "$bt" ] && grep -qx 'tasks=0' "$bt" && ok "an unwritable folder: exit 0, silent, the busy record written as before" || bad "unwritable rc=$rc out='$out'"
rm -f "$RC"; mv "$HOME/rc.saved" "$RC"

echo "== pruning: 14 days"
old=$(( $(date +%s) - 15 * 86400 )); new=$(( $(date +%s) - 13 * 86400 ))
printf '{"v":1,"session":"%s","at":%s,"open_lines":0,"background":0,"class":"answer"}\n{"v":1,"session":"%s","at":%s,"open_lines":1,"background":0,"class":"pre-answer"}\ngarbage\n' "$U1" "$old" "$U1" "$new" > "$RC/$U1.jsonl"
printf '{"v":1,"session":"x","at":%s,"open_lines":0,"background":0,"class":"answer"}\n' "$old" > "$RC/dead.jsonl"; touch -d "@$old" "$RC/dead.jsonl"
stop_hook "{\"session_id\":\"$U1\",\"background_tasks\":[]}" >/dev/null
[ "$(lines "$U1")" = 2 ] && [ "$(field "$U1" at 0)" = "$new" ] && ok "the 15-day-old record and the garbage line went, the 13-day-old stayed, the new one is last" || bad "prune: $(cat "$RC/$U1.jsonl")"
[ ! -e "$RC/dead.jsonl" ] && ok "a session file untouched for 15 days is removed" || bad "dead.jsonl stays"
[ -e "$RC/$U2.jsonl" ] && ok "a fresh file of another session stays" || bad "fresh file removed"

echo; [ "$fail" = 0 ] && echo "replyclass: pass" || echo "replyclass: FAIL"
exit $fail
