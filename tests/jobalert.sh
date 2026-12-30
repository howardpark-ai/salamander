#!/usr/bin/env bash
# tests/jobalert.sh — a failed scheduled run reaches stackshot through systemd's OnFailure=, and the next success closes it (lib/jobalert.py, lib/job.sh,
# lib/unitjob.py `add`, systemd/sala-job-failed@.service; docs/units.md, "A failed run reaches stackshot"). Everything runs in one temporary tree: a temporary git
# repo stands for a flow-main repo, the unit folders are temporary (SALA_JOB_USER_DIR, SALA_JOB_SYSTEM_DIR), systemctl is a stub (SALA_JOB_SYSTEMCTL) that logs
# its arguments and answers `show` with fixed timestamps, and stackshot's client.py is a stub that logs its argv and refuses on demand. Nothing touches the real
# unit folders, systemd or the board.
# systemd is played by `run_unit`: it runs the job's script, then the ExecStopPost= lines of the job's own service file (SERVICE_RESULT as systemd sets it), and after
# a failure the ExecStart= of the shipped template named by the file's OnFailure= line, each command read from the files, so the shipped lines are what runs.
#   add        a new service carries OnFailure= and ExecStopPost= (once each, in [Unit] and [Service]); a note when the template is not installed beside it, none when it is
#   failure    a deliberately failing job posts exactly one `job-failed <unit> <host> <ISO-Z time> <project>` and drops the marker failed/<unit>; the failing run's own
#              ExecStopPost= posts nothing; a second failure posts a second line; a unit with no X-Project= posts a single - ; SALA_UNIT_PROJECT_MAP applies
#   success    the next success posts `job-ok <unit> <host> <ISO-Z time>` once and removes the marker; a success with no marker posts nothing and starts no python
#   fail soft  a client that refuses or is missing, a state folder that cannot be written: the template unit and the helper exit 0, the job's own result is untouched; a refused
#              job-failed still drops the marker; a refused job-ok keeps it and the next success tries again; no client: no marker
#   set-alert  the two lines are written into an existing job's git file (and nothing else), idempotent, a pr repo through a worktree, refusals
#   with_alert the text function: trailing blank lines, no trailing newline, another OnFailure=, missing sections
#   resident   the resident units carry the project, OnFailure= and ExecStopPost=, and install.sh --web keeps the ok line's path right
#   retry      a first failure posts nothing, marks `retrying` and schedules one start through systemd-run (a stub that logs its argv; `fire` runs the command it
#              was given); the second failure posts; a success cancels; a retry that does not run the job, or that sala watch finds without an outcome, posts; no
#              retry for exit 78, a system unit, a unit that is not oneshot, a table line with 0, an unreadable or malformed table, a systemd-run that fails, no
#              active watch timer. Every other part of the suite runs with a table that says 0 for every unit, so a failure posts at once.
# Usage: bash tests/jobalert.sh   (exit 0 = pass; a few seconds). The temporary tree is locked while the suite runs and removed at its end.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
. "$ROOT/tests/lib.sh"
lib_r job.sh; export LIB_JOB=$LIB_FILE
lib_r jobalert.py; export LIB_JOBALERT_PY_DIR=$LIB_DIR
lib_r watch.sh; export LIB_WATCH=$LIB_FILE
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-jobalert.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
trap 'exec 8<&-; rm -rf "$T"' EXIT
export HOME=$T/home SALA_CONFIG=/dev/null XDG_STATE_HOME=$T/state
export SALA_JOB_USER_DIR=$T/u SALA_JOB_SYSTEM_DIR=$T/s SALA_JOB_SYSTEMCTL=$T/bin/systemctl SALA_JOB_REPOS=$T/repos.tsv
export SALA_STATE_DIR=$T/state/salamander SALA_STACKSHOT_CLIENT=$T/bin/client SALA_LOG_DIR=$T/log
export SALA_JOB_SYSTEMD_RUN=$T/bin/systemd-run XDG_CONFIG_HOME=$T/home/.config
export SALA_RECORD_LIVE=off SALA_PROJECT_RECORD=$T/projects.json SALA_ROSTER_FILE=$T/roster.json   # no record unless a part of the suite writes one: the post names the label it was given
unset SALA_STACKSHOT_DIR SALA_UNIT_PROJECT_MAP SALA_JOB_RETRY_DELAY SALA_JOB_ALERT_FALLBACK
mkdir -p "$HOME" "$T/bin" "$T/u" "$T/s" "$SALA_LOG_DIR" "$XDG_CONFIG_HOME/salamander"
FLOW=$XDG_CONFIG_HOME/salamander/job-flow.tsv; printf '*\t0\tthis part of the suite is about the post\t-\n' > "$FLOW"
S="bash $ROOT/bin/salamander"
G="git -c user.name=t -c user.email=t@t -c commit.gpgsign=false"
export JA_T=$T
FAILED_TS=1795399118; FAILED_Z=$(date -u -d "@$FAILED_TS" +%Y-%m-%dT%H:%M:%SZ)
HOST=$(hostname)
ISO_RE='^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'

# stand-ins: systemctl logs its arguments and answers `show` with two timestamps (none when $T/show.none exists) and, for the user manager, what it knows of a unit in
# $T/u (loaded, its Type= line, the exit status in $T/code, an ExecStartPre= that exited with the status in $T/pre). `start` is the retry's blocking start: it fails
# without running the job while $T/start.fail exists, answers 0 without running it while $T/start.skip exists (a false Condition=), and else "runs" it (a new
# ExecMainStartTimestampMonotonic) and answers as $T/code says. $T/active is the unit's ActiveState; `is-active` (the sweep's timer) fails while $T/watch.off
# exists. systemd-run logs its argv, one word a line, and fails while $T/run.fail exists. The client logs its argv and takes exactly the shapes `job-failed UNIT HOST TIME PROJECT` and `job-ok UNIT HOST TIME`
cat > "$T/bin/systemctl" <<'SH'
#!/bin/sh
echo "$*" >> "$JA_T/ctl.log"
for unit; do :; done
case " $* " in
    *" show "*"LoadState"*)
        if [ -e "$JA_T/u/$unit" ]; then
            type=$(sed -n 's/^Type=//p' "$JA_T/u/$unit")
            if [ -e "$JA_T/pre" ]; then
                printf 'LoadState=loaded\nType=%s\nExecMainStatus=0\n' "${type:-simple}"
                printf 'ExecStartPre={ path=/bin/sh ; argv[]=/bin/sh -c check ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid=7 ; code=exited ; status=%s }\n' "$(cat "$JA_T/pre")"
            else printf 'LoadState=loaded\nType=%s\nExecMainStatus=%s\n' "${type:-simple}" "$(cat "$JA_T/code")"; fi
        else printf 'LoadState=not-found\nType=simple\nExecMainStatus=0\n'; fi ;;
    *" show "*"ExecMainStartTimestampMonotonic"*) printf 'ExecMainStartTimestampMonotonic=%s\n' "$(cat "$JA_T/mono" 2>/dev/null || echo 100)" ;;
    *" show "*"ActiveState"*) printf 'ActiveState=%s\nJob=\n' "$(cat "$JA_T/active" 2>/dev/null || echo failed)" ;;
    *" show "*) [ -e "$JA_T/show.none" ] || printf 'ExecMainExitTimestamp=@1795399118\nStateChangeTimestamp=@1795399120\n' ;;
    *" is-active "*) [ ! -e "$JA_T/watch.off" ] || exit 3 ;;
    *" start "*)
        [ ! -e "$JA_T/start.fail" ] || { echo "Failed to start $unit (test)" >&2; exit 1; }
        [ ! -e "$JA_T/start.skip" ] || exit 0
        echo "$(( $(cat "$JA_T/mono" 2>/dev/null || echo 100) + 1 ))" > "$JA_T/mono"
        [ "$(cat "$JA_T/code")" = 0 ] || exit 1 ;;
esac
exit 0
SH
cat > "$T/bin/systemd-run" <<'SH'
#!/bin/sh
printf '%s\n' "$@" >> "$JA_T/run.log"
[ ! -e "$JA_T/run.fail" ] || { echo "Failed to connect to bus (test)" >&2; exit 1; }
SH
cat > "$T/bin/client" <<'PY'
#!/usr/bin/env python3
# A fake stackshot client.py: `job-failed <unit> <host> <time> <project>` and `job-ok <unit> <host> <time>`, parsed strictly (the exact number of words, nothing else);
# appends its argv, TAB-joined, to $JA_T/client.log; refuses (exit 1) while $JA_T/client.fail exists, after logging the call.
import os, sys
T = os.environ["JA_T"]; a = sys.argv[1:]
open(os.path.join(T, "client.log"), "a").write("\t".join(a) + "\n")
USAGE = "usage: client.py job-failed <unit> <host> <time> <project> | client.py job-ok <unit> <host> <time>"
if not a or a[0] not in ("job-failed", "job-ok") or len(a) != (5 if a[0] == "job-failed" else 4) or any(not x.strip() for x in a):
    print(USAGE, file=sys.stderr); sys.exit(1)
if os.path.exists(os.path.join(T, "client.race")):   # a success lands while this slow post is out: the file names the marker it removes
    try: os.unlink(open(os.path.join(T, "client.race")).read().strip())
    except OSError: pass
if os.path.exists(os.path.join(T, "client.fail")):
    print("stackshot: refused (test)", file=sys.stderr); sys.exit(1)
if os.path.exists(os.path.join(T, "client.pending")):   # stackshot holds a first failure for a grace period: no item id, a line on stderr, exit 0
    print("stackshot: job-failed noted, no item yet", file=sys.stderr); sys.exit(0)
if os.path.exists(os.path.join(T, "client.say")):   # the client's notes first (the shape of a real run), then the file's text as the answer, refused when client.say.rc exists
    print("registry database: not readable (the database driver is not installed for this python (module psycopg); run the tool through ...); the last-good copy, then the files, stand in", file=sys.stderr)
    print("registry: the database cannot be read, so the board addresses come from its last-good copy (12 s old, used up to 259200 s)", file=sys.stderr)
    print("roster fallback: client demo/flaky: unlisted", file=sys.stderr)
    print(open(os.path.join(T, "client.say")).read().strip(), file=sys.stderr)
    sys.exit(1 if os.path.exists(os.path.join(T, "client.say.rc")) else 0)
print("item-seven")
PY
chmod +x "$T/bin/systemctl" "$T/bin/systemd-run" "$T/bin/client"
LOG=$T/client.log; : > "$LOG"
calls() { wc -l < "$LOG" | tr -d ' '; }
marker() { echo "$SALA_STATE_DIR/failed/$1"; }

# a flow-main repo and a flow-pr repo (with a worktree), a job script that exits with the code it is told by $T/code
for r in hub sal; do mkdir -p "$T/$r"; $G -C "$T/$r" init -q -b main; echo "# $r" > "$T/$r/README.md"; $G -C "$T/$r" add README.md; $G -C "$T/$r" commit -q -m init; done
mkdir -p "$T/hub/scripts" "$T/sal/bin" "$T/sal/systemd"
printf '#!/bin/sh\nexit "$(cat "%s/code")"\n' "$T" > "$T/hub/scripts/job.sh"; chmod +x "$T/hub/scripts/job.sh"
printf '#!/bin/sh\nexit 0\n' > "$T/sal/bin/tool.sh"; chmod +x "$T/sal/bin/tool.sh"
$G -C "$T/sal" worktree add -q "$T/sal-wt" -b topic
{ printf '# test table\n'
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' hub "$T/hub" 'units/{name}/systemd' units/systemd-system main projects/example cfg-agent '' example-org/team-config
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' sal "$T/sal" systemd - pr projects/tool-a tool-agent '' example-org/salamander; } > "$T/repos.tsv"

# systemd, played: run_unit <unit> <exit code of the script>. The job's own ExecStopPost= lines run after the script (SERVICE_RESULT=success, else exit-code); after a
# failure the unit's OnFailure= template instance runs, its ExecStart= taken from the shipped template with %i = the unit. %n and %i are the unit, %h/salamander is
# this checkout. A leading - on a command is systemd's "ignore the exit status". Sets UNIT_RC (the template's exit status) and POST_RC (the last ExecStopPost=).
run_unit() {
    local unit=$1 code=$2 file=$T/u/$1 result=success line cmd tpl
    [ -e "$file" ] || file=$T/s/$1
    echo "$code" > "$T/code"; UNIT_RC=-; POST_RC=-
    [ "$code" = 0 ] || result=exit-code
    sh -c "exit $code" || true
    while IFS= read -r line; do
        cmd=${line#ExecStopPost=}; cmd=${cmd#-}; cmd=${cmd//%n/$unit}; cmd=${cmd//%h\/salamander/$ROOT}
        env SERVICE_RESULT=$result $cmd; POST_RC=$?
    done < <(grep '^ExecStopPost=' "$file")
    if [ "$code" != 0 ]; then
        tpl=$(sed -n 's/^OnFailure=\(sala-job-failed@\)%n\.service$/\1/p' "$file")
        [ -n "$tpl" ] || { UNIT_RC=no-OnFailure; return; }
        line=$(grep '^ExecStart=' "$ROOT/systemd/sala-job-failed@.service")
        cmd=${line#ExecStart=}; cmd=${cmd#-}; cmd=${cmd//%i/$unit}; cmd=${cmd//%h\/salamander/$ROOT}
        $cmd; UNIT_RC=$?
    fi
}
ADD=(--repo hub --script "$T/hub/scripts/job.sh" --schedule '*-*-* 03:30:00 UTC' --description 'flaky thing' --lane none --project projects/example)

# ---- the template unit ---------------------------------------------------------------------------------------------------------------------------
TPL=$ROOT/systemd/sala-job-failed@.service
[ "$(grep -c '^ExecStart=-%h/salamander/bin/salamander job alert failed %i$' "$TPL")" = 1 ] && grep -qx 'Type=oneshot' "$TPL" && grep -qx 'X-Model-Lane=none' "$TPL" \
    && ok "the template: oneshot, ignores its own exit status, runs 'job alert failed %i', no model lane" || bad "the template changed shape: $(cat "$TPL")"
! grep -q '^OnFailure=' "$TPL" && ok "the template has no OnFailure= of its own (no loop)" || bad "the template names an OnFailure="

# ---- add: the lines, and the note about the template ----------------------------------------------------------------------------------------------
out=$($S job add flaky "${ADD[@]}" 2>&1); rc=$?
SVC=$T/hub/units/flaky/systemd/flaky.service
[ "$rc" = 0 ] && [ "$(grep -c '^OnFailure=sala-job-failed@%n.service$' "$SVC")" = 1 ] && [ "$(sed -n '1,/^\[Service\]/p' "$SVC" | grep -c '^OnFailure=')" = 1 ] \
    && ok "add: OnFailure=sala-job-failed@%n.service once, in [Unit]" || bad "add (exit $rc): $out / $(cat "$SVC")"
[ "$(grep -c '^ExecStopPost=-%h/salamander/bin/salamander job alert ok %n$' "$SVC")" = 1 ] && [ "$(sed -n '/^\[Service\]/,$p' "$SVC" | grep -c '^ExecStopPost=')" = 1 ] \
    && ok "add: ExecStopPost=-…/salamander job alert ok %n once, in [Service]" || bad "add: no ExecStopPost=: $(cat "$SVC")"
grep -q '^ExecStart=' "$SVC" && grep -qx 'Type=oneshot' "$SVC" && grep -q '^X-Project=projects/example$' "$SVC" && ok "add: the rest of the service is as before (ExecStart, Type, X-Project)" || bad "add changed the rest: $(cat "$SVC")"
case "$out" in *"sala-job-failed@.service is not installed in"*) ok "add says the template is not installed beside the job's links" ;; *) bad "no template note: $out" ;; esac
ln -s "$TPL" "$T/u/sala-job-failed@.service"
out=$($S job add steady "${ADD[@]}" 2>&1)
case "$out" in *"is not installed"*) bad "a note although the template is installed: $out" ;; *) ok "no note once the template is beside the links" ;; esac
$S job remove steady > /dev/null 2>&1
out=$($S job add sysjob "${ADD[@]}" --scope system 2>&1)
grep -q '^OnFailure=sala-job-failed@%n.service$' "$T/hub/units/systemd-system/sysjob.service" && grep -q '^ExecStopPost=-' "$T/hub/units/systemd-system/sysjob.service" && ok "add --scope system writes the lines too" || bad "system scope: $out"
rm -f "$T/hub/units/systemd-system/sysjob."*
grep -q 'job alert ok' "$LIB_JOB" && out=$($S job --help 2>&1) && case "$out" in *"sala job set-alert NAME"*"sala job alert failed|ok|retry UNIT"*"alert failed UNIT"*"alert retry UNIT"*"job-flow.tsv"*) ok "sala job --help names set-alert and alert" ;; *) bad "help: $out" ;; esac

# ---- a failing run -------------------------------------------------------------------------------------------------------------------------------
: > "$T/ctl.log"
run_unit flaky.service 1
want=$(printf 'job-failed\tflaky.service\t%s\t%s\tprojects/example' "$HOST" "$FAILED_Z")
[ "$(calls)" = 1 ] && [ "$(cat "$LOG")" = "$want" ] && ok "a failing job posts exactly one job-failed line: unit, host, the failing run's time, project" || bad "client log: $(cat "$LOG") (want $want)"
[ "$UNIT_RC" = 0 ] && [ "$POST_RC" = 0 ] && ok "the template unit and the failing run's ExecStopPost= both exit 0" || bad "template rc $UNIT_RC, ExecStopPost rc $POST_RC"
[ -f "$(marker flaky.service)" ] && [ "$(cat "$(marker flaky.service)")" = "$(printf '%s\tprojects/example' "$FAILED_Z")" ] && ok "the marker failed/flaky.service is dropped (the time and the project)" || bad "marker: $(cat "$(marker flaky.service)" 2>&1)"
grep -q -- '--user show --timestamp=unix .*flaky.service' "$T/ctl.log" && ok "the time is asked of systemd (show --timestamp=unix), not taken from the clock" || bad "ctl log: $(cat "$T/ctl.log")"
run_unit flaky.service 1
[ "$(calls)" = 2 ] && [ "$(sed -n 2p "$LOG" | cut -f1)" = job-failed ] && ok "a second failing run posts a second job-failed (one per failing run) and still no job-ok" || bad "second failure: $(cat "$LOG")"

# ---- the next success ----------------------------------------------------------------------------------------------------------------------------
before=$(date +%s)
run_unit flaky.service 0
after=$(date +%s)
[ "$(calls)" = 3 ] && ok "the next success posts exactly one more line" || bad "calls after the success: $(calls): $(cat "$LOG")"
IFS=$'\t' read -r verb unit host ts extra < <(sed -n 3p "$LOG")
[ "$verb" = job-ok ] && [ "$unit" = flaky.service ] && [ "$host" = "$HOST" ] && [[ $ts =~ $ISO_RE ]] && [ -z "${extra:-}" ] && ok "the line is job-ok <unit> <host> <ISO-Z time>" || bad "job-ok line: $(sed -n 3p "$LOG")"
t=$(date -u -d "$ts" +%s 2>/dev/null || echo 0)
[ "$t" -ge "$before" ] && [ "$t" -le "$after" ] && ok "job-ok carries the time of the success (now)" || bad "job-ok time $ts outside [$before,$after]"
[ ! -e "$(marker flaky.service)" ] && ok "the marker is removed" || bad "the marker stayed"
[ "$POST_RC" = 0 ] && ok "the ExecStopPost= of the success exits 0" || bad "ExecStopPost rc $POST_RC"
run_unit flaky.service 0; run_unit flaky.service 0
[ "$(calls)" = 3 ] && ok "a success with no marker posts nothing (twice)" || bad "calls after two green runs: $(calls)"

# a green run with no marker ends in bin/salamander's shell, in no python: a python3 on PATH that records itself must never run for `job alert ok`
mkdir -p "$T/shim"; printf '#!/bin/sh\necho "$*" >> "%s/py.log"\nexec %s "$@"\n' "$T" "$(command -v python3)" > "$T/shim/python3"; chmod +x "$T/shim/python3"
: > "$T/py.log"; PATH=$T/shim:$PATH $S job alert ok flaky.service; rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/py.log" ] && ok "a green run with no marker starts no python" || bad "python ran for a green run with no marker (exit $rc): $(cat "$T/py.log")"

# ---- no X-Project, and the project map ------------------------------------------------------------------------------------------------------------
printf '[Unit]\nDescription=bare\nOnFailure=sala-job-failed@%%n.service\n[Service]\nType=oneshot\nExecStart=%s/hub/scripts/job.sh\nExecStopPost=-%%h/salamander/bin/salamander job alert ok %%n\n' "$T" > "$T/u/bare.service"
: > "$LOG"; run_unit bare.service 1
[ "$(cat "$LOG")" = "$(printf 'job-failed\tbare.service\t%s\t%s\t-' "$HOST" "$FAILED_Z")" ] && ok "a unit with no X-Project= posts a single - as the project" || bad "no project: $(cat "$LOG")"
run_unit bare.service 0
[ "$(calls)" = 2 ] && [ ! -e "$(marker bare.service)" ] && ok "and its next success closes it" || bad "bare success: $(cat "$LOG")"
printf '[Unit]\nDescription=weird\nX-Project=Not A Project\nOnFailure=sala-job-failed@%%n.service\n[Service]\nExecStart=/bin/true\nExecStopPost=-%%h/salamander/bin/salamander job alert ok %%n\n' > "$T/u/weird.service"
: > "$LOG"; run_unit weird.service 1
[ "$(cut -f5 "$LOG")" = "-" ] && ok "an X-Project= that is not scope/project posts a single - too" || bad "weird project: $(cat "$LOG")"
run_unit weird.service 0
: > "$LOG"; SALA_UNIT_PROJECT_MAP="projects/example=lab/other" run_unit flaky.service 1
[ "$(cut -f5 "$LOG")" = "lab/other" ] && ok "SALA_UNIT_PROJECT_MAP applies: the project is the one the Schedules tab shows" || bad "mapped project: $(cat "$LOG")"
run_unit flaky.service 0
# a unit in the system folder is read the same way
printf '[Unit]\nDescription=sys\nX-Project=projects/sys\nOnFailure=sala-job-failed@%%n.service\n[Service]\nExecStart=/bin/true\nExecStopPost=-%%h/salamander/bin/salamander job alert ok %%n\n' > "$T/s/sysunit.service"
: > "$LOG"; run_unit sysunit.service 1
[ "$(cut -f2,5 "$LOG")" = "$(printf 'sysunit.service\tprojects/sys')" ] && ok "a unit that is only in the system unit folder is read for its project too" || bad "system unit: $(cat "$LOG")"
run_unit sysunit.service 0

# ---- the journal says what stackshot did with a failure -------------------------------------------------------------------------------------------
run_unit flaky.service 1 2> "$T/err"; out=$(cat "$T/err")
case "$out" in *"flaky.service failed at $FAILED_Z: stackshot answered: item-seven"*) ok "a post that went through logs the item stackshot answered with" ;; *) bad "no answer line: $out" ;; esac
touch "$T/client.pending"; run_unit flaky.service 1 2> "$T/err"; out=$(cat "$T/err"); rm -f "$T/client.pending"
case "$out" in *"flaky.service failed at $FAILED_Z: stackshot answered: stackshot: job-failed noted, no item yet"*) ok "a failure that is only noted logs that no item was filed yet" ;; *) bad "no pending line: $out" ;; esac
run_unit flaky.service 0
echo "409 demo is no project page here (test)" > "$T/client.say"; touch "$T/client.say.rc"; run_unit flaky.service 1 2> "$T/err"; out=$(cat "$T/err")
case "$out" in *"client exit 1: 409 demo is no project page here (test)"*) ok "the 409 answer leads the journal line, ahead of the client's notes" ;; *) bad "409 behind the notes: $out" ;; esac
run_unit flaky.service 0
echo "stackshot: job-failed not sent [409] demo/flaky is no project page here, and no general project is set, so there is nobody to file under; set [job_alert] fallback_project to a project page" > "$T/client.say"
run_unit flaky.service 1 2> "$T/err"
case "$(cat "$(marker flaky.service)")" in *"client exit 1: stackshot: job-failed not sent [409]"*"set [job_alert] fallback_project to a project page"*) ok "the marker keeps the whole refusal, ahead of the client's notes" ;; *) bad "the saved reason is cut: $(cat "$(marker flaky.service)")" ;; esac
printf 'stackshot: job-failed not sent [502] <html>\n<head><title>502 Bad Gateway</title></head>\n<body>\n<center>nginx</center>\n</body>\n</html>\n' > "$T/client.say"   # a proxy's error page: the status line is not the last line
run_unit flaky.service 0; run_unit flaky.service 1 2> "$T/err"
case "$(cat "$(marker flaky.service)")" in *"client exit 1: stackshot: job-failed not sent [502] <html> <head>"*"</html>"*) ok "a many-line answer is led by its stackshot: line" ;; *) bad "the status line does not lead: $(cat "$(marker flaky.service)")" ;; esac
rm -f "$T/client.say.rc"; echo "short answer" > "$T/client.say"; run_unit flaky.service 1 2> "$T/err"; out=$(cat "$T/err")
case "$out" in *"stackshot answered: short answer"*) ok "a short answer is logged whole" ;; *) bad "short answer: $out" ;; esac
python3 -c 'print("x" * 700)' > "$T/client.say"; run_unit flaky.service 1 2> "$T/err"; out=$(cat "$T/err")
n=$(grep -o 'x\+' "$T/err" | head -1 | tr -d '\n' | wc -c)
[ "$n" = 600 ] && ok "a very long answer is cut at 600 characters" || bad "long answer kept $n characters"
rm -f "$T/client.say" "$T/client.say.rc"; run_unit flaky.service 0

# ---- fail soft ------------------------------------------------------------------------------------------------------------------------------------
: > "$LOG"; touch "$T/client.fail"
run_unit flaky.service 1 2> "$T/err"; out=$(cat "$T/err")
[ "$UNIT_RC" = 0 ] && ok "a client that refuses: the template unit exits 0" || bad "template rc $UNIT_RC with a refusing client"
case "$out" in *"the post to stackshot did not go (client exit 1: stackshot: refused (test))"*) ok "and says so, one line, with the client's words" ;; *) bad "no log line: $out" ;; esac
[ -f "$(marker flaky.service)" ] && ok "a refused job-failed still drops the marker" || bad "no marker after a refused job-failed"
rm -f "$T/client.fail"; run_unit flaky.service 1 > /dev/null 2>&1; touch "$T/client.fail"   # a failure that did go through, then a job-ok that is refused
: > "$LOG"; run_unit flaky.service 0 2> "$T/err"; out=$(cat "$T/err")
[ "$POST_RC" = 0 ] && [ -f "$(marker flaky.service)" ] && [ "$(calls)" = 1 ] && case "$out" in *"the marker stays, the next success tries again"*) true;; *) false;; esac \
    && ok "a refused job-ok: exit 0, the marker stays, one attempt, and it says so" || bad "refused job-ok: rc $POST_RC, marker $([ -f "$(marker flaky.service)" ] && echo kept || echo gone), calls $(calls): $out"
rm -f "$T/client.fail"; : > "$LOG"
run_unit flaky.service 0
[ "$(calls)" = 1 ] && [ "$(cut -f1 "$LOG")" = job-ok ] && [ ! -e "$(marker flaky.service)" ] && ok "the next success tries again, posts job-ok, removes the marker" || bad "retry: $(cat "$LOG")"
# the job itself: its own result is the script's, whatever the helper does (the helper's exit is 0 after a failure and after a success alike)
touch "$T/client.fail"
$S job alert failed flaky.service > /dev/null 2>&1; r1=$?; SERVICE_RESULT=success $S job alert ok flaky.service > /dev/null 2>&1; r2=$?
[ "$r1" = 0 ] && [ "$r2" = 0 ] && ok "job alert failed / ok exit 0 with a refusing client" || bad "exits $r1 $r2"
rm -f "$T/client.fail" "$(marker flaky.service)"
# no client at all: one log line, exit 0, no marker (nothing could close it)
: > "$LOG"
out=$(SALA_STACKSHOT_CLIENT=$T/bin/none $S job alert failed flaky.service 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$(marker flaky.service)" ] && [ "$(calls)" = 0 ] && case "$out" in *"no stackshot client.py on this box, nothing posted"*) true;; *) false;; esac && ok "no client on the box: exit 0, one log line, no marker, no call" || bad "no client (exit $rc): $out"
# a state folder that cannot be written
rm -rf "$T/state/salamander"; touch "$T/state/salamander"   # a file where the state folder should be
: > "$LOG"; out=$($S job alert failed flaky.service 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = 1 ] && case "$out" in *"could not be written"*) true;; *) false;; esac && ok "an unwritable state folder: still posts the failure, says the marker could not be written, exit 0" || bad "state folder a file (exit $rc, calls $(calls)): $out"
rm -f "$T/state/salamander"

# ---- the helper's own refusals --------------------------------------------------------------------------------------------------------------------
: > "$LOG"
out=$($S job alert failed ../evil 2>&1); r1=$?; out2=$($S job alert nope x 2>&1); r2=$?; out3=$($S job alert failed 2>&1); r3=$?
[ "$r1" = 2 ] && [ "$r2" = 2 ] && [ "$r3" = 2 ] && [ ! -e "$T/state/evil" ] && [ "$(calls)" = 0 ] && case "$out" in *"usage: sala job alert failed UNIT"*) true;; *) false;; esac && ok "a unit name with a slash, an unknown verb, a missing unit: usage, exit 2, nothing written or posted" || bad "refusals: $r1 $r2 $r3: $out"
mkdir -p "$SALA_STATE_DIR/failed"; printf 'x\ty\n' > "$(marker manual.service)"
out=$($S job alert ok manual.service 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(cut -f1 "$LOG")" = job-ok ] && [ ! -e "$(marker manual.service)" ] && ok "alert ok by hand (no SERVICE_RESULT) closes a marker" || bad "alert ok by hand (exit $rc): $out"
printf 'x\ty\n' > "$(marker manual.service)"; : > "$LOG"
for r in exit-code signal timeout core-dump watchdog start-limit-hit; do SERVICE_RESULT=$r $S job alert ok manual.service; done
[ "$(calls)" = 0 ] && [ -f "$(marker manual.service)" ] && ok "ExecStopPost= after any result but success posts nothing and keeps the marker" || bad "non-success results posted: $(cat "$LOG")"
rm -f "$(marker manual.service)"

# ---- one more run before the report ----------------------------------------------------------------------------------------------------------------
rm -f "$FLOW"
U=flaky.service; M=$(marker $U)
fresh() { rm -f "$M" "$T/run.fail" "$T/start.fail" "$T/start.skip" "$T/pre" "$T/active" "$T/watch.off" "$T/client.fail" "$FLOW"; : > "$LOG"; : > "$T/run.log"; : > "$T/ctl.log"; }
waiting() { printf '%s\tprojects/example\tretrying' "$FAILED_Z"; }
starts() { grep -c -- "^--user start $U\$" "$T/ctl.log"; }
fire() { local words; mapfile -t words < <(sed -n '/^--$/,$p' "$T/run.log" | tail -n +2); "${words[@]}"; }   # what the timer would run: the command after --
said() { case "$(cat "$T/err")" in *"$1"*) true ;; *) false ;; esac; }
POSTED=$(printf 'job-failed\t%s\t%s\t%s\tprojects/example' $U "$HOST" "$FAILED_Z")

fresh; run_unit $U 1 2> "$T/err"
[ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(waiting)" ] && [ "$UNIT_RC" = 0 ] && ok "a first failure, with no table: nothing posted, the marker says retrying" || bad "first failure: calls $(calls), marker $(cat "$M" 2>&1)"
grep -qx -- '--user' "$T/run.log" && grep -qx -- '--on-active=5min' "$T/run.log" && grep -qx -- '--collect' "$T/run.log" && grep -qx -- "--setenv=XDG_STATE_HOME=$XDG_STATE_HOME" "$T/run.log" \
    && [ "$(sed -n '/^--$/,$p' "$T/run.log" | tr '\n' ' ')" = "-- $ROOT/bin/salamander job alert retry $U " ] \
    && ok "one retry is scheduled: systemd-run --user --on-active=5min --collect … salamander job alert retry <unit>" || bad "systemd-run argv: $(cat "$T/run.log")"
[ "$(wc -l < "$T/err")" = 1 ] && said "$U failed at $FAILED_Z: it runs once more in 5min, nothing posted yet" && ok "and one log line says so" || bad "log: $(cat "$T/err")"
[ "$(starts)" = 0 ] && ok "nothing is started before the timer fires" || bad "started early"
fire 2> "$T/err"
[ "$(starts)" = 1 ] && [ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(waiting)" ] && said "$U: the retry ran and failed" && ok "when the timer fires the unit is started once; a run that fails is left to its OnFailure= to post" || bad "fire: starts $(starts), $(cat "$T/err")"
run_unit $U 1 2> "$T/err"
[ "$(cat "$LOG")" = "$POSTED" ] && [ "$(cat "$M")" = "$(printf '%s\tprojects/example' "$FAILED_Z")" ] && ok "the retry fails too: job-failed is posted, in the same words as before, and the marker no longer says retrying" || bad "second failure: $(cat "$LOG") / $(cat "$M")"
[ "$(wc -l < "$T/err")" = 1 ] && said "stackshot answered: item-seven" && [ "$(grep -c '^--on-active' "$T/run.log")" = 1 ] && ok "one log line, and no second retry" || bad "log: $(cat "$T/err")"
fire 2> "$T/err"
[ "$(starts)" = 1 ] && said "$U: not run again" && ok "a timer that fires after the failure was posted starts nothing" || bad "late fire: starts $(starts)"
run_unit $U 1
[ "$(calls)" = 2 ] && [ "$(grep -c '^--on-active' "$T/run.log")" = 1 ] && ok "a later failure of a reported unit posts at once, with no retry" || bad "third failure: calls $(calls)"
run_unit $U 0
[ "$(calls)" = 3 ] && [ "$(tail -1 "$LOG" | cut -f1)" = job-ok ] && [ ! -e "$M" ] && ok "a success after a posted failure posts job-ok as before" || bad "job-ok: $(cat "$LOG")"

fresh; run_unit $U 1; run_unit $U 0 2> "$T/err"
[ "$(calls)" = 0 ] && [ ! -e "$M" ] && said "$U succeeded after one failure: nothing posted" && ok "a success while retrying removes the marker and posts nothing" || bad "success while retrying: calls $(calls), $(cat "$T/err")"
fire 2> "$T/err"
[ "$(starts)" = 0 ] && said "$U: not run again" && ok "and the timer that then fires starts nothing" || bad "cancelled retry started the unit"

fresh; run_unit $U 1; touch "$T/start.fail"; fire 2> "$T/err"
[ "$(cat "$LOG")" = "$POSTED" ] && said "the retry did not run the job, posting now (systemctl exit 1: Failed to start $U (test))" && ok "a retry that cannot be started posts the failure" || bad "start fails: $(cat "$LOG") / $(cat "$T/err")"
fresh; run_unit $U 1; touch "$T/start.skip"; fire 2> "$T/err"
[ "$(cat "$LOG")" = "$POSTED" ] && [ "$(cat "$M")" = "$(printf '%s\tprojects/example' "$FAILED_Z")" ] && said "the retry did not run the job, posting now (systemctl exit 0" \
    && ok "a retry that systemd skips (exit 0, the job never ran) posts the failure" || bad "skipped start: $(cat "$LOG") / $(cat "$T/err")"
fresh; run_unit $U 1; printf 'flaky.service\t0\tadded since\t-\n' > "$FLOW"; fire 2> "$T/err"
[ "$(starts)" = 0 ] && [ "$(cat "$LOG")" = "$POSTED" ] && ok "a table that protects the unit by the time the timer fires: not started, posted" || bad "late table: starts $(starts), $(cat "$T/err")"

# a retry that never reports an outcome (a restart of the machine, a stopped timer) is posted by sala watch
age() { touch -d "$1 ago" "$M"; }
sweep() { : > "$SALA_LOG_DIR/salamander-watch.log"; $S watch --job-retries > "$T/err" 2>&1; cat "$SALA_LOG_DIR/salamander-watch.log" >> "$T/err"; }
fresh; run_unit $U 1; sweep
[ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(waiting)" ] && ok "sala watch leaves a retry that is not due yet" || bad "early sweep: calls $(calls)"
age "20 min"; sweep
[ "$(cat "$LOG")" = "$POSTED" ] && [ "$(cat "$M")" = "$(printf '%s\tprojects/example' "$FAILED_Z")" ] && [ "$(starts)" = 0 ] && said "$U: no outcome of its retry" \
    && ok "a retry with no outcome after 15 minutes is posted by sala watch, without running the job" || bad "stale sweep: $(cat "$LOG") / $(cat "$T/err")"
sweep
[ "$(calls)" = 1 ] && ok "and only once" || bad "swept twice: $(calls)"
fresh; run_unit $U 1; age "20 min"; echo activating > "$T/active"; sweep
[ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(waiting)" ] && ok "a unit that is still running is left alone" || bad "running: calls $(calls)"
age "7 hours"; sweep
[ "$(calls)" = 1 ] && ok "but not past 6 hours: a run that hangs is reported" || bad "hung: calls $(calls)"
fresh; run_unit $U 1; age "20 min"; touch "$T/client.fail"; sweep
[ "$(cat "$M")" = "$(printf '%s\tprojects/example\tunsent\tclient exit 1: stackshot: refused (test)' "$FAILED_Z")" ] && ok "a post that does not go leaves an unsent marker with the refusal" || bad "refused sweep: $(cat "$M")"
rm -f "$T/client.fail"; : > "$LOG"; age "2 hours"; sweep
[ "$(cat "$LOG")" = "$POSTED" ] && ok "and the next sweep posts it" || bad "second sweep: $(cat "$LOG")"
grep -q '^\[ "$CHECK_ONLY" = 1 \] || job_retry_tick' "$LIB_WATCH" && ok "the ordinary watch run sweeps too" || bad "watch.sh does not call job_retry_tick on a tick"

# posted at once: at_once <what> <the reason in the log> [unit] [exit code]
at_once() {
    local what=$1 why=$2 unit=${3:-$U} code=${4:-1}
    : > "$LOG"; rm -f "$(marker "$unit")"; run_unit "$unit" "$code" 2> "$T/err"
    [ "$(calls)" = 1 ] && [ "$(cut -f1,2 "$LOG")" = "$(printf 'job-failed\t%s' "$unit")" ] && [ "$(grep -c 'no retry, posting now' "$T/err")" = 1 ] && said "$why" \
        && [ "$(cut -f3 "$(marker "$unit")")" = "" ] && ok "$what: posted at once, and the log says why" || bad "$what: calls $(calls), $(cat "$T/err")"
    rm -f "$(marker "$unit")"
}
fresh; at_once "exit status 78" "it exited 78: another run is no use" $U 78
[ ! -s "$T/run.log" ] && ok "and nothing was scheduled" || bad "78 scheduled a retry"
fresh; at_once "a system unit" "it is not a user unit" sysunit.service
fresh; at_once "a unit that is not Type=oneshot" "it is not Type=oneshot" weird.service
fresh; touch "$T/run.fail"; at_once "systemd-run fails" "systemd-run did not schedule it, exit 1: Failed to connect to bus (test)"
fresh; SALA_JOB_SYSTEMD_RUN=$T/bin/none at_once "no systemd-run" "systemd-run did not schedule it"
fresh; touch "$T/watch.off"; at_once "no sala-watch.timer to report a lost retry" "sala-watch.timer is not active"
fresh; echo 78 > "$T/pre"; at_once "exit status 78 from ExecStartPre=" "it exited 78: another run is no use"
fresh; echo 1 > "$T/pre"; run_unit $U 1
[ "$(calls)" = 0 ] && ok "another status from ExecStartPre= is retried" || bad "pre 1: calls $(calls)"

# the exceptions table
fresh; printf '# a comment\n\n  # an indented one\nflaky*.service\t0\tit sends mail\t-\nflaky.service\t1\tnever reached\t-\n' > "$FLOW"
at_once "a pattern with retry 0" "job-flow.tsv line 4 says retry 0: it sends mail"
[ ! -s "$T/run.log" ] && ok "and nothing was scheduled" || bad "retry 0 scheduled a retry"
fresh; printf 'flaky.service\t1\tsafe\t-\n*\t0\teverything else\t-\n' > "$FLOW"; run_unit $U 1
[ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(waiting)" ] && ok "the first match wins: retry 1 above a catch-all 0 is run again" || bad "first match: calls $(calls)"
fresh; printf 'other-*.service\t0\tnot this one\t-\nFlaky.service\t0\tcase counts\t-\n' > "$FLOW"; run_unit $U 1
[ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(waiting)" ] && ok "no line matches: one retry" || bad "no match: calls $(calls)"
# a malformed line anywhere stops every retry: it may be the line that protects this unit
bad_table() { fresh; printf "$2" > "$FLOW"; at_once "$1" "job-flow.tsv line $3 is malformed"; [ ! -s "$T/run.log" ] && ok "and nothing was scheduled" || bad "$1 scheduled a retry"; }
bad_table "spaces in place of tabs" 'flaky.service 0 spaces, not tabs\n' 1
bad_table "a retry value that is not 0 or 1" 'other.service\tno\tnot 0 or 1\t-\n' 1
bad_table "no pattern" '\t0\tno pattern\t-\n' 1
bad_table "a space inside the pattern" 'flaky.service 0\t1\n' 1
bad_table "a bad line below a line that says 1" 'flaky.service\t1\nother.service 0\n' 2
fresh; printf 'flaky.service\t0\n' > "$FLOW"; at_once "a line with no why columns" "job-flow.tsv line 1 says retry 0"
# the job's bare name and its timer's name protect it too
for p in flaky flaky.timer 'fla*.timer'; do
    fresh; printf '%s\t0\tby another name\t-\n' "$p" > "$FLOW"; at_once "a table that names $p" "job-flow.tsv line 1 says retry 0"
done
fresh; printf 'flak\t0\ntimer\t0\n' > "$FLOW"; run_unit $U 1
[ "$(calls)" = 0 ] && ok "part of a name matches nothing" || bad "partial name: calls $(calls)"
fresh; mkdir "$FLOW"; at_once "a table that cannot be read (a folder)" "job-flow.tsv cannot be read: IsADirectoryError"; rmdir "$FLOW"
fresh; ln -s "$T/nowhere" "$FLOW"; at_once "a table that is a link to nothing" "job-flow.tsv cannot be read: FileNotFoundError"; rm -f "$FLOW"
fresh; printf '\377\376\000junk\n' > "$FLOW"; at_once "a table that is not UTF-8" "job-flow.tsv cannot be read: UnicodeDecodeError"
fresh

# a user whose client is named only in ~/.config/salamander/config: the retry and the watch, started with the bare environment a timer gives them, still find it
CONF=$HOME/.config/salamander/config
printf 'SALA_STACKSHOT_CLIENT=%s\nexport SALA_JOB_SYSTEMCTL=%s SALA_JOB_SYSTEMD_RUN=%s\n' "$T/bin/client" "$T/bin/systemctl" "$T/bin/systemd-run" > "$CONF"
as_conf_user() { ( unset SALA_CONFIG SALA_STACKSHOT_CLIENT; "$@" ); }
bare() { env -i PATH="$PATH" HOME="$HOME" JA_T="$T" SALA_RECORD_LIVE=off SALA_PROJECT_RECORD="$T/projects.json" SALA_ROSTER_FILE="$T/roster.json" "$@"; }
fire_bare() { local words sets; mapfile -t words < <(sed -n '/^--$/,$p' "$T/run.log" | tail -n +2); mapfile -t sets < <(sed -n 's/^--setenv=//p' "$T/run.log"); bare "${sets[@]}" "${words[@]}"; }
as_conf_user run_unit $U 1 2> "$T/err"; touch "$T/start.fail"; fire_bare 2>> "$T/err"
[ "$(cat "$LOG")" = "$POSTED" ] && ok "a client named only in the user's config file: the retry run posts through it" || bad "config client, retry: $(cat "$LOG") / $(cat "$T/err")"
fresh; as_conf_user run_unit $U 1 2> "$T/err"; age "20 min"; bare XDG_STATE_HOME="$XDG_STATE_HOME" SALA_LOG_DIR="$SALA_LOG_DIR" bash "$ROOT/bin/salamander" watch --job-retries >> "$T/err" 2>&1
[ "$(cat "$LOG")" = "$POSTED" ] && ok "and so does the watch" || bad "config client, watch: $(cat "$LOG") / $(cat "$T/err")"
rm -f "$CONF"; fresh

# ---- a job that fails often is reported, however many good runs lie between ------------------------------------------------------------------------
# records <n>: n separate failures in the last day in the job's run record, a good run before each
records() {
    local d=$SALA_STATE_DIR/job-runs now i; now=$(date +%s); mkdir -p "$d"; : > "$d/flaky.jsonl"
    for ((i = $1; i > 0; i--)); do
        printf '{"v":1,"job":"flaky","start":%s,"end":%s,"result":"ok","exit":0}\n{"v":1,"job":"flaky","start":%s,"end":%s,"result":"failed","exit":1}\n' \
            $((now - i * 600)) $((now - i * 600 + 1)) $((now - i * 600 + 300)) $((now - i * 600 + 301)) >> "$d/flaky.jsonl"
    done
}
fresh; records 4; run_unit $U 1
[ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(waiting)" ] && ok "four separate failures in a day: still one retry first" || bad "four failures: $(cat "$LOG")"
fresh; records 5; run_unit $U 1 2> "$T/err"
[ "$(cat "$LOG")" = "$POSTED" ] && [ ! -s "$T/run.log" ] && ok "the fifth separate failure in a day is posted at once, with no retry" || bad "fifth failure: $(cat "$LOG") / $(cat "$T/err")"
: > "$LOG"; run_unit $U 0 2> "$T/err"
[ "$(calls)" = 0 ] && [ -e "$M" ] && ok "a good run of a job that fails often posts no job-ok: the report stands" || bad "good run while flapping: $(cat "$LOG")"
records 1; : > "$LOG"; run_unit $U 0 2> "$T/err"
[ "$(cut -f1 "$LOG")" = job-ok ] && [ ! -e "$M" ] && ok "once it no longer fails often, the next good run closes the report" || bad "recovered: $(cat "$LOG") / $(cat "$T/err")"
rm -rf "$SALA_STATE_DIR/job-runs"

# ---- set-alert ------------------------------------------------------------------------------------------------------------------------------------
printf '[Unit]\nDescription=old job\nX-Model-Lane=none\nX-Project=projects/example\n\n[Service]\nType=oneshot\nExecStart=%s/hub/scripts/job.sh\n' "$T" > "$T/hub/units/oldjob.service.src"
mkdir -p "$T/hub/units/oldjob/systemd"; mv "$T/hub/units/oldjob.service.src" "$T/hub/units/oldjob/systemd/oldjob.service"
printf '[Unit]\nDescription=old job (timer)\n[Timer]\nOnCalendar=daily\n[Install]\nWantedBy=timers.target\n' > "$T/hub/units/oldjob/systemd/oldjob.timer"
ln -s "$T/hub/units/oldjob/systemd/oldjob.service" "$T/u/oldjob.service"; ln -s "$T/hub/units/oldjob/systemd/oldjob.timer" "$T/u/oldjob.timer"
OLD=$T/hub/units/oldjob/systemd/oldjob.service; cp "$OLD" "$T/oldjob.orig"; : > "$T/ctl.log"
out=$($S job set-alert oldjob 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$(diff <(grep -v '^OnFailure=\|^ExecStopPost=' "$OLD") "$T/oldjob.orig")" ] && [ "$(grep -c '^OnFailure=sala-job-failed@%n.service$' "$OLD")" = 1 ] && [ "$(grep -c '^ExecStopPost=-%h/salamander/bin/salamander job alert ok %n$' "$OLD")" = 1 ] \
    && ok "set-alert adds the two lines and changes nothing else" || bad "set-alert (exit $rc): $out / $(diff "$T/oldjob.orig" "$OLD")"
[ "$(sed -n '1,/^\[Service\]/p' "$OLD" | grep -c '^OnFailure=')" = 1 ] && [ "$(sed -n '/^\[Service\]/,$p' "$OLD" | grep -c '^ExecStopPost=')" = 1 ] && ok "OnFailure= is in [Unit], ExecStopPost= in [Service]" || bad "wrong sections: $(cat "$OLD")"
case "$out" in *"git -C $T/hub add -- units/oldjob/systemd/oldjob.service"*"(sala job set-alert)"*"pull --rebase --autostash"*) ok "set-alert prints the commit steps of a main repo" ;; *) bad "git steps: $out" ;; esac
grep -qx -- '--user daemon-reload' "$T/ctl.log" && ok "set-alert reloads the user manager" || bad "ctl: $(cat "$T/ctl.log")"
cp "$OLD" "$T/oldjob.once"; out=$($S job set-alert oldjob 2>&1); rc=$?
[ "$rc" = 0 ] && cmp -s "$OLD" "$T/oldjob.once" && case "$out" in *"already has the alert lines"*) true;; *) false;; esac && ok "set-alert twice: nothing to do" || bad "second set-alert (exit $rc): $out"
cp "$T/oldjob.orig" "$OLD"; out=$($S job set-alert oldjob.service --quiet 2>&1)
case "$out" in *"git -C"*) bad "--quiet printed git steps: $out" ;; *) grep -q '^OnFailure=' "$OLD" && ok "set-alert --quiet (and NAME.service as the name): the lines, no git steps" || bad "--quiet: $out" ;; esac
out=$($S job set-alert nothere 2>&1); rc=$?
[ "$rc" = 1 ] && ok "set-alert of an unknown job is refused" || bad "unknown job (exit $rc): $out"
out=$($S job set-alert 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"usage: sala job set-alert NAME"*) true;; *) false;; esac && ok "set-alert with no name: usage, exit 2" || bad "no name (exit $rc): $out"
# a unit rendered from a template, and a plain copy not in git, are refused
printf '# Rendered by install.sh from units/r.service.in — edit the template, not this file.\n[Unit]\nDescription=r\n[Service]\nExecStart=/bin/true\n' > "$T/u/rendered.service"
out=$($S job set-alert rendered 2>&1); rc=$?
[ "$rc" = 1 ] && grep -q 'OnFailure' "$T/u/rendered.service" && bad "a rendered unit was edited" || { [ "$rc" = 1 ] && ok "a unit that is not a link into git (a rendered one) is refused and left alone" || bad "rendered (exit $rc): $out"; }
# a pr repo goes through its worktree
mkdir -p "$T/sal-wt/systemd"
printf '[Unit]\nDescription=sal job\nX-Model-Lane=none\nX-Project=projects/tool-a\n\n[Service]\nType=oneshot\nExecStart=%s/sal/bin/tool.sh\n' "$T" > "$T/sal-wt/systemd/saljob.service"
printf '[Unit]\nDescription=sal job (timer)\n[Timer]\nOnCalendar=daily\n[Install]\nWantedBy=timers.target\n' > "$T/sal-wt/systemd/saljob.timer"
ln -s "$T/sal-wt/systemd/saljob.service" "$T/u/saljob.service"; ln -s "$T/sal-wt/systemd/saljob.timer" "$T/u/saljob.timer"
out=$($S job set-alert saljob 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"pass the worktree as --checkout"*) true;; *) false;; esac && ! grep -q '^OnFailure=' "$T/sal-wt/systemd/saljob.service" && ok "a pr repo without --checkout is refused and untouched" || bad "pr without checkout (exit $rc): $out"
out=$($S job set-alert saljob --checkout "$T/sal" 2>&1); rc=$?
[ "$rc" = 2 ] && ok "--checkout of the production checkout is refused" || bad "production checkout (exit $rc): $out"
out=$($S job set-alert saljob --checkout "$T/sal-wt" 2>&1); rc=$?
[ "$rc" = 0 ] && grep -q '^OnFailure=sala-job-failed@%n.service$' "$T/sal-wt/systemd/saljob.service" && case "$out" in *"gh pr create"*) true;; *) false;; esac && ok "a pr repo: the worktree copy is edited and the branch + pull request steps are printed" || bad "pr set-alert (exit $rc): $out"
out=$($S job set-alert saljob --checkout "$T/sal-wt" 2>&1)
case "$out" in *"is not installed"*) bad "note although installed: $out" ;; *) ok "no template note when the template is installed" ;; esac
rm "$T/u/sala-job-failed@.service"; cp "$T/oldjob.orig" "$OLD"; out=$($S job set-alert oldjob --quiet 2>&1)
case "$out" in *"sala-job-failed@.service is not installed in"*) ok "set-alert notes a template that is not installed" ;; *) bad "no note: $out" ;; esac

# ---- the shipped job units carry the lines ---------------------------------------------------------------------------------------------------------
n=0; missing=""
for t in "$ROOT"/systemd/*.timer "$ROOT"/contrib/*/systemd/*.timer; do
    [ -e "$t" ] || continue; sv=${t%.timer}.service; [ -f "$sv" ] || continue; n=$((n+1))
    python3 -I -S -c 'import sys; sys.path.insert(0, sys.argv[1]); import jobalert as j; t = open(sys.argv[2], encoding="utf-8").read(); sys.exit(0 if j.with_alert(t) == t and t.count(j.ONFAILURE_LINE) == 1 and t.count(j.STOPPOST_LINE) == 1 else 1)' "$LIB_JOBALERT_PY_DIR" "$sv" || missing="$missing ${sv#$ROOT/}"
done
[ "$n" -gt 0 ] && [ -z "$missing" ] && ok "every shipped service that has a timer ($n) carries OnFailure= and ExecStopPost= once, in the right sections" || bad "services with a timer but no (or a doubled) alert line:$missing"
[ ! -e "$ROOT/systemd/sala-unit-gaps.timer" ] && ! grep -q '^OnFailure=' "$ROOT/systemd/sala-unit-gaps.service" && ok "a unit with no timer (sala-unit-gaps) is left alone" || bad "sala-unit-gaps.service changed shape"

# ---- install.sh links the template -----------------------------------------------------------------------------------------------------------------
export SALA_JOB_USER_DIR=$T/iu BIN_DIR=$T/ibin; : > "$T/ctl.log"
out=$(bash "$ROOT/install.sh" 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(readlink "$T/iu/sala-job-failed@.service")" = "$ROOT/systemd/sala-job-failed@.service" ] && [ "$(grep -c -- '--user daemon-reload' "$T/ctl.log")" = 1 ] && case "$out" in *"linked $T/iu/sala-job-failed@.service (systemctl --user daemon-reload done)"*) true;; *) false;; esac \
    && ok "install.sh links the template into the user unit folder and reloads once" || bad "install.sh (exit $rc): $out / $(cat "$T/ctl.log")"
: > "$T/ctl.log"; out=$(bash "$ROOT/install.sh" 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/ctl.log" ] && [ "$(readlink "$T/iu/sala-job-failed@.service")" = "$ROOT/systemd/sala-job-failed@.service" ] && case "$out" in *"sala-job-failed"*) false;; *) true;; esac && ok "a second install.sh leaves the link alone: no reload, nothing said" || bad "second install.sh (exit $rc): $out / $(cat "$T/ctl.log")"
rm "$T/iu/sala-job-failed@.service"; cp "$TPL" "$T/iu/sala-job-failed@.service"; : > "$T/ctl.log"
bash "$ROOT/install.sh" > /dev/null 2>&1
[ -L "$T/iu/sala-job-failed@.service" ] && ok "a plain copy of the template is replaced by the link" || bad "the copy stayed"
! grep -q 'disable\|enable\|start\|stop' "$T/ctl.log" && ok "install.sh only reloads: no enable, disable, start or stop" || bad "ctl: $(cat "$T/ctl.log")"
printf '#!/bin/sh\nexit 1\n' > "$T/bin/systemctl-bad"; chmod +x "$T/bin/systemctl-bad"; rm "$T/iu/sala-job-failed@.service"
out=$(SALA_JOB_SYSTEMCTL=$T/bin/systemctl-bad bash "$ROOT/install.sh" 2>&1); rc=$?
[ "$rc" = 0 ] && [ -L "$T/iu/sala-job-failed@.service" ] && case "$out" in *"daemon-reload did not run through"*) true;; *) false;; esac && ok "no user manager: the link is made, install.sh warns and still exits 0" || bad "failing reload (exit $rc): $out"

# a link whose unit file is gone from this checkout's systemd/ is dropped (folder and *.target.wants/), then one reload; nothing else is touched
mkdir -p "$T/iu/timers.target.wants" "$T/other"; : > "$T/other/elsewhere.timer"
ln -s "$ROOT/systemd/retired-x.timer" "$T/iu/timers.target.wants/retired-x.timer"; ln -s "$ROOT/systemd/retired-x.service" "$T/iu/retired-x.service"
ln -s "$ROOT/systemd/sala-job-failed@.service" "$T/iu/timers.target.wants/good.service"; ln -s "$T/other/gone.timer" "$T/iu/elsewhere-gone.timer"
ln -s "$T/other/elsewhere.timer" "$T/iu/elsewhere.timer"; echo plain > "$T/iu/regular.timer"
: > "$T/ctl.log"; out=$(bash "$ROOT/install.sh" 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$T/iu/timers.target.wants/retired-x.timer" ] && [ ! -L "$T/iu/timers.target.wants/retired-x.timer" ] && [ ! -L "$T/iu/retired-x.service" ] \
  && [ "$(grep -c -- '--user daemon-reload' "$T/ctl.log")" = 1 ] && [ "$(grep -c '^dropped dangling link ' <<<"$out")" = 2 ] \
  && [[ $out == *"dropped dangling link $T/iu/timers.target.wants/retired-x.timer"* ]] && ! grep -q 'disable' "$T/ctl.log" \
  && ok "a dangling link into this checkout's systemd/ is dropped (folder and target.wants): one line each, one reload, no disable" || bad "dangling (exit $rc): $out / $(cat "$T/ctl.log")"
[ -L "$T/iu/timers.target.wants/good.service" ] && [ -L "$T/iu/elsewhere-gone.timer" ] && [ -L "$T/iu/elsewhere.timer" ] && [ "$(cat "$T/iu/regular.timer")" = plain ] \
  && ok "a good link, a dangling link elsewhere, a link elsewhere and a regular file stay" || bad "something else was touched"
: > "$T/ctl.log"; out=$(bash "$ROOT/install.sh" 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/ctl.log" ] && [[ $out != *dangling* ]] && ok "a second run drops nothing: no reload, nothing said about a link" || bad "second run (exit $rc): $out / $(cat "$T/ctl.log")"
export SALA_JOB_USER_DIR=$T/u; unset BIN_DIR

# ---- with_alert: the text function ----------------------------------------------------------------------------------------------------------------
res=$(python3 -I -S -c '
import sys; sys.path.insert(0, sys.argv[1]); import jobalert as j
OF, SP = j.ONFAILURE_LINE, j.STOPPOST_LINE
a = j.with_alert("[Unit]\nDescription=d\n\n[Service]\nExecStart=/x\n\n[Install]\nWantedBy=x\n")
print(a.split("\n")[2] == OF, a.split("\n")[3] == "", a.count(SP) == 1, a.index(SP) < a.index("[Install]"), a.endswith("WantedBy=x\n"))
b = j.with_alert("[Unit]\nDescription=d\n[Service]\nExecStart=/x")          # no trailing newline, no blank line
print(b.split("\n") == ["[Unit]", "Description=d", OF, "[Service]", "ExecStart=/x", SP])
c = j.with_alert("[Unit]\nOnFailure=other.service\n[Service]\nExecStart=/x\nExecStopPost=/bin/true\n")
print(c.count("OnFailure=") == 2 and "OnFailure=other.service" in c and c.count("ExecStopPost=") == 2 and c.index("ExecStopPost=/bin/true") < c.index(SP))
print(j.with_alert(c) == c)                                                  # idempotent
print(j.with_alert("[Service]\nExecStart=/x\n") is None, j.with_alert("[Unit]\nDescription=d\n") is None)
src = ["[Unit]", "X=1", "", "[Service]", "ExecStart=/x", ""]
print(j.with_alert_lines(src) == ["[Unit]", "X=1", OF, "", "[Service]", "ExecStart=/x", SP, ""])
' "$LIB_JOBALERT_PY_DIR" 2>&1)
[ "$res" = "$(printf 'True True True True True\nTrue\nTrue\nTrue\nTrue True\nTrue')" ] && ok "with_alert: blank lines kept, no trailing newline, another OnFailure= kept, idempotent, a file without [Unit] or [Service] is None" || bad "with_alert: $res"

# ---- a post that stackshot refuses is not forgotten ------------------------------------------------------------------------------------------------
NOTICES=$SALA_STATE_DIR/notices.tsv
UNSENT_M() { printf '%s\tprojects/example\tunsent\tclient exit 1: stackshot: refused (test)' "$FAILED_Z"; }
fresh; rm -f "$NOTICES"; printf '*\t0\tthis part of the suite is about the post\t-\n' > "$FLOW"
touch "$T/client.fail"; run_unit $U 1 2> "$T/err"
[ "$(cat "$M")" = "$(UNSENT_M)" ] && said "the post to stackshot did not go (client exit 1: stackshot: refused (test))" && ok "a refused post leaves an unsent marker that keeps the refusal" || bad "unsent marker: $(cat "$M" 2>&1) / $(cat "$T/err")"
[ "$(grep -c 'job alert: flaky.service failed and stackshot did not take the report' "$NOTICES" 2>/dev/null)" = 1 ] && grep -q 'sala job check-alerts' "$NOTICES" && ok "and one notice tells every live session, naming the check" || bad "notice: $(cat "$NOTICES" 2>&1)"
run_unit $U 1 2> "$T/err"
said "flaky.service: the post before this one was refused too: client exit 1: stackshot: refused (test)" && [ "$(grep -c 'job alert:' "$NOTICES")" = 1 ] && ok "the next attempt names the refusal and tells the sessions nothing twice" || bad "second refusal: $(cat "$T/err") / $(cat "$NOTICES")"
: > "$LOG"; rm -f "$T/client.fail"; sweep
[ "$(calls)" = 0 ] && [ "$(cat "$M")" = "$(UNSENT_M)" ] && ok "the sweep leaves an unsent marker for an hour" || bad "early unsent sweep: calls $(calls), $(cat "$M")"
age "2 hours"; sweep
[ "$(cat "$LOG")" = "$POSTED" ] && [ "$(cat "$M")" = "$(printf '%s\tprojects/example' "$FAILED_Z")" ] && said "flaky.service: the post was refused" && ok "past the hour the sweep posts it again, names the earlier refusal, and the marker becomes an ordinary reported one" || bad "unsent sweep: $(cat "$LOG") / $(cat "$M") / $(cat "$T/err")"
fresh; printf '*\t0\tthis part of the suite is about the post\t-\n' > "$FLOW"; touch "$T/client.fail"; run_unit $U 1 2> /dev/null; rm -f "$T/client.fail"; : > "$LOG"
run_unit $U 0 2> "$T/err"
[ "$(calls)" = 0 ] && [ ! -e "$M" ] && said "a failure that stackshot never took" && ok "a success while unsent removes the marker and posts no job-ok (there is no item)" || bad "success while unsent: calls $(calls), $(cat "$T/err")"
fresh; printf '*\t0\tthis part of the suite is about the post\t-\n' > "$FLOW"
echo "$M" > "$T/client.race"; touch "$T/client.fail"; run_unit $U 1 2> "$T/err"; rm -f "$T/client.race" "$T/client.fail"
[ ! -e "$M" ] && said "its marker changed while it was sent: left as it is" && ok "a success that lands while a refused post is out is not undone: no unsent marker is written" || bad "resurrected marker: $(cat "$M" 2>&1) / $(cat "$T/err")"
# a job that fails often: a good run mends nothing, so the report that never went stays until it goes, and the sessions are told once
OFTEN_M() { printf '%s\toften' "$(UNSENT_M)"; }
fresh; rm -f "$NOTICES"; records 5; touch "$T/client.fail"; run_unit $U 1 2> /dev/null; run_unit $U 0 2> "$T/err"
[ "$(cat "$M" 2>&1)" = "$(OFTEN_M)" ] && said "it is still to be posted" && ok "a good run of a job that fails often keeps its unsent report" || bad "flapping unsent: $(cat "$M" 2>&1) / $(cat "$T/err")"
run_unit $U 1 2> /dev/null; run_unit $U 0 2> /dev/null; run_unit $U 1 2> /dev/null
[ "$(grep -c 'job alert:' "$NOTICES")" = 1 ] && ok "failures and good runs in turn tell the sessions once" || bad "repeat notices: $(cat "$NOTICES")"
records 1; : > "$LOG"; run_unit $U 0 2> "$T/err"
[ "$(calls)" = 0 ] && [ "$(cat "$M" 2>&1)" = "$(OFTEN_M)" ] && ok "a report that never went is kept after the job no longer fails often" || bad "calmed unsent: $(cat "$M" 2>&1) / $(cat "$T/err")"
rm -f "$T/client.fail"; age "2 hours"; sweep
[ "$(cat "$LOG")" = "$POSTED" ] && [ "$(cat "$M")" = "$(printf '%s\tprojects/example' "$FAILED_Z")" ] && ok "the sweep delivers it" || bad "often sweep: $(cat "$LOG") / $(cat "$M" 2>&1)"
: > "$LOG"; run_unit $U 0 2> "$T/err"
[ "$(cut -f1 "$LOG")" = job-ok ] && [ ! -e "$M" ] && ok "and the next good run closes it" || bad "often close: $(cat "$LOG") / $(cat "$T/err")"
# a marker with no fifth field (written before the job failed often) is kept too, untouched, so the sweep's hour still runs from the last try
fresh; printf '*\t0\tthis part of the suite is about the post\t-\n' > "$FLOW"; mkdir -p "${M%/*}"; UNSENT_M > "$M"; echo >> "$M"; records 5; age "2 hours"; before=$(stat -c %Y "$M"); run_unit $U 0 2> "$T/err"
[ "$(cat "$M" 2>&1)" = "$(UNSENT_M)" ] && [ "$(stat -c %Y "$M")" = "$before" ] && ok "a good run leaves the marker and its time as they were" || bad "untouched marker: $(cat "$M" 2>&1) / $(cat "$T/err")"
rm -rf "${SALA_STATE_DIR:?}/job-runs"
fresh

# ---- where a failure is filed: a project page, else the fallback page -----------------------------------------------------------------------------------
now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
python3 - "$T/projects.json" "$now" <<'PY'
import json, sys
a = {"ex-main": {"front": True}}
p = {"p1": {"type": "project", "status": "active", "agents": a},
     "p2": {"type": "project", "status": "active", "agents": a},
     "p3": {"type": "project", "status": "active", "agents": {}},
     "p4": {"type": "project", "status": "done", "agents": a},
     "p5": {"type": "note", "status": "active", "agents": a}}
json.dump({"schema": 1, "generated": sys.argv[2], "by_key": {"projects/example": "p1", "projects/fallback": "p2", "projects/empty": "p3", "projects/old": "p4", "infra/note": "p5"}, "projects": p}, open(sys.argv[1], "w"))
PY
rm -f "$FLOW"; printf '*\t0\tthis part of the suite is about the post\t-\n' > "$FLOW"
route_of() { : > "$LOG"; run_unit "$1" 1 2> "$T/err"; cut -f5 "$LOG"; rm -f "$(marker "$1")"; }
unit_with() { printf '[Unit]\nDescription=r\nX-Project=%s\nOnFailure=sala-job-failed@%%n.service\n[Service]\nExecStart=/bin/true\nExecStopPost=-%%h/salamander/bin/salamander job alert ok %%n\n' "$2" > "$T/u/$1.service"; }
unit_with r1 projects/example; unit_with r2 infra/stuff; unit_with r3 projects/empty; unit_with r4 projects/old; unit_with r5 infra/note
[ "$(route_of r1.service)" = projects/example ] && ok "a project page with an agent is posted under its own key" || bad "page route: $(cat "$LOG")"
[ "$(route_of r2.service)" = infra/stuff ] && ok "no fallback set: a label that is no page is posted as it is (as before)" || bad "no fallback: $(cat "$LOG")"
export SALA_JOB_ALERT_FALLBACK=projects/fallback
[ "$(route_of r2.service)" = projects/fallback ] && said "infra/stuff is no project page, so it goes to projects/fallback" && ok "SALA_JOB_ALERT_FALLBACK: a label that is no page goes to the fallback page, and the log says so" || bad "fallback: $(cat "$LOG") / $(cat "$T/err")"
[ "$(route_of r3.service)" = projects/fallback ] && ok "a page that lists no front or builder agent goes to the fallback" || bad "empty page: $(cat "$LOG")"
[ "$(route_of r4.service)" = projects/fallback ] && [ "$(route_of r5.service)" = projects/fallback ] && ok "a finished page and a page that is a note go to the fallback" || bad "inactive page: $(cat "$LOG")"
[ "$(SALA_UNIT_PROJECT_MAP='infra/stuff=projects/example' route_of r2.service)" = projects/example ] && ok "a label mapped by SALA_UNIT_PROJECT_MAP is posted as the page key" || bad "mapped: $(cat "$LOG")"
rm -f "$T/projects.json"; [ "$(route_of r2.service)" = infra/stuff ] && ok "a record that cannot be read: the post goes as given, nothing is held back" || bad "no record: $(cat "$LOG")"

# ---- sala job check-alerts ---------------------------------------------------------------------------------------------------------------------------
python3 - "$T/projects.json" "$now" <<'PY'
import json, sys
a = {"ex-main": {"front": True}}
p = {"p1": {"type": "project", "status": "active", "agents": a}, "p2": {"type": "project", "status": "active", "agents": a}, "p3": {"type": "project", "status": "active", "agents": {}}}
json.dump({"schema": 1, "generated": sys.argv[2], "by_key": {"projects/example": "p1", "projects/fallback": "p2", "projects/empty": "p3"}, "projects": p}, open(sys.argv[1], "w"))
PY
for j in routed lost empty; do out=$($S job add "ck$j" "${ADD[@]}" 2>&1) || bad "add ck$j: $out"; done
setp() { sed -i "s#^X-Project=.*#X-Project=$2#" "$T/hub/units/ck$1/systemd/ck$1.service"; ln -sf "$T/hub/units/ck$1/systemd/ck$1.service" "$T/u/ck$1.service"; }
setp routed projects/example; setp lost infra/stuff; setp empty projects/empty
unset SALA_JOB_ALERT_FALLBACK
out=$($S job check-alerts 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"NO ROUTE cklost.service"*"infra/stuff is no project page, and SALA_JOB_ALERT_FALLBACK is not set"*) true;; *) false;; esac \
    && case "$out" in *"NO ROUTE ckempty.service"*"projects/empty lists no front or builder agent"*) true;; *) false;; esac \
    && case "$out" in *"ckrouted.service"*"-> projects/example, ex-main"*) true;; *) false;; esac && ok "check-alerts: exit 1, lists each job with no route and why, shows the ones that have one" || bad "check-alerts (exit $rc): $out"
case "$out" in *"with none; map each label"*) ok "and ends with the count and what to do" ;; *) bad "no count line: $out" ;; esac
out=$($S job check-alerts --quiet 2>&1); case "$out" in *"-> projects/example"*) bad "--quiet listed a routed job: $out" ;; *"NO ROUTE cklost"*) ok "--quiet lists only the jobs with no route" ;; *) bad "--quiet: $out" ;; esac
out=$(SALA_JOB_ALERT_FALLBACK=projects/fallback SALA_UNIT_PROJECT_MAP='projects/empty=projects/example' $S job check-alerts 2>&1); rc=$?
[ "$rc" = 0 ] && case "$out" in *"cklost.service"*"projects/fallback (fallback: infra/stuff is no project page)"*"0 with none"*) true;; *) false;; esac && ok "with a fallback page and a map every job has a route: exit 0" || bad "check-alerts with fallback (exit $rc): $out"
out=$(SALA_JOB_ALERT_FALLBACK=projects/empty $S job check-alerts 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"the fallback projects/empty lists no front or builder agent"*) true;; *) false;; esac && ok "a fallback that is no usable page does not count as a route" || bad "bad fallback (exit $rc): $out"
rm -f "$T/projects.json"; out=$($S job check-alerts 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"nothing was checked"*) true;; *) false;; esac && ok "no readable project record: exit 2 and it says nothing was checked" || bad "no record (exit $rc): $out"
python3 - "$T/projects.json" "$now" <<'PY'
import json, sys
json.dump({"schema": 1, "generated": sys.argv[2], "by_key": {"projects/example": ["p1"]}, "projects": {"p1": {"type": "project", "status": "active"}}}, open(sys.argv[1], "w"))
PY
out=$($S job check-alerts 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"not in a shape this version reads"*"nothing was checked"*) true;; *) false;; esac && case "$out" in *Traceback*) false;; *) true;; esac && ok "a record of an unexpected shape: exit 2 and one clear line, no traceback" || bad "odd record (exit $rc): $out"
out=$($S job check-alerts --bogus 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"usage: sala job check-alerts"*) true;; *) false;; esac && ok "check-alerts with an unknown flag: usage, exit 2" || bad "bad flag (exit $rc): $out"
for j in routed lost empty; do rm -f "$T/u/ck$j.service"; done

# ---- a client in a stackshot checkout runs in that checkout's uv project ------------------------------------------------------------------------------
# the plain python3 has no database driver, so the client could not read the registry. systemd's PATH has no ~/.local/bin, where uv sits.
mkdir -p "$T/ss/stackshot/fleet" "$HOME/.local/bin"; : > "$T/ss/pyproject.toml"; cp "$T/bin/client" "$T/ss/stackshot/fleet/client.py"
cat > "$HOME/.local/bin/uv" <<'SH'
#!/bin/sh
echo "$*" >> "$JA_T/uv.log"
while [ $# -gt 0 ] && [ "$1" != python ]; do shift; done
shift; [ "$1" != -c ] || exit 0   # the question whether the project runs: this one does
exec python3 "$@"
SH
chmod +x "$HOME/.local/bin/uv"
printf '*\t0\tthis part of the suite is about the post\t-\n' > "$FLOW"; rm -f "$T/projects.json"
in_checkout() { : > "$LOG"; : > "$T/uv.log"; env -u SALA_STACKSHOT_CLIENT -u SALA_STACKSHOT_UV PATH=/usr/bin:/bin SALA_STACKSHOT_DIR="$T/ss" $S job alert failed "$1" > /dev/null 2> "$T/err"; }
in_checkout env1.service
case "$(tail -n 1 "$T/uv.log")" in "run --quiet --frozen --project $T/ss --extra server python $T/ss/stackshot/fleet/client.py job-failed env1.service $HOST "*) ok "a client in a stackshot checkout runs through uv in that checkout's project, with uv found outside PATH" ;; *) bad "uv was run as: '$(cat "$T/uv.log")' / $(cat "$T/err")" ;; esac
[ "$(calls)" = 1 ] && [ "$(cut -f1,2 "$LOG")" = "$(printf 'job-failed\tenv1.service')" ] && ok "and the client gets the same words as before" || bad "client log: $(cat "$LOG")"
printf '#!/bin/sh\necho "$*" >> "$JA_T/uv.log"\necho "error: no lockfile (test)" >&2; exit 2\n' > "$HOME/.local/bin/uv"; in_checkout env3.service
[ "$(calls)" = 1 ] && [ "$(cut -f1,2 "$LOG")" = "$(printf 'job-failed\tenv3.service')" ] && grep -q 'runs under python3: error: no lockfile (test)' "$T/err" && ok "a uv that cannot run the project: the client runs once under python3, and the log says why" || bad "failing uv: calls $(calls), $(cat "$T/err")"
rm -f "$HOME/.local/bin/uv"; in_checkout env2.service
[ "$(calls)" = 1 ] && [ ! -s "$T/uv.log" ] && ok "a box with no uv: the client still runs, under python3" || bad "no uv: calls $(calls), $(cat "$T/err")"

# ---- the resident units sala ships carry the alert lines (read from the files) -------------------------------------------------------------------------
# Each names its project and the failure template in [Unit]; each closes on a clean stop, and all but tmux also start the template from ExecStopPost=
# (before the ok line), since a unit that is restarted or stops by itself is not always seen by OnFailure=.
section() { awk -v s="[$1]" '/^\[/ {on = ($0 == s); next} on' "$2"; }
OK_LINE='ExecStopPost=-%h/salamander/bin/salamander job alert ok %n'
FAIL_LINE='ExecStopPost=-/bin/sh -c '\''[ "$$SERVICE_RESULT" = success ] || systemctl --user start --no-block sala-job-failed@%n.service'\'''
for u in systemd/sala-follow.service systemd/sala-cipoll.service web/contrib/sala-web.service web/contrib/sala-web-ttyd.service \
         web/contrib/sala-peer-forward.service contrib/member/systemd/tmux.service contrib/member/systemd/sala-member-proxy.service; do
    head=$(section Unit "$u"); posts=$(section Service "$u" | grep '^ExecStopPost=')
    case $u in */tmux.service) want=$OK_LINE ;; *) want=$FAIL_LINE$'\n'$OK_LINE ;; esac
    [ "$(printf '%s\n' "$head" | grep -c -x -F 'X-Project=sala/salamander')" = 1 ] && [ "$(printf '%s\n' "$head" | grep -c -x -F 'OnFailure=sala-job-failed@%n.service')" = 1 ] \
        && [ "$posts" = "$want" ] && ok "$u: project, OnFailure= and ExecStopPost=" || bad "$u: [Unit] '$head' ExecStopPost '$posts'"
done

# install.sh --web writes the checkout's path into the ok line too
( . "$ROOT/lib/webunits.sh"; XDG_CONFIG_HOME=$T/webcfg web_units_install "$ROOT" ) > /dev/null 2> "$T/err"
case "$ROOT" in "$HOME"/*) wroot="%h/${ROOT#"$HOME"/}" ;; *) wroot=$ROOT ;; esac
for u in sala-web.service sala-web-ttyd.service; do
    grep -q -x -F "ExecStopPost=-$wroot/bin/salamander job alert ok %n" "$T/webcfg/systemd/user/$u" && ok "installed $u: the ok line runs this checkout's salamander" || bad "installed $u: $(grep '^ExecStopPost=' "$T/webcfg/systemd/user/$u") / $(cat "$T/err")"
done

echo "jobalert: $([ $fail = 0 ] && echo pass || echo FAIL)"
exit $fail
