#!/usr/bin/env bash
# tests/jobs.sh — `sala job` and the unit-gap watcher (lib/job.sh, lib/unitjob.py, lib/unit-repos.tsv, lib/watch.sh unit_gaps_tick,
# systemd/sala-unit-gaps.{path,service}; docs/units.md). Everything runs in one temporary tree: temporary git repos stand for team-config (flow
# main), salamander (flow pr, with a worktree) and stackshot (no unit folder), the unit folders are temporary
# (SALA_JOB_USER_DIR, SALA_JOB_SYSTEM_DIR), systemctl is a stub that logs its arguments (SALA_JOB_SYSTEMCTL) and stackshot's client.py a stub
# that parses `post job-gap open|clear` as strictly as the real one (two-argument options, a known repo, 600 characters) and logs its argv.
# Nothing touches the real unit folders, systemd or the board.
#   add      refusals (no description, no or bad lane, no or bad project, unknown repo, missing script, taken name, a repo with no unit folder, a pr repo
#            without a worktree) write nothing; a good add writes the two files with Description=, X-Model-Lane= and X-Project=, links them,
#            daemon-reload + enable --now, prints the git steps and commits nothing; --scope system calls no systemctl and prints the root line
#   list/remove/relink    the table, the removal (links, files, the commit steps), the relink after a pull request is deployed
#   check    the gaps (no Description=, no lane, a bad lane, no X-Project=, not in git; a package's unit ignored; a tracked twin and a stackshot-rendered file
#            are in git), the owner builder from the script's repo, one `post job-gap open` per timer and gap (the repo's GitHub owner/name, the `*`
#            row as example-org/team-config, a detail of at most 600 characters), deduped, at most three a pass, a failed open or clear retried (the
#            record kept as it was), a fixed gap closed with `post job-gap clear` and its record dropped, a record of the message era opened once,
#            no client or an old client = exit 0; the sala-watch tick (`watch --unit-gaps`) doing the same, off with SALA_UNIT_GAPS=off
#   X-Runs-With  `add --runs-with` (a value written once after X-Project=, capitals read as lower case, an invalid or empty one refused with the usage; none given: added
#            and reported unplaced), `list` (the RUNS WITH column, `unplaced` for a job with no valid value) and `list --unplaced`, `sala job set-runs-with`
#            (insert, replace, idempotent, --quiet, a pr repo through a worktree, a system-scope job, refusals) and with_runs_with
#   X-Project the no-project gap in check and check --post, `sala job set-project` (insert, replace, idempotent, --quiet, a pr repo
#            through a worktree, a system-scope job, refusals), with_project, and contrib/backfill-job-projects.sh (dry run, set, already, skipped, failed)
#   on / off  `sala job on|off NAME [--by WHO]`: the marker file and the drop-in a reboot honours, never `systemctl disable`, idempotence, who (--by, the session's name, the shell's user),
#            the log line, a refused unknown name, a failing systemctl rolled back, `list`'s STATE column, `remove` clearing what off left
# Usage: bash tests/jobs.sh   (exit 0 = pass; a few seconds). The temporary tree is locked while the suite runs and removed at its end.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
. "$ROOT/tests/lib.sh"
lib_r jobrun.py; export LIB_JOBRUN_PY=$LIB_FILE
lib_r unit-repos.tsv; export LIB_UNIT_REPOS_TSV=$LIB_FILE
lib_r unitjob.py; export LIB_UNITJOB_PY_DIR=$LIB_DIR
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-jobs.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
trap 'exec 8<&-; rm -rf "$T"' EXIT
export HOME=$T/home SALA_CONFIG=/dev/null XDG_STATE_HOME=$T/state
export SALA_JOB_USER_DIR=$T/u SALA_JOB_SYSTEM_DIR=$T/s SALA_JOB_SYSTEMCTL=$T/bin/systemctl SALA_JOB_REPOS=$T/repos.tsv
export SALA_STATE_DIR=$T/state/salamander SALA_STACKSHOT_CLIENT=$T/bin/client SALA_LOG_DIR=$T/log
mkdir -p "$HOME" "$T/bin" "$T/u" "$T/s" "$SALA_LOG_DIR"
S="bash $ROOT/bin/salamander"
G="git -c user.name=t -c user.email=t@t -c commit.gpgsign=false"

# stand-ins: systemctl logs its arguments; the client is a fake stackshot client.py with only `post job-gap open|clear` (below)
printf '#!/bin/sh\necho "$*" >> "%s/ctl.log"\nexit 0\n' "$T" > "$T/bin/systemctl"
export JOBS_T=$T
cat > "$T/bin/client" <<'PY'
#!/usr/bin/env python3
# A fake stackshot client.py: `post job-gap open <timer> <code> --repo R [--project P] [--detail T] [--sender L]` and `... clear <timer> <code> [--sender L]`, parsed as strictly as
# the real one (client.py job_gap and _opts: `--name value` in two argv slots, never `--name=value`; anything left over prints the usage and exits 1; --repo needed
# for an open and one of the three repos stackshot lists; a detail of at most 600 characters). Appends its argv, TAB-joined, to $JOBS_T/client.log; keeps one open
# item per "timer|code" in $JOBS_T/client.items (open: the same id for a repeat; clear: closes it, "no open item" and exit 0 when there is none); refuses the verb named in
# the file $JOBS_T/client.fail (open, clear or all), after logging the call.
import os, sys, zlib
T = os.environ["JOBS_T"]; a = sys.argv[1:]
USAGE = ('usage: client.py post job-gap open <timer> <code> --repo <owner/name> [--project <page>] [--detail "<text, at most 600 characters>"] [--sender <label>]\n'
         '       client.py post job-gap clear <timer> <code> [--sender <label>]')
KNOWN = ("example-org/team-config", "example-org/salamander", "example-org/stackshot")
open(os.path.join(T, "client.log"), "a").write("\t".join(a) + "\n")
if a[:2] != ["post", "job"]: open(os.path.join(T, "other.config"), "a").write((os.environ.get("STACKSHOT_CONFIG") or "-") + "\n")
def die(m): print(m, file=sys.stderr); sys.exit(1)
# `post job put|remove <name> …` (the job's record): flags as strict as client.py job(), one row per machine in $JOBS_T/job.records ("name TAB machine"), and the server's two
# refusals the tests need (a new job with no --class; a removal of the only machine's row). $JOBS_T/job.fail refuses every call, after logging it and whether a pass came along.
if a[:2] == ["post", "job"]:
    open(os.path.join(T, "job.pass"), "a").write("set\n" if os.environ.get("STACKSHOT_CLIENT_PASS") else "none\n")
    open(os.path.join(T, "job.config"), "a").write((os.environ.get("STACKSHOT_CONFIG") or "-") + "\n")
    verb, name, rest = a[2], a[3], a[4:]
    known = {"--class", "--trigger", "--job-board", "--runs-as", "--schedule", "--description", "--lane", "--project", "--repo", "--script", "--args", "--scope", "--sign-in", "--archived", "--machine"} if verb == "put" else {"--machine"}
    if verb not in ("put", "remove") or len(rest) % 2 or any(f not in known for f in rest[::2]): die("usage: client.py post job put <name> …")
    opt = dict(zip(rest[::2], rest[1::2]))
    if os.path.exists(os.path.join(T, "job.fail")): die("stackshot: job not %s [0] refused (test)" % ("recorded" if verb == "put" else "removed"))
    rp = os.path.join(T, "job.records")
    rows = [l.rstrip("\n").split("\t") for l in open(rp)] if os.path.exists(rp) else []
    mine = [r for r in rows if r[0] == name]
    if verb == "put":
        if not mine and "--class" not in opt: die("stackshot: job not recorded [400] a new job needs class")
        rows += [] if mine else [[name, "here"]]
        print("%s %s: class %s" % ("updated" if mine else "recorded", name, opt.get("--class", "user")))
    else:
        machine = opt.get("--machine")
        here = [r for r in mine if machine in (None, r[1]) or r[1] == "here"]
        if machine and mine and len(here) == len(mine): die("stackshot: job not removed [400] %s is the job's only machine: remove the job itself (no machine named)" % machine)
        rows = [r for r in rows if r not in here]
        print("removed %s" % name if here else "no record of %s" % name)
    open(rp, "w").write("".join("%s\t%s\n" % tuple(r) for r in rows))
    sys.exit(0)
if a[:2] != ["post", "job-gap"]: die(USAGE)
a = a[2:]; verb = a[0] if a else ""
if verb not in ("open", "clear") or len(a) < 3 or a[1].startswith("--") or a[2].startswith("--"): die(USAGE)
timer, code, r, opt = a[1].strip(), a[2].strip(), a[3:], {}
for k in (("repo", "project", "detail", "sender") if verb == "open" else ("sender",)):
    if "--" + k in r:
        i = r.index("--" + k)
        if i + 1 >= len(r): die("--" + k + " needs a value\n" + USAGE)
        opt[k] = r[i + 1]; del r[i:i + 2]
if r: die(USAGE)
repo, detail = opt.get("repo", "").strip(), opt.get("detail", "").strip()
if not timer or not code or (verb == "open" and not repo): die(USAGE)
if len(detail) > 600: die("the detail is %d characters and at most 600 are taken: shorten it" % len(detail))
if verb == "open" and repo not in KNOWN: die("stackshot: job gap not opened [400] unknown repo %s (known: %s)" % (repo, ", ".join(KNOWN)))
fp = os.path.join(T, "client.fail")
if os.path.exists(fp) and open(fp).read().strip() in (verb, "all"): die("stackshot: job gap not %s [0] refused (test)" % ("opened" if verb == "open" else "cleared"))
ip = os.path.join(T, "client.items")
items = dict(l.rstrip("\n").split("\t") for l in open(ip)) if os.path.exists(ip) else {}
key = timer + "|" + code
if verb == "open":
    if key not in items: items[key] = "board#%d" % (500 + zlib.crc32(key.encode()) % 9000)
    print(items[key])
elif key in items: print(items.pop(key))
else: print("stackshot: no open item for that gap; nothing was closed", file=sys.stderr)
open(ip, "w").write("".join("%s\t%s\n" % kv for kv in items.items()))
PY
chmod +x "$T/bin/systemctl" "$T/bin/client"

# three repos: hub (flow main), sal (flow pr, a worktree), ss (no unit folder)
for r in hub sal ss; do mkdir -p "$T/$r"; $G -C "$T/$r" init -q -b main; echo "# $r" > "$T/$r/README.md"; $G -C "$T/$r" add README.md; $G -C "$T/$r" commit -q -m init; done
mkdir -p "$T/hub/scripts" "$T/sal/bin" "$T/ss/units"
printf '#!/bin/sh\necho hi\n' > "$T/hub/scripts/job.sh"; chmod +x "$T/hub/scripts/job.sh"
printf '#!/bin/sh\necho hi\n' > "$T/sal/bin/tool.sh"; chmod +x "$T/sal/bin/tool.sh"
printf 'print(1)\n' > "$T/hub/scripts/run.py"
printf '[Unit]\nDescription=r\nX-Model-Lane=none\n' > "$T/ss/units/r.service.in"
$G -C "$T/sal" worktree add -q "$T/sal-wt" -b topic
{ printf '# test table\n'
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' hub "$T/hub" 'units/{name}/systemd' units/systemd-system main projects/example cfg-agent 'hub note NAME' example-org/team-config
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' sal "$T/sal" systemd - pr projects/tool-a tool-agent 'sal note for NAME: relink' example-org/salamander
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' ss "$T/ss" - - pr projects/tool-b ui-agent 'ss renders its units from templates' example-org/stackshot
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' '*' - - - - projects/example misc-agent 'no known repo' example-org/team-config; } > "$T/repos.tsv"

count_files() { find "$T/hub/units" "$T/sal/systemd" "$T/sal-wt/systemd" "$T/u" "$T/s" -mindepth 1 2>/dev/null | wc -l; }
ADD=(--repo hub --script "$T/hub/scripts/job.sh" --schedule '*-*-* 03:30:00 UTC' --description 'nightly thing' --lane none --project projects/example)
refused() {  # <label> <want exit> <stderr substring> <args…>: the refusal's exit code and wording, and that it wrote nothing
    local label=$1 want=$2 sub=$3 before after out rc; shift 3
    before=$(count_files); out=$($S job add "$@" 2>&1); rc=$?; after=$(count_files)
    [ "$rc" = "$want" ] && case "$out" in *"$sub"*) true;; *) false;; esac && [ "$before" = "$after" ] && ok "refused: $label" || bad "refused: $label (exit $rc, want $want, wrote $((after-before)) file(s)): $out"
}

# ---- add: refusals ------------------------------------------------------------------------------------------------------------------
refused "no description" 2 "--description is required" j1 --project projects/example --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --lane none
refused "usage line printed" 2 "usage: sala job add NAME" j1 --project projects/example --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --lane none
refused "no lane" 2 "--lane is required" j1 --project projects/example --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --description d
refused "no project" 2 "--project is required" j1 --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --description d --lane none
refused "a project with no scope" 2 "--project 'general' is not scope/project" j1 --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --description d --lane none --project general
refused "a project in capitals" 2 "--project 'Projects/General' is not scope/project" j1 --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --description d --lane none --project Projects/General
refused "bad lane" 2 "--lane 'llm' is none of" j1 --project projects/example --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --description d --lane llm
refused "empty description" 2 "--description is required" j1 --project projects/example --repo hub --script "$T/hub/scripts/job.sh" --schedule daily --description "" --lane none
refused "unknown repo" 2 "unknown repo 'nope' (known: hub | sal | ss)" j1 --project projects/example --repo nope --script "$T/hub/scripts/job.sh" --schedule daily --description d --lane none
refused "script is not there" 2 "does not exist" j1 --project projects/example --repo hub --script "$T/nothing.sh" --schedule daily --description d --lane none
refused "no schedule" 2 "--schedule is required" j1 --project projects/example --repo hub --script "$T/hub/scripts/job.sh" --description d --lane none
refused "bad name" 2 "name 'Bad Name'" "Bad Name" "${ADD[@]}"
refused "a repo with no unit folder" 1 "ss renders its units from templates" j1 --project projects/example --repo ss --script "$T/hub/scripts/job.sh" --schedule daily --description d --lane none
refused "a pr repo without a worktree" 2 "worktree add" j1 --project projects/example --repo sal --script "$T/sal/bin/tool.sh" --schedule daily --description d --lane none
refused "a script that cannot run" 2 "not executable" j1 --project projects/example --repo hub --script "$T/hub/README.md" --schedule daily --description d --lane none
if command -v systemd-analyze >/dev/null 2>&1; then refused "a schedule systemd rejects" 2 "systemd does not accept" j1 --project projects/example --repo hub --script "$T/hub/scripts/job.sh" --schedule 'not a time' --description d --lane none; fi
[ ! -s "$T/ctl.log" ] && ok "no systemctl call for any refusal" || bad "systemctl was called for a refusal: $(cat "$T/ctl.log")"

# ---- add: a good one (hub, flow main) -----------------------------------------------------------------------------------------------
out=$($S job add nightly "${ADD[@]}" --note "no model" 2>&1); rc=$?
SVC=$T/hub/units/nightly/systemd/nightly.service; TMR=$T/hub/units/nightly/systemd/nightly.timer
[ "$rc" = 0 ] && [ -f "$SVC" ] && [ -f "$TMR" ] && ok "add wrote the service and the timer into the repo's unit folder" || bad "add failed (exit $rc): $out"
[ "$(grep -c '^Description=nightly thing$' "$SVC")" = 1 ] && [ "$(grep -c '^X-Model-Lane=none$' "$SVC")" = 1 ] && [ "$(grep -c '^X-Model-Note=no model$' "$SVC")" = 1 ] && ok "service: Description=, X-Model-Lane= and X-Model-Note= in [Unit]" || bad "service text: $(cat "$SVC")"
[ "$(grep -c '^X-Project=projects/example$' "$SVC")" = 1 ] && [ "$(sed -n '1,/^\[Service\]/p' "$SVC" | grep -c '^X-Project=')" = 1 ] && ok "service: X-Project= once, in [Unit]" || bad "service has no X-Project= in [Unit]: $(cat "$SVC")"
REC='/usr/bin/python3 -I -S %h/salamander/lib/jobrun.py run %n -- '   # what every new job's ExecStart= starts with (lib/jobrun.py: the run record)
grep -qxF "ExecStart=${REC}$T/hub/scripts/job.sh" "$SVC" && grep -q '^Type=oneshot$' "$SVC" && ok "service: oneshot, ExecStart is the script behind the run-record wrapper" || bad "ExecStart: $(grep ExecStart "$SVC")"
grep -q '^OnCalendar=\*-\*-\* 03:30:00 UTC$' "$TMR" && grep -q '^Persistent=true$' "$TMR" && grep -q '^Unit=nightly.service$' "$TMR" && grep -q '^WantedBy=timers.target$' "$TMR" && ok "timer: OnCalendar, Persistent, Unit, [Install]" || bad "timer text: $(cat "$TMR")"
[ "$(readlink "$T/u/nightly.service")" = "$SVC" ] && [ "$(readlink "$T/u/nightly.timer")" = "$TMR" ] && ok "linked into the user unit folder" || bad "links: $(ls -l "$T/u")"
grep -qx -- '--user daemon-reload' "$T/ctl.log" && grep -qx -- '--user enable --now nightly.timer' "$T/ctl.log" && ok "daemon-reload, then enable --now the timer" || bad "systemctl calls: $(cat "$T/ctl.log")"
case "$out" in *"git -C $T/hub add -- units/nightly/systemd/nightly.service units/nightly/systemd/nightly.timer"*"pull --rebase --autostash"*"hub note nightly"*) ok "prints the git status, the commit steps for a main repo and the repo's note" ;; *) bad "git steps: $out" ;; esac
case "$out" in *"note: nightly is unplaced: no --runs-with (servers | sessions | home)"*"set-runs-with nightly"*) ok "add without --runs-with: accepted, and the output says the job is unplaced" ;; *) bad "no unplaced note: $out" ;; esac
! grep -q '^X-Runs-With=' "$SVC" && ok "add without --runs-with: no X-Runs-With= line written" || bad "an X-Runs-With= line without the flag: $(cat "$SVC")"
[ "$($G -C "$T/hub" log --oneline | wc -l)" = 1 ] && [ -z "$($G -C "$T/hub" diff --cached --name-only)" ] && ok "nothing committed, nothing staged" || bad "add committed or staged something"
refused "a taken name" 1 "is taken" nightly "${ADD[@]}"
# --lane wraps ExecStart in `salamander lane exec LANE --`; none, api and sdk (no environment for a job) stay bare; max is read as subscription-1
LANEARGS=(--repo hub --script "$T/hub/scripts/job.sh" --schedule daily --description 'lane thing' --project projects/example --runs-with home)
$S job add laned "${LANEARGS[@]}" --lane subscription-1 >/dev/null 2>&1; LS=$T/hub/units/laned/systemd/laned.service
grep -qxF "ExecStart=${REC}%h/.local/bin/salamander lane exec subscription-1 -- $T/hub/scripts/job.sh" "$LS" && grep -qx 'X-Model-Lane=subscription-1' "$LS" && ok "add --lane subscription-1: ExecStart runs the script through salamander lane exec" || bad "laned ExecStart: $(grep -E 'ExecStart|X-Model' "$LS" 2>&1)"
$S job add laned-py --repo hub --script "$T/hub/scripts/run.py" --schedule daily --description 'lane py' --project projects/example --runs-with home --lane bedrock --args merge >/dev/null 2>&1
grep -qxF "ExecStart=${REC}%h/.local/bin/salamander lane exec bedrock -- %h/.local/bin/uv run --script $T/hub/scripts/run.py merge" "$T/hub/units/laned-py/systemd/laned-py.service" && ok "add --lane bedrock: the uv line and its arguments follow the wrapper" || bad "laned-py ExecStart: $(grep ExecStart "$T/hub/units/laned-py/systemd/laned-py.service" 2>&1)"
$S job add laned-max "${LANEARGS[@]}" --lane max >/dev/null 2>&1
grep -qxF "ExecStart=${REC}%h/.local/bin/salamander lane exec subscription-1 -- $T/hub/scripts/job.sh" "$T/hub/units/laned-max/systemd/laned-max.service" && ok "add --lane max: the wrapper names the current lane code" || bad "laned-max: $(grep ExecStart "$T/hub/units/laned-max/systemd/laned-max.service" 2>&1)"
! grep -q 'lane exec' "$SVC" && ok "add --lane none: ExecStart has no lane wrapper" || bad "lane none was wrapped: $(grep ExecStart "$SVC")"
$S job add laned-sdk "${LANEARGS[@]}" --lane sdk >/dev/null 2>&1
! grep -q 'lane exec' "$T/hub/units/laned-sdk/systemd/laned-sdk.service" && grep -qx 'X-Model-Lane=sdk' "$T/hub/units/laned-sdk/systemd/laned-sdk.service" && ok "add --lane sdk: no wrapper (lane exec has no environment for it)" || bad "sdk: $(cat "$T/hub/units/laned-sdk/systemd/laned-sdk.service" 2>&1)"
refused "an unknown lane writes no unit" 2 "--lane 'nolane' is none of" laned-bad "${LANEARGS[@]}" --lane nolane
# the wrapper is not the script: ~/.local/bin/salamander links into repo sal, the job's script is in hub; wrapped or bare, the scan names hub's script and hub as owner
mkdir -p "$HOME/.local/bin"; printf '#!/bin/sh\n' > "$T/sal/bin/salamander"; chmod +x "$T/sal/bin/salamander"; ln -s "$T/sal/bin/salamander" "$HOME/.local/bin/salamander"
$S job add own-wrapped "${LANEARGS[@]}" --lane bedrock >/dev/null 2>&1; $S job add own-bare "${LANEARGS[@]}" --lane none >/dev/null 2>&1
own=$(PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
r = unitjob.load_repos()
for row in unitjob.scan(r):
    if row["timer"] in ("own-wrapped.timer", "own-bare.timer"): print(row["timer"], row["script"], unitjob.owner_of(row, r)[0])' "$LIB_UNITJOB_PY_DIR" | sort)
want="own-bare.timer $T/hub/scripts/job.sh hub
own-wrapped.timer $T/hub/scripts/job.sh hub"
[ "$own" = "$want" ] && ok "a lane-wrapped unit's script and owner are the job's, not the salamander launcher's repo (same as --lane none)" || bad "wrapped owner: $own"
# a python script and the other schedule forms
out=$($S job add pyjob --repo hub --script "$T/hub/scripts/run.py" --schedule OnBootSec=5min --schedule OnUnitActiveSec=1h --description 'py thing' --lane api --project projects/example --args 'merge' 2>&1)
PYS=$T/hub/units/pyjob/systemd
grep -qxF "ExecStart=${REC}%h/.local/bin/uv run --script $T/hub/scripts/run.py merge" "$PYS/pyjob.service" && grep -qx 'OnBootSec=5min' "$PYS/pyjob.timer" && grep -qx 'OnUnitActiveSec=1h' "$PYS/pyjob.timer" \
    && ! grep -q 'Persistent' "$PYS/pyjob.timer" && ok "a .py goes through uv; monotonic schedules are written as given (no Persistent)" || bad "pyjob: $out"

# ---- list -----------------------------------------------------------------------------------------------------------------------------
out=$($S job list 2>&1)
case "$out" in *PROJECT*nightly*hub*"OnCalendar=*-*-* 03:30:00 UTC"*none*projects/example*yes*user*) ok "list: name, repo, schedule, lane, project, in git" ;; *) bad "list: $out" ;; esac

# ---- SALA_UNIT_PROJECT_MAP: a unit's X-Project= shown as another project; unset, empty or malformed = as written -------------------------
out=$(SALA_UNIT_PROJECT_MAP="projects/example=team/docs" $S job list 2>&1)
case "$out" in *nightly*hub*team/docs*) ok "SALA_UNIT_PROJECT_MAP maps the project in list" ;; *) bad "project map list: $out" ;; esac
out=$(SALA_UNIT_PROJECT_MAP="projects/other=team/x projects/example=team/docs" $S job list 2>&1)
case "$out" in *nightly*team/docs*) ok "a map with several pairs: the one that matches applies" ;; *) bad "project map pairs: $out" ;; esac
for m in "" "   " "projects/example" "projects/example=" "=team/docs" "bogus=" "projects/other=team/x" "x==y"; do
    out=$(SALA_UNIT_PROJECT_MAP="$m" $S job list 2>&1); rc=$?
    case "$out" in *nightly*projects/example*) [ "$rc" = 0 ] && ok "map '$m': no mapping, no error" || bad "map '$m': exit $rc" ;; *) bad "map '$m': $out" ;; esac
done
printf 'SALA_UNIT_PROJECT_MAP="projects/example=team/cfg"\n' > "$T/map.cfg"
out=$(SALA_CONFIG=$T/map.cfg $S job list 2>&1)
case "$out" in *nightly*team/cfg*) ok "SALA_UNIT_PROJECT_MAP read from the sala config line" ;; *) bad "project map from config: $out" ;; esac
out=$(SALA_UNIT_PROJECT_MAP="projects/example=team/docs" $S job check 2>&1)
case "$out" in *"no-project"*) bad "a mapped project is flagged no-project: $out" ;; *) ok "a mapped project is not a no-project gap" ;; esac

# ---- X-Runs-With=: add --runs-with, list, list --unplaced, set-runs-with ---------------------------------------------------------------
out=$($S job add placed1 "${ADD[@]}" --runs-with servers 2>&1); rc=$?
PSVC=$T/hub/units/placed1/systemd/placed1.service
[ "$rc" = 0 ] && [ "$(grep -c '^X-Runs-With=servers$' "$PSVC")" = 1 ] && [ "$(sed -n '1,/^\[Service\]/p' "$PSVC" | grep -c '^X-Runs-With=')" = 1 ] && [ "$(sed -n 5p "$PSVC")" = 'X-Runs-With=servers' ] \
    && case "$out" in *unplaced*) false;; *) true;; esac && ok "add --runs-with servers: one X-Runs-With= line in [Unit], right after X-Project=, and no unplaced note" || bad "add --runs-with (exit $rc): $out / $(cat "$PSVC")"
out=$($S job add placed2 "${ADD[@]}" --runs-with SESSIONS 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'X-Runs-With=sessions' "$T/hub/units/placed2/systemd/placed2.service" && ok "add --runs-with takes capitals and writes the value in lower case" || bad "add --runs-with SESSIONS (exit $rc): $out"
refused "an invalid --runs-with" 2 "--runs-with 'elsewhere' is none of: servers, sessions, home" jr1 "${ADD[@]}" --runs-with elsewhere
refused "an empty --runs-with" 2 "--runs-with '' is none of: servers, sessions, home" jr1 "${ADD[@]}" --runs-with ""
refused "the usage line names --runs-with" 2 "--runs-with servers | sessions | home" jr1 "${ADD[@]}" --runs-with nope
out=$($S job list 2>&1)
case "$out" in "NAME "*"PROJECT "*" RUNS WITH  IN GIT  SCOPE"*) ok "list: a RUNS WITH column between PROJECT and IN GIT" ;; *) bad "list header: $out" ;; esac
printf '%s\n' "$out" | grep -Eq '^placed1 .*projects/example +servers +yes +user +on$' && printf '%s\n' "$out" | grep -Eq '^placed2 .*projects/example +sessions +yes +user +on$' \
    && printf '%s\n' "$out" | grep -Eq '^nightly .*projects/example +unplaced +yes +user +on$' && ok "list: the placement of each job, and unplaced for one with none" || bad "list rows: $out"
out=$($S job list --unplaced 2>&1); rc=$?
[ "$rc" = 0 ] && printf '%s\n' "$out" | grep -q '^NAME ' && printf '%s\n' "$out" | grep -q '^nightly ' && printf '%s\n' "$out" | grep -q '^pyjob ' && ! printf '%s\n' "$out" | grep -Eq '^placed[12] ' \
    && ok "list --unplaced: only the jobs with no placement (and the header)" || bad "list --unplaced (exit $rc): $out"
out=$($S job list --bogus 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"unknown argument --bogus"*"usage: sala job list [--unplaced]"*) true;; *) false;; esac && ok "list refuses an unknown argument and prints its usage" || bad "list --bogus (exit $rc): $out"
# a value in the file that is none of the three reads as unplaced
PYS_SVC=$T/hub/units/pyjob/systemd/pyjob.service
sed -i 's|^X-Project=.*|&\nX-Runs-With=bogus|' "$PYS_SVC"
out=$($S job list --unplaced 2>&1)
printf '%s\n' "$out" | grep -Eq '^pyjob .*unplaced' && ok "a file with X-Runs-With=bogus is listed as unplaced" || bad "bogus placement: $out"
# set-runs-with: inserted after X-Project=, the daemon reloaded, the commit steps printed
cp "$SVC" "$T/nightly.service.orig"; : > "$T/ctl.log"
out=$($S job set-runs-with nightly sessions 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(sed -n '4,6p' "$SVC")" = $'X-Project=projects/example\nX-Runs-With=sessions\nX-Model-Note=no model' ] && [ "$(grep -c '^X-Runs-With=' "$SVC")" = 1 ] && grep -qx -- '--user daemon-reload' "$T/ctl.log" \
    && case "$out" in *"set X-Runs-With=sessions in "*"git -C $T/hub add -- units/nightly/systemd/nightly.service"*"nightly: X-Runs-With=sessions (sala job set-runs-with)"*) true;; *) false;; esac \
    && [ -z "$(diff <(grep -v '^X-Runs-With=' "$SVC") "$T/nightly.service.orig")" ] && ok "set-runs-with: X-Runs-With= added right after X-Project=, the rest untouched, daemon-reload, the git steps printed" || bad "set-runs-with (exit $rc): $out; $(cat "$SVC")"
$S job list 2>&1 | grep -Eq '^nightly .*projects/example +sessions +yes' && ok "list shows the placement set-runs-with wrote" || bad "list after set-runs-with"
out=$($S job set-runs-with nightly sessions 2>&1); rc=$?
[ "$rc" = 0 ] && case "$out" in *"already has X-Runs-With=sessions"*) true;; *) false;; esac && ok "set-runs-with twice with the same value: nothing to do" || bad "set-runs-with again (exit $rc): $out"
out=$($S job set-runs-with nightly home 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(grep -c '^X-Runs-With=' "$SVC")" = 1 ] && grep -qx 'X-Runs-With=home' "$SVC" && ok "set-runs-with with another value replaces the line (still one)" || bad "set-runs-with replace (exit $rc): $out; $(cat "$SVC")"
out=$($S job set-runs-with nightly servers --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'X-Runs-With=servers' "$SVC" && case "$out" in *"git -C"*) false;; *"set X-Runs-With=servers in "*) true;; *) false;; esac && ok "set-runs-with --quiet: changes the file, prints no git steps" || bad "set-runs-with --quiet (exit $rc): $out"
cp "$SVC" "$T/nightly.service.keep"
out=$($S job set-runs-with nightly elsewhere 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"placement 'elsewhere' is none of: servers, sessions, home"*"usage: sala job set-runs-with NAME PLACEMENT"*) true;; *) false;; esac && cmp -s "$SVC" "$T/nightly.service.keep" && ok "set-runs-with refuses an invalid placement, prints the usage, writes nothing" || bad "set-runs-with invalid (exit $rc): $out"
out=$($S job set-runs-with nightly 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"give the job's name and its placement"*) true;; *) false;; esac && ok "set-runs-with with no placement is refused" || bad "set-runs-with one argument (exit $rc): $out"
out=$($S job set-runs-with nothere home 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"no job 'nothere'"*) true;; *) false;; esac && ok "set-runs-with refuses a job that does not exist" || bad "set-runs-with unknown job (exit $rc): $out"
$S job set-runs-with pyjob home --quiet > /dev/null 2>&1
$S job set-runs-with nightly home --quiet > /dev/null 2>&1
out=$($S job list --unplaced 2>&1)
[ "$(printf '%s\n' "$out" | wc -l)" = 1 ] && case "$out" in "NAME "*) true;; *) false;; esac && [ "$(grep -c '^X-Runs-With=' "$PYS_SVC")" = 1 ] && ok "set-runs-with replaces a bogus value; once every job is placed, list --unplaced prints only the header" || bad "all placed: $out"

# ---- add: system scope (prints, calls nothing) --------------------------------------------------------------------------------------
: > "$T/ctl.log"
out=$($S job add sysjob "${ADD[@]}" --scope system 2>&1)
[ -f "$T/hub/units/systemd-system/sysjob.service" ] && [ -f "$T/hub/units/systemd-system/sysjob.timer" ] && [ ! -e "$T/s/sysjob.timer" ] && [ ! -s "$T/ctl.log" ] \
    && case "$out" in *"sudo install -m 0644"*"enable --now sysjob.timer"*) true;; *) false;; esac && ok "system scope: files in the repo's system folder, the root command printed, no systemctl call, nothing in /etc" || bad "system scope: $out"
refused "system scope in a repo with none" 1 "no system-scope unit folder" j9 --project projects/example --repo sal --checkout "$T/sal-wt" --script "$T/sal/bin/tool.sh" --schedule daily --description d --lane none --scope system

# ---- add: a pr repo from a worktree, then relink ------------------------------------------------------------------------------------
out=$($S job add saljob --repo sal --checkout "$T/sal-wt" --script "$T/sal/bin/tool.sh" --schedule daily --description 'sal thing' --lane subscription-1 --project projects/demo 2>&1); rc=$?
[ "$rc" = 0 ] && [ -f "$T/sal-wt/systemd/saljob.service" ] && [ ! -e "$T/sal/systemd/saljob.service" ] && ok "pr repo: the files go into the worktree, never the production checkout" || bad "pr add (exit $rc): $out"
case "$out" in *"git -C $T/sal-wt push -u origin HEAD"*"gh pr create"*"sal note for saljob: relink"*) ok "prints the branch + pull request steps and the repo's note" ;; *) bad "pr steps: $out" ;; esac
out=$($S job relink saljob 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"not in the production checkout"*) true;; *) false;; esac && ok "relink refuses before the release deployed the files" || bad "relink early (exit $rc): $out"
mkdir -p "$T/sal/systemd"; cp "$T/sal-wt/systemd/saljob.service" "$T/sal-wt/systemd/saljob.timer" "$T/sal/systemd/"
# the links `systemctl enable` makes (*.wants/, *.requires/) name the worktree file too: relink moves them with the unit
mkdir -p "$T/u/timers.target.wants" "$T/u/other.target.requires"
WANTS="$T/u/timers.target.wants/saljob.timer" REQS="$T/u/other.target.requires/saljob.service"
ln -s "$T/sal-wt/systemd/saljob.timer" "$WANTS"; ln -s "$T/sal-wt/systemd/saljob.service" "$REQS"
# links that only share the unit's name are not ours to move
OTHER="$T/u/other.timer" HAND="$T/u/timers.target.wants/saljob.service" MASK="$T/u/other.target.requires/saljob.timer"
ln -s "$T/elsewhere/saljob.timer" "$OTHER"; ln -s "$T/elsewhere/mine.service" "$HAND"; ln -s /dev/null "$MASK"
: > "$T/ctl.log"
out=$($S job relink saljob 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(readlink "$WANTS")" = "$T/sal/systemd/saljob.timer" ] && [ "$(readlink "$REQS")" = "$T/sal/systemd/saljob.service" ] && ! grep -q disable "$T/ctl.log" && ok "relink repoints the .wants and .requires links too, without disable" || bad "relink wants (exit $rc): $out"
[ "$rc" = 0 ] && [ "$(readlink "$T/u/saljob.timer")" = "$T/sal/systemd/saljob.timer" ] && [ "$(readlink "$T/u/saljob.service")" = "$T/sal/systemd/saljob.service" ] && grep -qx -- '--user daemon-reload' "$T/ctl.log" && ok "relink points the links at the production checkout and reloads" || bad "relink (exit $rc): $out"
[ "$(readlink "$OTHER")" = "$T/elsewhere/saljob.timer" ] && ok "relink leaves another unit's link alone" || bad "relink moved another unit's link: $(readlink "$OTHER")"
[ "$(readlink "$HAND")" = "$T/elsewhere/mine.service" ] && ok "relink leaves a hand-made .wants link alone" || bad "relink moved a hand-made .wants link: $(readlink "$HAND")"
[ "$(readlink "$MASK")" = /dev/null ] && ok "relink leaves a masked .wants entry alone" || bad "relink unmasked a .wants entry: $(readlink "$MASK")"
# the worktree is gone by now in real life: a dangling link into it is still repaired
ln -sfn "$T/removed-wt/systemd/saljob.timer" "$WANTS"; : > "$T/ctl.log"
out=$($S job relink saljob 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(readlink "$WANTS")" = "$T/sal/systemd/saljob.timer" ] && grep -qx -- '--user daemon-reload' "$T/ctl.log" && ok "relink again repairs a .wants link left behind while the unit links are already in production" || bad "relink stale wants (exit $rc): $out"
rm "$WANTS" "$REQS" "$OTHER" "$HAND" "$MASK"; rmdir "$T/u/timers.target.wants" "$T/u/other.target.requires"

# ---- remove -----------------------------------------------------------------------------------------------------------------------------
out=$($S job remove saljob 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"--checkout"*) true;; *) false;; esac && [ -L "$T/u/saljob.timer" ] && ok "remove of a pr repo's job needs the worktree (and touched nothing)" || bad "remove without worktree (exit $rc): $out"
out=$($S job remove saljob --checkout "$T/sal" 2>&1); rc=$?
[ "$rc" = 2 ] && [ -L "$T/u/saljob.timer" ] && ok "remove refuses the production checkout" || bad "remove on production (exit $rc): $out"
: > "$T/ctl.log"
out=$($S job remove saljob --checkout "$T/sal-wt" 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$T/u/saljob.timer" ] && [ ! -L "$T/u/saljob.service" ] && [ ! -e "$T/sal-wt/systemd/saljob.timer" ] && [ -f "$T/sal/systemd/saljob.timer" ] && grep -qx -- '--user disable saljob.timer' "$T/ctl.log" \
    && case "$out" in *"git -C $T/sal-wt add -- systemd/saljob.service systemd/saljob.timer"*"gh pr create"*) true;; *) false;; esac && ok "remove: disabled, unlinked, deleted from the worktree only, the commit steps printed" || bad "remove (exit $rc): $out"
out=$($S job remove nightly 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$T/u/nightly.timer" ] && [ ! -e "$SVC" ] && [ ! -e "$TMR" ] && case "$out" in *"git -C $T/hub add -- units/nightly/systemd/nightly.service"*"pull --rebase --autostash"*) true;; *) false;; esac && ok "remove of a main repo's job" || bad "remove nightly (exit $rc): $out"
out=$($S job remove nothere 2>&1); rc=$?
[ "$rc" = 1 ] && ok "remove of an unknown job refused" || bad "remove nothere (exit $rc): $out"
# a real `systemctl disable` removes the link of a linked unit file by itself: remove must not die on the missing link, must still delete
# the repo copies and print the git steps, and must reset-failed afterwards
$S job add unlinker "${ADD[@]}" > /dev/null 2>&1
UNL=$T/hub/units/unlinker/systemd
printf '#!/bin/sh\necho "$*" >> "%s/ctl.log"\n[ "$2" = disable ] && rm -f "%s/u/$3"\nexit 0\n' "$T" "$T" > "$T/bin/systemctl-disable-unlinks"
chmod +x "$T/bin/systemctl-disable-unlinks"
: > "$T/ctl.log"
out=$(SALA_JOB_SYSTEMCTL=$T/bin/systemctl-disable-unlinks $S job remove unlinker 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -L "$T/u/unlinker.timer" ] && [ ! -L "$T/u/unlinker.service" ] && [ ! -e "$UNL/unlinker.timer" ] && [ ! -e "$UNL/unlinker.service" ] \
    && grep -qx -- '--user reset-failed unlinker.timer unlinker.service' "$T/ctl.log" \
    && case "$out" in *"unlinked "*"unlinker.service"*"unlinker.timer was already removed by systemctl disable"*"git -C $T/hub add -- units/unlinker/systemd/unlinker.service"*) true;; *) false;; esac \
    && ok "remove survives a disable that already removed the link, deletes the repo copies, runs reset-failed" || bad "remove after a disable that unlinks (exit $rc): $out; ctl: $(cat "$T/ctl.log")"
$S job remove pyjob > /dev/null 2>&1; rm -rf "$T/hub/units"; rm -f "$T/u"/* "$T/s"/*

# ---- add --existing / --off: the repo already holds the unit files; a timer left off ------------------------------------------------
argv_of() { grep -P "^post\tjob\t$1\t$2(\t|$)" "$T/client.log" | tr '\t' '|'; }
export SALA_JOB_RECORD=on   # tests/lib.sh turns records off; these cases read the record calls
EX=$T/hub/units/moved/systemd; mkdir -p "$EX"
printf '[Unit]\nDescription=moved job\nX-Model-Lane=none\nX-Project=projects/example\n\n[Service]\nType=oneshot\nExecStart=%s\n' "$T/hub/scripts/job.sh" > "$EX/moved.service"
printf '[Timer]\nOnCalendar=daily\n\n[Install]\nWantedBy=timers.target\n' > "$EX/moved.timer"
before=$(cat "$EX/moved.service" "$EX/moved.timer"); ln -s "$EX/moved.timer" "$T/u/moved.timer"
refused "a taken name whose units the repo holds names --existing" 1 "\`--existing\` installs them" moved "${ADD[@]}" --class server
refused "--existing with a flag the unit files answer" 2 "leave --lane out" moved --repo hub --existing --lane none
refused "--existing with no unit files" 1 "nothere.service is not there" nothere --repo hub --existing
refused "--off for a system job" 2 "for user-scope jobs" sysoff "${ADD[@]}" --scope system --off
ln -s "$T/hub/scripts/job.sh" "$T/u/moved.service"
refused "--existing over a link to something else" 1 "is not a link to" moved --repo hub --existing
rm "$T/u/moved.service"; : > "$T/ctl.log"; : > "$T/client.log"
printf 'moved\telsewhere\n' >> "$T/job.records"
out=$($S job add moved --repo hub --existing --off 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(readlink "$T/u/moved.service")" = "$EX/moved.service" ] && [ "$(cat "$EX/moved.service" "$EX/moved.timer")" = "$before" ] && ok "add --existing: links what is missing and rewrites no unit file" || bad "add --existing (exit $rc): $out"
[ "$(cat "$T/ctl.log")" = "--user daemon-reload
--user enable moved.timer
--user stop moved.timer" ] && [ -f "$SALA_STATE_DIR/job-off/moved" ] && [ -f "$T/u/moved.timer.d/sala-job-off.conf" ] && ok "add --off: enabled, never started, held off as \`job off\` does" || bad "add --off: $(cat "$T/ctl.log"); $out"
[ "$(argv_of put moved)" = "post|job|put|moved|--machine|$(hostname -s)|--archived|no" ] && ok "add --existing without --class only adds this machine to the record" || bad "existing record: $(argv_of put moved)"
: > "$T/ctl.log"; out=$($S job add moved --repo hub --existing 2>&1); rc=$?
[ "$rc" = 0 ] && ! grep -q -e '--now' -e ' start ' "$T/ctl.log" && case "$out" in *"left it off"*) true;; *) false;; esac && ok "add --existing again: a job switched off here stays off" || bad "existing while off (exit $rc): $out; $(cat "$T/ctl.log")"
: > "$T/ctl.log"; $S job on moved >/dev/null 2>&1 && grep -qx -- '--user start moved.timer' "$T/ctl.log" && [ ! -e "$SALA_STATE_DIR/job-off/moved" ] && ok "job on starts a job added with --off" || bad "job on after --off: $(cat "$T/ctl.log")"
: > "$T/ctl.log"; : > "$T/client.log"; out=$($S job add moved --repo hub --existing --class server 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx -- '--user enable --now moved.timer' "$T/ctl.log" && case "$(argv_of put moved)" in *"|--trigger|repeating|--description|moved job|--lane|none|--project|projects/example|"*"|--script|$T/hub/scripts/job.sh|--scope|user|--schedule|OnCalendar=daily|--class|server|--archived|no") true;; *) false;; esac \
    && ok "add --existing --class: enable --now, and the record is read from the unit files" || bad "existing with class (exit $rc): $(argv_of put moved); $out"
out=$($S job add offnew "${ADD[@]}" --class server --off 2>&1); rc=$?
[ "$rc" = 0 ] && [ -f "$SALA_STATE_DIR/job-off/offnew" ] && ! grep -q -- '--now offnew' "$T/ctl.log" && case "$out" in *"left it off"*"to commit"*) true;; *) false;; esac && ok "add --off on a new job: written, enabled, left off" || bad "new --off (exit $rc): $out"
$S job on offnew >/dev/null 2>&1   # leaves no drop-in folder in the user unit folder
export SALA_JOB_RECORD=off

# ---- the job's record on the board server: add writes it, remove takes it away ------------------------------------------------------
HOSTN=$(python3 -c 'import socket; print(socket.gethostname().split(".")[0].lower())')
: > "$T/client.log"
out=$($S job add quiet "${ADD[@]}" --class server 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$(argv_of put quiet)$(argv_of remove quiet)" ] && $S job remove quiet >/dev/null 2>&1 && [ ! -s "$T/client.log" ] \
    && ok "tests/lib.sh turns the record off: a suite's add and remove call no client" || bad "the record was written with SALA_JOB_RECORD=off (exit $rc): $(cat "$T/client.log")"
export SALA_JOB_RECORD=on

out=$(STACKSHOT_CLIENT_PASS=test-pass $S job add rec "${ADD[@]}" --schedule OnBootSec=5min --args 'merge --all' --class user --job-board example-board --runs-as example-agent 2>&1); rc=$?
want="post|job|put|rec|--trigger|repeating|--description|nightly thing|--lane|none|--project|projects/example|--schedule|OnCalendar=*-*-* 03:30:00 UTC|--schedule|OnBootSec=5min|--repo|$T/hub|--script|$T/hub/scripts/job.sh|--args|merge --all|--scope|user|--class|user|--job-board|example-board|--runs-as|example-agent|--archived|no"
[ "$rc" = 0 ] && [ "$(argv_of put rec)" = "$want" ] && case "$out" in *"enabled and started rec.timer"*"job record: recorded rec: class user"*) true;; *) false;; esac \
    && ok "add writes the job's record with what it knows, after the unit is made" || bad "add record (exit $rc): got '$(argv_of put rec)' / $out"
[ "$(tail -n 1 "$T/job.pass")" = none ] && ok "the record is written with the machine's token: a session's pass is not handed on" || bad "the pass reached the client"

: > "$T/client.log"
out=$($S job remove rec 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(argv_of remove rec)" = "post|job|remove|rec|--machine|$HOSTN
post|job|remove|rec" ] && [ -z "$(grep -P '^rec\t' "$T/job.records")" ] && case "$out" in *"job record: removed rec"*) true;; *) false;; esac \
    && ok "remove takes this machine's row, and the record itself where this is its only machine" || bad "remove record (exit $rc): got '$(argv_of remove rec)' / $out"

printf 'two\telsewhere\ntwo\there\n' >> "$T/job.records"; $S job add two "${ADD[@]}" --class server >/dev/null 2>&1; : > "$T/client.log"
out=$($S job remove two 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(argv_of remove two)" = "post|job|remove|two|--machine|$HOSTN" ] && [ "$(grep -P '^two\t' "$T/job.records")" = "$(printf 'two\telsewhere')" ] \
    && ok "remove leaves the record of a job that another machine also runs" || bad "remove shared record (exit $rc): '$(argv_of remove two)' / $out"

: > "$T/job.fail"
out=$($S job add bare "${ADD[@]}" --class server 2>&1); rc=$?
rm -f "$T/job.fail"
[ "$rc" = 0 ] && [ -L "$T/u/bare.timer" ] && case "$out" in *"the job's record was not written: stackshot: job not recorded [0] refused (test)"*"python3 $T/bin/client post job put bare --trigger repeating"*"to commit"*) true;; *) false;; esac \
    && ok "a refused write leaves the job in place, exit 0, and says why and how to write it later" || bad "refused record (exit $rc): $out"
: > "$T/job.fail"
out=$($S job add down "${ADD[@]}" --class server 2>&1); rc=$?
[ "$rc" = 0 ] && [ -L "$T/u/down.timer" ] && case "$out" in *"was not written"*"python3 $T/bin/client post job put down "*"--class server"*) true;; *) false;; esac \
    && ok "a server that does not take the write leaves the unit and prints the command" || bad "failed write (exit $rc): $out"
out=$($S job remove down 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$T/u/down.timer" ] && case "$out" in *"was not removed"*"python3 $T/bin/client post job remove down --machine $HOSTN"*"git -C $T/hub add"*) true;; *) false;; esac \
    && ok "a failed removal still removes the job, exit 0, and prints the command" || bad "failed removal (exit $rc): $out"
rm -f "$T/job.fail"

: > "$T/client.log"
out=$($S job add rsys "${ADD[@]}" --scope system --class server 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/client.log" ] && case "$out" in *"not written either"*"python3 $T/bin/client post job put rsys "*"--scope system --class server"*) true;; *) false;; esac \
    && ok "--scope system writes no record and prints the command" || bad "system add (exit $rc): $out"
cp "$T/hub/units/systemd-system/rsys.service" "$T/hub/units/systemd-system/rsys.timer" "$T/s/"
out=$($S job remove rsys 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/client.log" ] && case "$out" in *"record on the board server is kept"*"python3 $T/bin/client post job remove rsys --machine $HOSTN"*) true;; *) false;; esac \
    && ok "remove of a system job writes nothing and prints the command" || bad "system remove (exit $rc): $out"
out=$($S job add typo "${ADD[@]}" --class admin 2>&1); rc=$?
[ "$rc" = 2 ] && [ ! -e "$T/u/typo.timer" ] && case "$out" in *"--class 'admin' is none of: user, operations, server"*) true;; *) false;; esac && ok "a class that is none of the three is refused before anything is written" || bad "bad class (exit $rc): $out"
# ---- what the record needs is asked before anything is written; sign-ins and the trigger go in it --------------------------------------
: > "$T/client.log"
refused "no --class where records are written" 2 "--class is required" r1 "${ADD[@]}"
refused "a user job without a board" 2 "a job of class user needs --job-board" r1 "${ADD[@]}" --class user --runs-as example-agent
refused "a user job without an agent" 2 "a job of class user needs --runs-as" r1 "${ADD[@]}" --class user --job-board example-board
refused "an operations job without a board" 2 "a job of class operations needs --job-board" r1 "${ADD[@]}" --class operations
refused "a trigger that is none of the three" 2 "--trigger 'sometimes' is none of" r1 "${ADD[@]}" --class server --trigger sometimes
out=$($S job add r1 "${ADD[@]}" --class server --sign-in NOT-A-NAME 2>&1); rc=$?
[ "$rc" = 2 ] && [ ! -e "$T/u/r1.timer" ] && case "$out" in *NOT-A-NAME*) false;; *"--sign-in takes the NAME"*) true;; *) false;; esac && ok "a sign-in that is no name is refused and not repeated" || bad "bad sign-in (exit $rc): $out"
[ ! -s "$T/client.log" ] && ok "no refusal calls the client" || bad "a refused add called the client: $(cat "$T/client.log")"
$S job add cond "${ADD[@]}" --class server --trigger on-demand --sign-in mail --sign-in chat >/dev/null 2>&1
case "$(argv_of put cond)" in "post|job|put|cond|--trigger|on-demand|"*"|--sign-in|mail|--sign-in|chat|--archived|no") ok "the record takes the trigger and each sign-in name";; *) bad "trigger/sign-in: $(argv_of put cond)";; esac
$S job remove cond >/dev/null 2>&1

# ---- a one-off: archived after a run that succeeds, listed after one that does not ----------------------------------------------------
printf '#!/bin/sh\necho done\n' > "$T/hub/scripts/fine.sh"; printf '#!/bin/sh\nexit 3\n' > "$T/hub/scripts/fails.sh"
printf '#!/bin/sh\necho "sala-run-skipped: nothing to do"\n' > "$T/hub/scripts/skips.sh"; chmod +x "$T/hub/scripts/"{fine,fails,skips}.sh
# the unit's run, as systemd would make it: the wrapper in this tree, on the unit's name, around the script
runjob() { python3 -I -S "$LIB_JOBRUN_PY" run "$1.service" -- "$T/hub/scripts/$2.sh" 2>&1; }
for j in fine fails skips; do $S job add "once$j" "${ADD[@]}" --script "$T/hub/scripts/$j.sh" --class server --trigger one-off >/dev/null 2>&1; done
grep -qx 'X-Job-Trigger=one-off' "$T/u/oncefine.service" && ok "a one-off's unit says it is one" || bad "unit: $(cat "$T/u/oncefine.service")"
: > "$T/client.log"; : > "$T/ctl.log"
runjob oncefails fails >/dev/null; rc=$?; runjob onceskips skips >/dev/null
[ "$rc" = 3 ] && [ ! -s "$T/client.log" ] && [ ! -e "$T/state/salamander/job-off/oncefails" ] && case "$($S job list 2>&1)" in *oncefails*) true;; *) false;; esac \
    && ok "a failed or skipped one-off stays on and listed, its record untouched" || bad "failed one-off (exit $rc): $(cat "$T/client.log")"
out=$(runjob oncefine fine); rc=$?
[ "$rc" = 0 ] && [ "$(argv_of put oncefine)" = "post|job|put|oncefine|--archived|yes" ] && [ -e "$T/state/salamander/job-off/oncefine" ] && grep -qx -- '--user stop oncefine.timer' "$T/ctl.log" \
    && ok "a successful one-off: its timer is switched off and its record archived" || bad "one-off (exit $rc): '$(argv_of put oncefine)'; $out; $(cat "$T/ctl.log")"
: > "$T/client.log"; : > "$T/ctl.log"
out=$($S job remove oncefine 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$(argv_of remove oncefine)" ] && [ "$(argv_of put oncefine)" = "post|job|put|oncefine|--archived|yes" ] && [ ! -e "$T/state/salamander/job-done/oncefine" ] \
    && ok "removing a finished one-off keeps its record, archived" || bad "remove finished one-off (exit $rc): $(cat "$T/client.log") / $out"
[ "$(grep -E '^--user (stop|clean|disable)' "$T/ctl.log")" = "$(printf -- '--user stop oncefine.timer\n--user clean --what=state oncefine.timer\n--user disable oncefine.timer')" ] \
    && ok "remove clears the timer's stamp with systemctl clean, before the unit is disabled" || bad "clean order: $(cat "$T/ctl.log")"
$S job add oncelate "${ADD[@]}" --script "$T/hub/scripts/fine.sh" --class server --trigger one-off >/dev/null 2>&1
: > "$T/job.fail"
out=$(runjob oncelate fine); rc=$?
rm -f "$T/job.fail"
[ "$rc" = 0 ] && case "$out" in *"was not archived"*"post job put oncelate --archived yes"*) true;; *) false;; esac \
    && ok "an archive the server refuses leaves the run successful and prints the command" || bad "refused archive (exit $rc): $out"
$S job add oncestuck "${ADD[@]}" --script "$T/hub/scripts/fine.sh" --class server --trigger one-off >/dev/null 2>&1
printf '#!/bin/sh\n[ "$2" = stop ] && exit 1\nexit 0\n' > "$T/bin/systemctl-stop-fails"; chmod +x "$T/bin/systemctl-stop-fails"
: > "$T/client.log"
out=$(SALA_JOB_SYSTEMCTL=$T/bin/systemctl-stop-fails $S job archive oncestuck 2>&1); rc=$?
[ "$rc" = 1 ] && [ ! -s "$T/client.log" ] && [ ! -e "$SALA_STATE_DIR/job-done/oncestuck" ] && case "$out" in *"could not stop oncestuck.timer"*) true;; *) false;; esac \
    && ok "a one-off whose timer cannot be switched off is not archived, exit 1" || bad "archive with a failing stop (exit $rc): $out; $(cat "$T/client.log")"
for j in oncefails onceskips oncelate oncestuck; do $S job remove "$j" >/dev/null 2>&1; done
rm -f "$SALA_STATE_DIR/job-switch.log"   # the switch tests below count their own lines

# the job commands' own sign-in: a client config under the (temporary) HOME
JC=$HOME/.config/stackshot/jobs/stackshot.toml
mkdir -p "$(dirname "$JC")"; : > "$JC"
: > "$T/job.config"; : > "$T/job.pass"
out=$(STACKSHOT_CLIENT_PASS=test-pass $S job add signed "${ADD[@]}" --class server 2>&1); rc=$?
$S job remove signed >/dev/null 2>&1; rc2=$?
[ "$rc$rc2" = 00 ] && [ "$(sort -u "$T/job.config")" = "$JC" ] && [ "$(wc -l < "$T/job.config")" -ge 2 ] && [ "$(sort -u "$T/job.pass")" = none ] \
    && ok "with a job sign-in, add and remove call the client with its config, and no session pass" || bad "job sign-in (exit $rc/$rc2): $(tr '\n' ' ' < "$T/job.config")"
: > "$T/job.fail"
out=$($S job add late "${ADD[@]}" --class server 2>&1)
case "$out" in *"env STACKSHOT_CONFIG=$JC python3 $T/bin/client post job put late "*) true;; *) false;; esac \
    && ok "the command printed after a failed write names the job sign-in's config" || bad "later command with a job sign-in: $out"
rm -f "$T/job.fail"; $S job remove late >/dev/null 2>&1
: > "$T/client.items"; : > "$T/other.config"
printf '[Unit]\nDescription=d\n[Service]\nType=oneshot\nExecStart=%s\n' "$T/hub/scripts/job.sh" > "$T/u/nolane.service"
printf '[Timer]\nOnCalendar=daily\n' > "$T/u/nolane.timer"
env -u STACKSHOT_CONFIG $S job check --post >/dev/null 2>&1
[ "$(sort -u "$T/other.config")" = - ] && ok "another client call (job-gap) does not get the job sign-in's config" || bad "job config outside add and remove: $(cat "$T/other.config")"
rm -f "$JC" "$T/client.items" "$T/state/salamander/unit-gaps.tsv"; : > "$T/job.config"
env -u STACKSHOT_CONFIG $S job add plain "${ADD[@]}" --class server >/dev/null 2>&1
[ "$(cat "$T/job.config")" = - ] && ok "with no job sign-in the client call is as before" || bad "no sign-in: $(cat "$T/job.config")"
$S job remove plain >/dev/null 2>&1
export SALA_JOB_RECORD=off
for j in bare; do $S job remove "$j" >/dev/null 2>&1; done
rm -rf "$T/hub/units"; rm -f "$T/u"/* "$T/s"/* "$T/client.log" "$T/job.records" "$T/job.pass"

# ---- check: the gaps ---------------------------------------------------------------------------------------------------------------
unit() {  # <dir> <name> <service [Unit] extra lines…>: a service + timer pair as regular files; the script is $SCRIPT; X-Project=projects/example unless NOPROJ=1
    local d=$1 n=$2; shift 2
    { echo '[Unit]'; for l in "$@"; do echo "$l"; done; [ "${NOPROJ:-}" = 1 ] || echo 'X-Project=projects/example'; printf '[Service]\nType=oneshot\nExecStart=%s\n' "$SCRIPT"; } > "$d/$n.service"
    printf '[Unit]\nDescription=t\n[Timer]\nOnCalendar=daily\n[Install]\nWantedBy=timers.target\n' > "$d/$n.timer"
}
SCRIPT=$T/sal/bin/tool.sh; unit "$T/u" bad1 'Description=has no lane'                       # no lane, not in git; the script is salamander's
SCRIPT=$T/hub/scripts/job.sh
mkdir -p "$T/hub/units/bad2/systemd"; unit "$T/hub/units/bad2/systemd" bad2 'X-Model-Lane=none'  # in the repo, linked: only the missing Description=
ln -s "$T/hub/units/bad2/systemd/bad2.service" "$T/u/bad2.service"; ln -s "$T/hub/units/bad2/systemd/bad2.timer" "$T/u/bad2.timer"
unit "$T/u" bad3 'Description=bad lane' 'X-Model-Lane=llm'                                  # a lane that is none of the seven
mkdir -p "$T/hub/units/twin"; unit "$T/hub/units/twin" twin 'Description=twin' 'X-Model-Lane=none'; $G -C "$T/hub" add units/twin; $G -C "$T/hub" commit -q -m twin
cp "$T/hub/units/twin/twin.service" "$T/hub/units/twin/twin.timer" "$T/u/"                      # regular files, byte for byte a tracked file's: in git
mkdir -p "$T/hub/units/diff1"; unit "$T/hub/units/diff1" diff1 'Description=differs' 'X-Model-Lane=none'; $G -C "$T/hub" add units/diff1; $G -C "$T/hub" commit -q -m diff1
cp "$T/hub/units/diff1/diff1.service" "$T/hub/units/diff1/diff1.timer" "$T/u/"; echo '# edited by hand' >> "$T/u/diff1.service"   # a copy that differs from its git file
printf '# Rendered by install.sh from units/r.service.in — edit the template, not this file.\n[Unit]\nDescription=r\nX-Model-Lane=none\nX-Project=projects/example\n[Service]\nExecStart=%s\n' "$SCRIPT" > "$T/u/r.service"
printf '# Rendered by install.sh from units/r.timer.in — edit the template, not this file.\n[Unit]\nDescription=r\n[Timer]\nOnCalendar=daily\n' > "$T/u/r.timer"
cp "$T/ss/units/r.service.in" "$T/ss/units/r.timer.in"                                      # (the template stackshot renders from)
ln -s /usr/bin/true "$T/u/pkg.timer"; ln -s /usr/bin/true "$T/u/pkg.service"               # a package's unit: ignored whatever it holds
SCRIPT=$T/nowhere/x.sh; unit "$T/s" sysbad 'Description=system one'                         # the system folder is read too: no lane, not in git, owner = the * row
out=$($S job check 2>&1); rc=$?
want=$'bad1.timer\tno-lane\ttool-agent\nbad1.timer\tnot-git\ttool-agent\nbad2.timer\tno-description\tcfg-agent\ndiff1.timer\tgit-differs\tcfg-agent\nbad3.timer\tbad-lane\tcfg-agent\nbad3.timer\tnot-git\tcfg-agent\nsysbad.timer\tno-lane\tmisc-agent\nsysbad.timer\tnot-git\tmisc-agent'
got=$(printf '%s\n' "$out" | cut -f1-3 | sort)
[ "$rc" = 1 ] && [ "$got" = "$(printf '%s\n' "$want" | sort)" ] && ok "check: every gap found once, the owner builder from the script's repo, a package's unit and the tracked/rendered files left out; a copy that differs from its git file is git-differs" || bad "check (exit $rc):
$out
want:
$want"

# ---- check --post: one board item per timer and gap (client.py post job-gap open / clear) -------------------------------------------
# the log lines are the client's argv, TAB-joined: 1 post, 2 job-gap, 3 open|clear, 4 timer, 5 code, then for an open 6 --repo 7 <repo> 8 --detail 9 <text> 10 --sender 11 <label>,
# and 12 --project 13 <page> when the repo has a project page (a repo with none: eleven fields, no --project)
calls() { wc -l < "$T/client.log"; }
detail_of() {  # <timer> <code>: the --detail of the (last) open for that gap
    awk -F'\t' -v t="$1" -v c="$2" '$3 == "open" && $4 == t && $5 == c {d = $9} END {print d}' "$T/client.log"
}
repo_of() { awk -F'\t' -v t="$1" -v c="$2" '$3 == "open" && $4 == t && $5 == c {d = $7} END {print d}' "$T/client.log"; }
: > "$T/client.log"; rm -f "$T/client.items" "$T/client.fail" "$T/state/salamander/unit-gaps.tsv"
# the stub itself is as strict as the real client: a --repo=X form, an unknown repo or a 601-character detail is refused
"$T/bin/client" post job-gap open x.timer no-lane --repo=example-org/team-config > /dev/null 2>&1; r1=$?
"$T/bin/client" post job-gap open x.timer no-lane --repo some/where > /dev/null 2>&1; r2=$?
"$T/bin/client" post job-gap open x.timer no-lane --repo example-org/team-config --detail "$(printf 'x%.0s' $(seq 601))" > /dev/null 2>&1; r3=$?
"$T/bin/client" message cfg-agent - --sender sala-unit-gaps > /dev/null 2>&1 < /dev/null; r4=$?
[ "$r1$r2$r3$r4" = 1111 ] && [ ! -s "$T/client.items" ] && ok "the stub client refuses --repo=X, an unlisted repo, a 601-character detail and the old message call" || bad "stub strictness: $r1 $r2 $r3 $r4"
: > "$T/client.log"
out=$($S job check --post 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = 3 ] && ok "check --post: at most three opens in one pass (eight gaps)" || bad "first pass (exit $rc, $(calls) calls): $out"
[ "$(awk -F'\t' '$1 == "post" && $2 == "job-gap" && $3 == "open" && $6 == "--repo" && $8 == "--detail" && $10 == "--sender" && $11 == "sala-unit-gaps" && $12 == "--project" && $13 ~ /^projects\// && NF == 13' "$T/client.log" | wc -l)" = 3 ] \
    && ok "the call is: client.py post job-gap open <timer> <code> --repo <owner/name> --detail <text> --sender sala-unit-gaps --project <page> (two-argument options)" || bad "client calls: $(cat "$T/client.log")"
$S job check --post > /dev/null 2>&1; $S job check --post > /dev/null 2>&1
[ "$(calls)" = 8 ] && [ "$(cut -f1 "$T/state/salamander/unit-gaps.tsv" | sort -u | wc -l)" = 8 ] && [ "$(sort -u "$T/client.items" | wc -l)" = 8 ] && ok "the next passes open the other five and then nothing: deduped by timer + gap code" || bad "dedupe: $(calls) calls; state: $(cat "$T/state/salamander/unit-gaps.tsv")"
n=$(calls); $S job check --post > /dev/null 2>&1
[ "$(calls)" = "$n" ] && ok "a pass with nothing new makes no call (a repeat open never happens)" || bad "a repeat pass called the client: $(tail -2 "$T/client.log")"
# the state records the item id the client printed (the 4th column)
item=$(awk -F'\t' '$1 == "bad1.timer|no-lane" {print $4}' "$T/state/salamander/unit-gaps.tsv")
[ -n "$item" ] && [ "$item" = "$(awk -F'\t' '$1 == "bad1.timer|no-lane" {print $2}' "$T/client.items")" ] && ok "unit-gaps.tsv keeps the item id the open printed ($item)" || bad "item id: '$item'; state: $(cat "$T/state/salamander/unit-gaps.tsv")"
# the repo: the owner of the script's repo, GitHub owner/name from the table's last column; the * row (a script in no known repo) is team-config
[ "$(repo_of bad1.timer no-lane)" = example-org/salamander ] && [ "$(repo_of bad2.timer no-description)" = example-org/team-config ] && [ "$(repo_of diff1.timer git-differs)" = example-org/team-config ] \
    && ok "--repo is the GitHub owner/name of the script's repo (salamander -> example-org/salamander, team-config -> example-org/team-config)" || bad "repos: $(awk -F'\t' '{print $4, $5, $7}' "$T/client.log")"
[ "$(repo_of sysbad.timer no-lane)" = example-org/team-config ] && [ "$(repo_of sysbad.timer not-git)" = example-org/team-config ] && ok "a script in no known repo (the * row) goes in as example-org/team-config" || bad "* row: $(repo_of sysbad.timer no-lane)"
for r in $(awk -F'\t' '$3 == "open" {print $7}' "$T/client.log" | sort -u); do case "$r" in example-org/team-config|example-org/salamander|example-org/stackshot) ;; *) bad "an open named a repo stackshot does not list: $r";; esac; done
# --project is the repo's project page (the table's project column): it picks the board that holds the project; a clear never takes it
project_of() { awk -F'\t' -v t="$1" -v c="$2" '$3 == "open" && $4 == t && $5 == c {d = $13} END {print d}' "$T/client.log"; }
[ "$(project_of bad1.timer no-lane)" = projects/tool-a ] && [ "$(project_of bad2.timer no-description)" = projects/example ] && [ "$(project_of sysbad.timer no-lane)" = projects/example ] \
    && ok "--project is the project page of the script's repo (salamander -> projects/tool-a, team-config and the * row -> projects/example)" || bad "projects: $(awk -F'\t' '$3 == "open" {print $4, $5, $13}' "$T/client.log")"
# a repo with no project page (None or empty): the open is today's call, no --project (eleven fields); a clear has none either. Its own client log folder.
mkdir -p "$T/np"
JOBS_T=$T/np PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
g = {"unit": "np.timer", "scope": "user", "code": "no-lane", "text": "t", "repo": "*", "path": "/x/np.timer", "script": None, "github": "example-org/team-config"}
unitjob.board_open(dict(g, project=None)); unitjob.board_open(dict(g, project="")); unitjob.board_close("np.timer|no-lane")' "$LIB_UNITJOB_PY_DIR" > /dev/null 2>&1
[ "$(wc -l < "$T/np/client.log")" = 3 ] && [ "$(awk -F'\t' '$3 == "open" && NF == 11 && $6 == "--repo" && $10 == "--sender"' "$T/np/client.log" | wc -l)" = 2 ] && ! grep -q -e '--project' "$T/np/client.log" \
    && ok "a repo with no project page (None or empty): the open has no --project; a clear has none either" || bad "no-project calls: $(cat "$T/np/client.log")"
# every detail is one line of at most 600 characters, and says the gap and the fix
python3 -I -c 'import sys
rows = [l.rstrip("\n").split("\t") for l in open(sys.argv[1], encoding="utf-8")]
sys.exit(1 if any(len(r) != 13 or r[11] != "--project" or not (40 <= len(r[8]) <= 600 and "Fix: " in r[8]) for r in rows if r[2] == "open") else 0)' "$T/client.log" && ok "every --detail is one line of 40 to 600 characters with the fix in it" || bad "a detail out of shape: $(cat "$T/client.log")"
# the Fix text follows the scope: a system unit (/etc/systemd/system) gets root commands, a user unit the user-scope ones (unchanged)
sysmsg=$(detail_of sysbad.timer no-lane); usrmsg=$(detail_of diff1.timer git-differs)
sysdiff=$(PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
print(unitjob.gap_fix({"unit": "x.timer", "scope": "system", "code": "git-differs", "text": "t", "repo": "hub", "path": "/etc/systemd/system/x.timer", "script": None}))' "$LIB_UNITJOB_PY_DIR")
sysclean() { ! printf '%s\n' "$1" | grep -q -e '--user' && ! printf '%s\n' "$1" | grep -o '.\{5\}ln -sf' | grep -qv 'sudo ln -sf'; }   # no --user, no ln -sf without sudo before it
sysclean "$sysmsg" && sysclean "$sysdiff" && case "$sysmsg" in *'sudo systemctl daemon-reload'*'sudo install -m 0644 <the git file> /etc/systemd/system/'*) true;; *) false;; esac \
    && case "$sysdiff" in *'sudo systemctl link <the git file>'*'sudo ln -sf <the git file> <the unit file>'*'sudo systemctl daemon-reload'*) true;; *) false;; esac \
    && ok "a system-scope gap (no-lane, git-differs): root commands only (sudo systemctl link / ln -sf / install, sudo daemon-reload), no --user" || bad "system-scope text: $sysmsg
$sysdiff"
case "$usrmsg" in *'`ln -sf <the git file> <the unit file>`, then `systemctl --user daemon-reload`'*) ok "a user-scope git-differs gap keeps the user-scope text" ;; *) bad "user-scope text changed: $usrmsg" ;; esac
# a gap fixed: its item is closed, its record goes; a gap still open stays recorded and is not opened again
printf '[Unit]\nDescription=has a lane\nX-Model-Lane=none\nX-Project=projects/example\n[Service]\nExecStart=%s\n' "$T/sal/bin/tool.sh" > "$T/u/bad1.service"
n=$(calls); out=$($S job check --post 2>&1)
case "$out" in *"closed bad1.timer no-lane"*) true;; *) false;; esac && ! grep -q '^bad1.timer|no-lane' "$T/state/salamander/unit-gaps.tsv" && grep -q '^bad1.timer|not-git' "$T/state/salamander/unit-gaps.tsv" && [ "$(calls)" = $((n + 1)) ] \
    && [ "$(tail -1 "$T/client.log")" = $'post\tjob-gap\tclear\tbad1.timer\tno-lane\t--sender\tsala-unit-gaps' ] && ! grep -q '^bad1.timer|no-lane' "$T/client.items" \
    && ok "a fixed gap: client.py post job-gap clear <timer> <code> --sender sala-unit-gaps, the item closed, the record dropped; the others stay, nothing re-opened" || bad "fix pass: $out; last call: $(tail -1 "$T/client.log")"
printf '[Unit]\nDescription=again\nX-Project=projects/example\n[Service]\nExecStart=%s\n' "$T/sal/bin/tool.sh" > "$T/u/bad1.service"
n=$(calls); $S job check --post > /dev/null 2>&1
[ "$(calls)" = $((n + 1)) ] && tail -1 "$T/client.log" | grep -q $'^post\tjob-gap\topen\tbad1.timer\tno-lane\t' && grep -q '^bad1.timer|no-lane' "$T/state/salamander/unit-gaps.tsv" && ok "the gap coming back is opened again" || bad "a returning gap: $(tail -2 "$T/client.log")"
# a record of the message era (3 columns, no item id) is opened once as an item; one for a gap that is gone is cleared (the client says "no open item", exit 0) and dropped
awk -F'\t' -v OFS='\t' '$1 == "bad3.timer|bad-lane" {print $1, $2, $3; next} {print}' "$T/state/salamander/unit-gaps.tsv" > "$T/state/salamander/unit-gaps.new"; mv "$T/state/salamander/unit-gaps.new" "$T/state/salamander/unit-gaps.tsv"
printf 'gone.timer|no-lane\tcfg-agent\t1\n' >> "$T/state/salamander/unit-gaps.tsv"
n=$(calls); out=$($S job check --post 2>&1)
[ "$(calls)" = $((n + 2)) ] && [ "$(awk -F'\t' -v n="$n" 'NR > n && $3 == "open" && $4 == "bad3.timer" && $5 == "bad-lane"' "$T/client.log" | wc -l)" = 1 ] && [ "$(awk -F'\t' -v n="$n" 'NR > n && $3 == "clear" && $4 == "gone.timer"' "$T/client.log" | wc -l)" = 1 ] \
    && awk -F'\t' '$1 == "bad3.timer|bad-lane" && $4 != "" {f=1} END {exit !f}' "$T/state/salamander/unit-gaps.tsv" && ! grep -q '^gone.timer' "$T/state/salamander/unit-gaps.tsv" \
    && ok "a record from the message era: opened once as an item (now with its id); a gone one is cleared and dropped" || bad "legacy records: $out; $(tail -2 "$T/client.log")"
# an open that fails is not recorded and is tried at the next pass
rm -f "$T/state/salamander/unit-gaps.tsv" "$T/client.items"; : > "$T/client.log"; echo open > "$T/client.fail"
out=$($S job check --post 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/state/salamander/unit-gaps.tsv" ] && [ "$(calls)" = 1 ] && case "$out" in *"could not open"*"refused (test)"*) true;; *) false;; esac && ok "a failed open: exit 0, nothing recorded, one call only, said so with the client's reason" || bad "failed open (exit $rc, $(calls) calls): $out"
rm -f "$T/client.fail"; : > "$T/client.log"
$S job check --post > /dev/null 2>&1
[ "$(calls)" = 3 ] && [ "$(wc -l < "$T/state/salamander/unit-gaps.tsv")" = 3 ] && ok "and opened at the next pass" || bad "retry: $(calls) calls"
# a clear that fails keeps the record (and files nothing else that pass); it is tried at the next pass
printf '[Unit]\nDescription=has a lane\nX-Model-Lane=none\nX-Project=projects/example\n[Service]\nExecStart=%s\n' "$T/sal/bin/tool.sh" > "$T/u/bad1.service"
before=$(cat "$T/state/salamander/unit-gaps.tsv"); : > "$T/client.log"; echo clear > "$T/client.fail"
out=$($S job check --post 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(cat "$T/state/salamander/unit-gaps.tsv")" = "$before" ] && [ "$(calls)" = 1 ] && grep -q '^bad1.timer|no-lane' "$T/client.items" && case "$out" in *"could not close bad1.timer no-lane"*"the record stays"*) true;; *) false;; esac \
    && ok "a failed clear: exit 0, the record and the item stay, one call only, said so" || bad "failed clear (exit $rc, $(calls) calls): $out"
rm -f "$T/client.fail"; : > "$T/client.log"
$S job check --post > /dev/null 2>&1
[ "$(head -1 "$T/client.log")" = $'post\tjob-gap\tclear\tbad1.timer\tno-lane\t--sender\tsala-unit-gaps' ] && ! grep -q '^bad1.timer|no-lane' "$T/state/salamander/unit-gaps.tsv" && ! grep -q '^bad1.timer|no-lane' "$T/client.items" && ok "and closed at the next pass" || bad "clear retry: $(cat "$T/client.log")"
# no client on the box: fail-soft, nothing recorded
rm -f "$T/state/salamander/unit-gaps.tsv"; : > "$T/client.log"
out=$(SALA_STACKSHOT_CLIENT=$T/bin/none $S job check --post 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/state/salamander/unit-gaps.tsv" ] && [ ! -s "$T/client.log" ] && ok "no stackshot client: exit 0, nothing recorded" || bad "no client (exit $rc): $out"
# an old client (no job-gap call): exit 0 with a log line, nothing called, the records kept
printf '#!/bin/sh\necho "$*" >> "%s/old.log"\necho "usage: client.py message <to> <text>" >&2\nexit 1\n' "$T" > "$T/bin/client-old"; chmod +x "$T/bin/client-old"
printf 'bad1.timer|no-lane\ttool-agent\t1\t%s\n' board#9009 > "$T/state/salamander/unit-gaps.tsv"; before=$(cat "$T/state/salamander/unit-gaps.tsv")
out=$(SALA_STACKSHOT_CLIENT=$T/bin/client-old $S job check --post --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$T/old.log" ] && [ "$(cat "$T/state/salamander/unit-gaps.tsv")" = "$before" ] && case "$out" in *"has no job-gap call"*) true;; *) false;; esac && ok "an old client without job-gap: exit 0, one log line, no call, the records kept" || bad "old client (exit $rc): $out"
# the 600-character cut: a long unit name makes a long head; the call still goes through (the stub refuses over 600) and the fix survives the cut
rm -f "$T/state/salamander/unit-gaps.tsv" "$T/client.items"; : > "$T/client.log"; mkdir -p "$T/ulong" "$T/slong" "$T/statelong"
long=$(printf 'x%.0s' $(seq 200)); SCRIPT=$T/sal/bin/tool.sh; unit "$T/ulong" "$long" 'Description=long name'
out=$(SALA_JOB_USER_DIR=$T/ulong SALA_JOB_SYSTEM_DIR=$T/slong SALA_STATE_DIR=$T/statelong $S job check --post 2>&1); rc=$?
d=$(awk -F'\t' '$3 == "open" && $5 == "no-lane" {print $9}' "$T/client.log")
[ "$rc" = 0 ] && [ "${#d}" -gt 560 ] && [ "${#d}" -le 600 ] && [[ $d == *"... Fix: add \`X-Model-Lane=<lane>\`"*"Rule: docs/units.md of salamander." ]] && [[ $d != *$'\n'* ]] && [ "$(calls)" = 2 ] \
    && ok "a detail over 600 characters is cut to ${#d}: the head is cut with "...", the fix kept, the call accepted" || bad "long detail (exit $rc, ${#d} chars, $(calls) calls): $out / $d"
rm -rf "$T/ulong" "$T/slong" "$T/statelong"
# the cut itself, with a fix of its own longer than the limit and a head that is empty
cut=$(PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
d = unitjob.gap_detail({"unit": "x.timer", "scope": "system", "code": "no-lane", "text": "y" * 3000, "repo": "*", "path": "/etc/systemd/system/x.timer", "script": None})
print(len(d), "\n" in d, d.endswith("Rule: docs/units.md of salamander."), "Fix: " in d)' "$LIB_UNITJOB_PY_DIR")
[ "$cut" = "600 False True True" ] && ok "gap_detail: 600 characters at most, one line, the fix kept whole when the head is huge" || bad "gap_detail cut: $cut"
one=$(PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
print(repr(unitjob.one_line(None)), repr(unitjob.one_line("  a\n\t b  ")))' "$LIB_UNITJOB_PY_DIR" 2>&1)
[ "$one" = "'' 'a b'" ] && ok "one_line: None is an empty line, whitespace runs are one space" || bad "one_line: $one"
# a repo table without the github column falls back to SALA_JOB_GITHUB (empty when unset); the column is read when present
printf 'a\t-\t-\t-\tpr\tp/a\tab\tn\nb\t-\t-\t-\tpr\tp/b\tbb\tn\tfoo/bar\n' > "$T/repos8.tsv"
col=$(SALA_JOB_REPOS=$T/repos8.tsv PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
r = unitjob.load_repos(); print("[" + r["a"]["github"] + "]", r["b"]["github"])' "$LIB_UNITJOB_PY_DIR")
[ "$col" = "[] foo/bar" ] && ok "the github column: read when there, empty when a row has none and SALA_JOB_GITHUB is unset" || bad "github column: $col"
col=$(SALA_JOB_GITHUB=alice/fallback SALA_JOB_REPOS=$T/repos8.tsv PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
r = unitjob.load_repos(); print(r["a"]["github"], r["b"]["github"])' "$LIB_UNITJOB_PY_DIR")
[ "$col" = "alice/fallback foo/bar" ] && ok "SALA_JOB_GITHUB is the github of a row that has none" || bad "SALA_JOB_GITHUB: $col"

# ---- X-Project=: the no-project gap, set-project, with_project, the backfill script --------------------------------------
# its own unit folders and state folder: nothing above is touched
PU=$T/pu; PS=$T/ps; PSTATE=$T/pstate; mkdir -p "$PU" "$PS" "$PSTATE"
penv() { SALA_JOB_USER_DIR=$PU SALA_JOB_SYSTEM_DIR=$PS SALA_STATE_DIR=$PSTATE "$@"; }
SCRIPT=$T/hub/scripts/job.sh
NPD=$T/hub/units/np/systemd; NPS=$NPD/np.service; mkdir -p "$NPD"; NOPROJ=1 unit "$NPD" np 'Description=no project yet' 'X-Model-Lane=none'
ln -s "$NPS" "$PU/np.service"; ln -s "$NPD/np.timer" "$PU/np.timer"
cp "$NPS" "$T/np.service.orig"
out=$(penv $S job check 2>&1); rc=$?
[ "$rc" = 1 ] && [ "$(printf '%s\n' "$out" | cut -f1-3)" = $'np.timer\tno-project\tcfg-agent' ] && case "$out" in *"np.service has no X-Project= in its [Unit] section"*) true;; *) false;; esac \
    && ok "check: a timer whose service has no X-Project= is a no-project gap (its owner builder, the service named)" || bad "no-project check (exit $rc): $out"
: > "$T/client.log"; rm -f "$T/client.items" "$T/state/salamander/unit-gaps.tsv"   # (the state folder is the suite's one: start it clean)
out=$(penv $S job check --post 2>&1); rc=$?
d=$(detail_of np.timer no-project)
[ "$rc" = 0 ] && [ "$(calls)" = 1 ] && [ "$(repo_of np.timer no-project)" = example-org/team-config ] && [[ $d == *"X-Project="* ]] && [[ $d == *"Fix: "*"sala job set-project np <scope/project>"* ]] \
    && ok "check --post: the no-project gap opens one item with the fix in its detail" || bad "no-project post (exit $rc, $(calls) calls): $out / $d"
# set-project: inserted after X-Model-Lane=, the rest of the file as it was, daemon-reload, the commit steps
: > "$T/ctl.log"
out=$(penv $S job set-project np projects/example 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(sed -n '3,4p' "$NPS")" = $'X-Model-Lane=none\nX-Project=projects/example' ] && [ "$(grep -c '^X-Project=' "$NPS")" = 1 ] && [ -z "$(diff <(grep -v '^X-Project=' "$NPS") "$T/np.service.orig")" ] \
    && grep -qx -- '--user daemon-reload' "$T/ctl.log" && case "$out" in *"git -C $T/hub add -- units/np/systemd/np.service"*"pull --rebase --autostash"*) true;; *) false;; esac \
    && ok "set-project: X-Project= added right after X-Model-Lane=, the rest of the file untouched, daemon-reload, the git steps printed" || bad "set-project (exit $rc): $out; $(cat "$NPS")"
out=$(penv $S job check 2>&1); rc=$?
[ "$rc" = 0 ] && ok "check: the gap is gone once the project is set" || bad "np.timer still has a gap (exit $rc): $out"
out=$(penv $S job set-project np projects/example 2>&1); rc=$?
[ "$rc" = 0 ] && case "$out" in *"already has X-Project=projects/example"*) true;; *) false;; esac && ok "set-project twice with the same value: nothing to do" || bad "set-project again (exit $rc): $out"
out=$(penv $S job set-project np projects/board 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(grep -c '^X-Project=' "$NPS")" = 1 ] && grep -qx 'X-Project=projects/board' "$NPS" && ok "set-project with another value replaces the line (still one)" || bad "set-project replace (exit $rc): $out; $(cat "$NPS")"
out=$(penv $S job set-project np projects/example --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'X-Project=projects/example' "$NPS" && case "$out" in *"git -C"*) false;; *"set X-Project=projects/example in "*) true;; *) false;; esac && ok "set-project --quiet: changes the file, prints no git steps" || bad "set-project --quiet (exit $rc): $out"
# refusals: nothing changes
out=$(penv $S job set-project np Bad 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"not scope/project"*) true;; *) false;; esac && grep -qx 'X-Project=projects/example' "$NPS" && ok "set-project refuses a project that is not scope/project" || bad "set-project bad project (exit $rc): $out"
out=$(penv $S job set-project nothere projects/example 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"no job 'nothere'"*) true;; *) false;; esac && ok "set-project refuses a job that does not exist" || bad "set-project unknown job (exit $rc): $out"
NOPROJ=1 unit "$PU" plainj 'Description=a copy'; cp "$PU/plainj.service" "$T/plainj.orig"
out=$(penv $S job set-project plainj projects/example 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"put it in git first"*) true;; *) false;; esac && cmp -s "$PU/plainj.service" "$T/plainj.orig" && ok "set-project refuses a unit that is not a link into git (a plain copy), writes nothing" || bad "set-project plain copy (exit $rc): $out"
printf '# Rendered by install.sh from units/rr.service.in — edit the template, not this file.\n[Unit]\nDescription=rr\n[Service]\nExecStart=%s\n' "$SCRIPT" > "$PU/rr.service"; cp "$PU/rr.service" "$T/rr.orig"
out=$(penv $S job set-project rr projects/example 2>&1); rc=$?
[ "$rc" = 1 ] && cmp -s "$PU/rr.service" "$T/rr.orig" && ok "set-project refuses a unit rendered from a template" || bad "set-project rendered (exit $rc): $out"
# a flow-pr repo: only through a worktree, the production checkout never edited
SCRIPT=$T/sal/bin/tool.sh; mkdir -p "$T/sal/systemd" "$T/sal-wt/systemd"; NOPROJ=1 unit "$T/sal/systemd" salx 'Description=sal job' 'X-Model-Lane=none'
cp "$T/sal/systemd/salx.service" "$T/sal/systemd/salx.timer" "$T/sal-wt/systemd/"
ln -sf "$T/sal/systemd/salx.service" "$PU/salx.service"; ln -sf "$T/sal/systemd/salx.timer" "$PU/salx.timer"
out=$(penv $S job set-project salx projects/demo 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"--checkout"*) true;; *) false;; esac && ! grep -q '^X-Project=' "$T/sal/systemd/salx.service" && ok "set-project on a pr repo's job needs --checkout" || bad "set-project pr without checkout (exit $rc): $out"
out=$(penv $S job set-project salx projects/demo --checkout "$T/sal" 2>&1); rc=$?
[ "$rc" = 2 ] && ! grep -q '^X-Project=' "$T/sal/systemd/salx.service" && ok "set-project refuses the production checkout as --checkout" || bad "set-project pr on production (exit $rc): $out"
out=$(penv $S job set-project salx projects/demo --checkout "$T/sal-wt" 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'X-Project=projects/demo' "$T/sal-wt/systemd/salx.service" && ! grep -q '^X-Project=' "$T/sal/systemd/salx.service" && case "$out" in *"gh pr create"*) true;; *) false;; esac \
    && ok "set-project on a pr repo: the worktree's copy is edited, the production checkout is not, the pull request steps are printed" || bad "set-project pr (exit $rc): $out"
# a system-scope job whose unit file links to its git file: edited the same way, no systemctl call
SCRIPT=$T/hub/scripts/job.sh; SPD=$T/hub/units/sysp; mkdir -p "$SPD"; NOPROJ=1 unit "$SPD" sysp 'Description=sys' 'X-Model-Lane=none'
ln -s "$SPD/sysp.service" "$PS/sysp.service"; ln -s "$SPD/sysp.timer" "$PS/sysp.timer"; : > "$T/ctl.log"
out=$(penv $S job set-project sysp projects/example 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'X-Project=projects/example' "$SPD/sysp.service" && [ ! -s "$T/ctl.log" ] && ok "set-project on a system-scope job: the git file edited, no systemctl call (no root)" || bad "set-project system (exit $rc): $out; ctl: $(cat "$T/ctl.log")"
# with_project itself
wp=$(PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob as u
a = u.with_project("[Unit]\nDescription=d\nX-Model-Lane=subscription-1\n[Service]\nExecStart=/x\n", "a/b")
b = u.with_project(a, "c/d")
c = u.with_project("[Unit]\nDescription=d\n\n[Service]\nExecStart=/x\n", "a/b")
d = u.with_project("[Service]\nExecStart=/x\n", "a/b")
e = u.with_project("[Unit]\n[Service]\n", "a/b")
print(a.split("\n")[3], b.count("X-Project="), b.split("\n")[3], c.split("\n")[2], d, e.split("\n")[1], a.endswith("ExecStart=/x\n"))' "$LIB_UNITJOB_PY_DIR")
[ "$wp" = "X-Project=a/b 1 X-Project=c/d X-Project=a/b None X-Project=a/b True" ] && ok "with_project: after X-Model-Lane=, else after Description=, else at the end of [Unit]; replaces a line; no [Unit] = None; the rest kept" || bad "with_project: $wp"

# set-runs-with: a flow-pr repo's job only through a worktree, a system-scope job, a plain copy and a rendered unit refused (the same ground as set-project)
out=$(penv $S job set-runs-with salx home 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"--checkout"*) true;; *) false;; esac && ! grep -q '^X-Runs-With=' "$T/sal/systemd/salx.service" && ok "set-runs-with on a pr repo's job needs --checkout" || bad "set-runs-with pr without checkout (exit $rc): $out"
out=$(penv $S job set-runs-with salx home --checkout "$T/sal" 2>&1); rc=$?
[ "$rc" = 2 ] && ! grep -q '^X-Runs-With=' "$T/sal/systemd/salx.service" && ok "set-runs-with refuses the production checkout as --checkout" || bad "set-runs-with pr on production (exit $rc): $out"
out=$(penv $S job set-runs-with salx home --checkout "$T/sal-wt" 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(sed -n 5p "$T/sal-wt/systemd/salx.service")" = 'X-Runs-With=home' ] && ! grep -q '^X-Runs-With=' "$T/sal/systemd/salx.service" && case "$out" in *"gh pr create"*) true;; *) false;; esac \
    && ok "set-runs-with on a pr repo: the worktree's copy is edited after X-Project=, the production checkout is not, the pull request steps are printed" || bad "set-runs-with pr (exit $rc): $out"
: > "$T/ctl.log"
out=$(penv $S job set-runs-with sysp servers 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'X-Runs-With=servers' "$SPD/sysp.service" && [ ! -s "$T/ctl.log" ] && ok "set-runs-with on a system-scope job: the git file edited, no systemctl call (no root)" || bad "set-runs-with system (exit $rc): $out; ctl: $(cat "$T/ctl.log")"
out=$(penv $S job set-runs-with plainj servers 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"put it in git first"*) true;; *) false;; esac && cmp -s "$PU/plainj.service" "$T/plainj.orig" && ok "set-runs-with refuses a unit that is not a link into git, writes nothing" || bad "set-runs-with plain copy (exit $rc): $out"
out=$(penv $S job set-runs-with rr servers 2>&1); rc=$?
[ "$rc" = 1 ] && cmp -s "$PU/rr.service" "$T/rr.orig" && ok "set-runs-with refuses a unit rendered from a template" || bad "set-runs-with rendered (exit $rc): $out"
# with_runs_with itself
wr=$(PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob as u
a = u.with_runs_with("[Unit]\nDescription=d\nX-Model-Lane=none\nX-Project=a/b\nX-Model-Note=n\n[Service]\nExecStart=/x\n", "servers")
b = u.with_runs_with(a, "home")
c = u.with_runs_with("[Unit]\nDescription=d\nX-Model-Lane=none\n[Service]\nExecStart=/x\n", "sessions")
d = u.with_runs_with("[Service]\nExecStart=/x\n", "home")
print(a.split("\n")[4], b.count("X-Runs-With="), b.split("\n")[4], c.split("\n")[3], d, a.endswith("ExecStart=/x\n"), u.RUNS_WITH)' "$LIB_UNITJOB_PY_DIR")
[ "$wr" = "X-Runs-With=servers 1 X-Runs-With=home X-Runs-With=sessions None True ('servers', 'sessions', 'home')" ] && ok "with_runs_with: after X-Project=, else after X-Model-Lane=; replaces a line; no [Unit] = None; the rest kept" || bad "with_runs_with: $wr"
# the backfill script (contrib/backfill-job-projects.sh): its own folders, a few of the listed names present, all the others missing
BU=$T/bu; BS=$T/bs; mkdir -p "$BU" "$BS" "$T/hub/units/demo-sync-a" "$T/hub/units/demo-state-copy"; SCRIPT=$T/hub/scripts/job.sh
NOPROJ=1 unit "$T/hub/units/demo-sync-a" demo-sync-a 'Description=dream' 'X-Model-Lane=bedrock'
ln -s "$T/hub/units/demo-sync-a/demo-sync-a.service" "$BU/demo-sync-a.service"; ln -s "$T/hub/units/demo-sync-a/demo-sync-a.timer" "$BU/demo-sync-a.timer"
NOPROJ=1 unit "$T/hub/units/demo-state-copy" demo-state-copy 'Description=backup'     # a system-scope job in the map's terms (here: in the system folder)
ln -s "$T/hub/units/demo-state-copy/demo-state-copy.service" "$BS/demo-state-copy.service"; ln -s "$T/hub/units/demo-state-copy/demo-state-copy.timer" "$BS/demo-state-copy.timer"
unit "$T/sal/systemd" sala-watch 'Description=watch' 'X-Model-Lane=none' 'X-Project=sala/salamander'; sed -i '/^X-Project=projects\/general$/d' "$T/sal/systemd/sala-watch.service"
ln -s "$T/sal/systemd/sala-watch.service" "$BU/sala-watch.service"; ln -s "$T/sal/systemd/sala-watch.timer" "$BU/sala-watch.timer"
printf '# Rendered by install.sh from units/demo-render.service.in — edit the template.\n[Unit]\nDescription=audit\n[Service]\nExecStart=/bin/true\n' > "$BU/demo-render.service"
NOPROJ=1 unit "$BU" demo-sweeper 'Description=a plain copy'
# the box's map (made-up projects and jobs): three of its jobs are not on this box
printf '%s\n' '# made-up map' 'sala/salamander: sala-watch demo-missing-a' 'team/demo: demo-sync-a demo-missing-b' 'team/audit: demo-render' \
    'team/example: demo-state-copy demo-sweeper demo-missing-c' 'rendered: demo-render' > "$T/bf.map"
bf() { SALA_BACKFILL_MAP=${SALA_BACKFILL_MAP-$T/bf.map} SALA_JOB_USER_DIR=$BU SALA_JOB_SYSTEM_DIR=$BS SALA_BACKFILL_SALAMANDER="$ROOT/bin/salamander" bash "$ROOT/contrib/backfill-job-projects.sh" "$@"; }
cp "$T/hub/units/demo-sync-a/demo-sync-a.service" "$T/gd.orig"
out=$(bf --dry-run 2>&1); rc=$?
[ "$rc" = 1 ] && cmp -s "$T/hub/units/demo-sync-a/demo-sync-a.service" "$T/gd.orig" \
    && case "$out" in *"would set demo-sync-a: X-Project=team/demo"*"would set demo-sweeper: X-Project=team/example"*) true;; *) false;; esac \
    && case "$out" in *"already   sala-watch: X-Project=sala/salamander"*"skipped   demo-render"*"missing   demo-missing-c"*"3 would be set, 1 already set, 1 skipped, 3 missing, 0 failed"*) true;; *) false;; esac \
    && ok "backfill --dry-run: says what it would set (a job of another repo, the system one, the plain copy), what is already set, skipped (rendered) and missing; changes nothing" || bad "backfill dry run (exit $rc): $out"
out=$(bf 2>&1); rc=$?
[ "$rc" = 1 ] && grep -qx 'X-Project=team/demo' "$T/hub/units/demo-sync-a/demo-sync-a.service" && grep -qx 'X-Project=team/example' "$T/hub/units/demo-state-copy/demo-state-copy.service" \
    && case "$out" in *"set       demo-sync-a: X-Project=team/demo"*"set       demo-state-copy: X-Project=team/example"*"FAILED    demo-sweeper:"*"put it in git first"*"2 set, 1 already set, 1 skipped, 3 missing, 1 failed"*) true;; *) false;; esac \
    && case "$out" in *"git -C $T/hub add -- "*"units/demo-sync-a/demo-sync-a.service"*"units/demo-state-copy/demo-state-copy.service"*"git -C $T/hub commit -m "*"git -C $T/hub pull --rebase --autostash"*) true;; *) false;; esac \
    && ok "backfill: the listed jobs get their project (team/demo, team/example), a plain copy is reported FAILED, one set of commit steps for the repo" || bad "backfill (exit $rc): $out"
out=$(bf 2>&1)
case "$out" in *"0 set, 3 already set, 1 skipped, 3 missing, 1 failed"*) ok "backfill again: nothing rewritten (3 already set)" ;; *) bad "backfill again: $out" ;; esac
out=$(bf --bogus 2>&1); rc=$?
[ "$rc" = 2 ] && ok "backfill: an unknown argument is refused" || bad "backfill --bogus (exit $rc): $out"
# no map: nothing to do; a map that names a job twice or has a bad line is refused before anything is done
out=$(SALA_BACKFILL_MAP= SALA_CONFIG=/dev/null bf 2>&1); rc=$?
[ "$rc" = 0 ] && case "$out" in *"no map (SALA_BACKFILL_MAP is not set): nothing to do"*) true;; *) false;; esac && ok "backfill without a map: nothing to do, exit 0" || bad "backfill no map (exit $rc): $out"
printf 'team/demo: demo-sync-a\nteam/example: demo-sync-a\n' > "$T/bf-dup.map"
out=$(SALA_BACKFILL_MAP="$T/bf-dup.map" bf 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"a job is named twice"*"demo-sync-a"*) true;; *) false;; esac && ok "backfill: a map that names a job twice is refused" || bad "backfill dup map (exit $rc): $out"
printf 'Not A Project: demo-sync-a\n' > "$T/bf-bad.map"
out=$(SALA_BACKFILL_MAP="$T/bf-bad.map" bf 2>&1); rc=$?
[ "$rc" = 2 ] && ok "backfill: a map line that is not scope/project is refused" || bad "backfill bad map (exit $rc): $out"
printf 'SALA_BACKFILL_MAP=%s   # from the config\n' "$T/bf.map" > "$T/bf.config"
out=$(env -u SALA_BACKFILL_MAP SALA_CONFIG="$T/bf.config" SALA_JOB_USER_DIR=$BU SALA_JOB_SYSTEM_DIR=$BS SALA_BACKFILL_SALAMANDER="$ROOT/bin/salamander" bash "$ROOT/contrib/backfill-job-projects.sh" --dry-run 2>&1)
case "$out" in *"3 already set, 1 skipped, 3 missing"*) ok "backfill: the map comes from the sala config's SALA_BACKFILL_MAP line when the environment has none";; *) bad "backfill map from the config: $out";; esac

# ---- the sala-watch tick -----------------------------------------------------------------------------------------------------------
rm -f "$T/state/salamander/unit-gaps.tsv" "$T/client.items"; : > "$T/client.log"
SALA_UNIT_GAPS=off $S watch --unit-gaps > /dev/null 2>&1
[ ! -s "$T/client.log" ] && ok "watch --unit-gaps with SALA_UNIT_GAPS=off posts nothing" || bad "the off switch did not hold"
SALA_UNIT_GAPS=on $S watch --unit-gaps > /dev/null 2>&1
[ "$(calls)" = 3 ] && grep -q 'unit-gaps: opened ' "$SALA_LOG_DIR/salamander-watch.log" && ok "watch --unit-gaps: the same pass, its lines in the watch log" || bad "watch tick: $(calls) calls; log: $(tail -3 "$SALA_LOG_DIR/salamander-watch.log" 2>/dev/null)"

# ---- the tracked repo table (lib/unit-repos.tsv) is neutral; the user's table replaces it; no github = no post -----------------------------------
rows=$(awk -F'\t' '/^#/ || NF == 0 {next} {n++} END {print n + 0}' "$LIB_UNIT_REPOS_TSV")
[ "$rows" = 0 ] && ok "lib/unit-repos.tsv lists no repo (a neutral default)" || bad "lib/unit-repos.tsv has $rows data row(s)"
mkdir -p "$T/xdg/salamander"; printf 'mine\t-\t-\t-\tpr\tp/mine\tmb\tn\talice/mine\n' > "$T/xdg/salamander/unit-repos.tsv"
got=$(env -u SALA_JOB_REPOS XDG_CONFIG_HOME=$T/xdg PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
print(",".join(unitjob.load_repos()))' "$LIB_UNITJOB_PY_DIR"); none=$(env -u SALA_JOB_REPOS XDG_CONFIG_HOME=$T/none PYTHONDONTWRITEBYTECODE=1 python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import unitjob
print(len(unitjob.load_repos()))' "$LIB_UNITJOB_PY_DIR")
[ "$got" = mine ] && [ "$none" = 0 ] && ok "~/.config/salamander/unit-repos.tsv replaces the tracked table (and with none, the table is empty)" || bad "user table: got=$got none=$none"
printf 'hub\t%s\t-\t-\tpr\tp/hub\thb\tn\n' "$T/hub" > "$T/repos-nogh.tsv"
: > "$T/client.log"; rm -f "$T/client.items" "$T/client.fail" "$T/state/salamander/unit-gaps.tsv"
out=$(env -u SALA_JOB_GITHUB SALA_JOB_REPOS=$T/repos-nogh.tsv $S job check --post 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/client.log" ] && case "$out" in *"not posted: no GitHub owner/name"*"SALA_JOB_GITHUB"*) true;; *) false;; esac \
    && ok "check --post with no GitHub owner/name for a gap posts nothing and says what is unset" || bad "no github: exit $rc, calls $(calls): $out"
: > "$T/client.log"; rm -f "$T/client.items" "$T/client.fail" "$T/state/salamander/unit-gaps.tsv"

# ---- the run record: add writes the wrapper, set-record / unset-record move an existing job's ExecStart= in and out of it (lib/jobrun.py) ------------------
BARE="ExecStart=$T/hub/scripts/job.sh"
$S job add recjob "${ADD[@]}" --runs-with home >/dev/null 2>&1; SVC=$T/hub/units/recjob/systemd/recjob.service
$S job add reclane "${LANEARGS[@]}" --lane subscription-1 >/dev/null 2>&1; LS=$T/hub/units/reclane/systemd/reclane.service
out=$($S job set-record recjob --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && case "$out" in *"already has the run record's wrapper in ExecStart=: nothing to do"*) true;; *) false;; esac && ok "set-record on a job that has the wrapper (add wrote it): nothing to do" || bad "set-record again (exit $rc): $out"
out=$($S job unset-record recjob --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qxF "$BARE" "$SVC" && [ "$(grep -c '^ExecStart=' "$SVC")" = 1 ] && ok "unset-record: the wrapper words are off the ExecStart=, the script alone is left" || bad "unset-record (exit $rc): $out; $(grep ExecStart "$SVC")"
cp "$SVC" "$T/recjob.service.bare"
out=$($S job set-record recjob 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qxF "ExecStart=${REC}$T/hub/scripts/job.sh" "$SVC" && [ -z "$(diff <(grep -v '^ExecStart=' "$SVC") <(grep -v '^ExecStart=' "$T/recjob.service.bare"))" ] \
    && case "$out" in *"git -C $T/hub add -- units/recjob/systemd/recjob.service"*"(sala job set-record)"*) true;; *) false;; esac && ok "set-record: only the ExecStart= line changes, and the commit steps are printed" || bad "set-record (exit $rc): $out; $(cat "$SVC")"
# a lane-wrapped job keeps its lane wrapper inside the record's, and unset-record gives the line back exactly as it was
cp "$LS" "$T/reclane.service.orig"
$S job unset-record reclane --quiet >/dev/null 2>&1; grep -qxF 'ExecStart=%h/.local/bin/salamander lane exec subscription-1 -- '"$T/hub/scripts/job.sh" "$LS" \
    && $S job set-record reclane --quiet >/dev/null 2>&1 && cmp -s "$LS" "$T/reclane.service.orig" && ok "unset-record then set-record on a lane-wrapped job: the file is byte for byte what add wrote" || bad "laned round trip: $(grep ExecStart "$LS")"
# a unit the wrapper does not fit is refused by name, and --all leaves it and says why
mkdir -p "$T/hub/units/dashed/systemd"; printf '[Unit]\nDescription=ex\nX-Model-Lane=none\nX-Project=projects/example\n[Service]\nType=oneshot\nExecStart=-%s\n' "$T/hub/scripts/job.sh" > "$T/hub/units/dashed/systemd/dashed.service"
printf '[Unit]\nDescription=ex\n[Timer]\nOnCalendar=daily\nUnit=dashed.service\n' > "$T/hub/units/dashed/systemd/dashed.timer"
ln -sf "$T/hub/units/dashed/systemd/dashed.service" "$T/u/dashed.service"; ln -sf "$T/hub/units/dashed/systemd/dashed.timer" "$T/u/dashed.timer"
out=$($S job set-record dashed --quiet 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"dashed: its ExecStart= starts with '-'"*) true;; *) false;; esac && grep -q '^ExecStart=-' "$T/hub/units/dashed/systemd/dashed.service" && ok "set-record refuses an ExecStart= with a systemd prefix and writes nothing" || bad "dashed (exit $rc): $out"
out=$($S job unset-record --all --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && case "$out" in *"unset-record: "*" changed, "*" already so, "*" left as they are"*) true;; *) false;; esac && grep -qxF "$BARE" "$SVC" && grep -q "lane exec subscription-1 -- $T/hub/scripts/job.sh\$" "$LS" && ! grep -q jobrun.py "$LS" && ok "unset-record --all: every wrapped job is bare" || bad "unset-record --all (exit $rc): $out"
out=$($S job set-record --all --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qxF "ExecStart=${REC}$T/hub/scripts/job.sh" "$SVC" && grep -q "jobrun.py" "$LS" && grep -q "^ExecStart=-" "$T/hub/units/dashed/systemd/dashed.service" && case "$out" in *"left: dashed: its ExecStart= starts with '-'"*) true;; *) false;; esac && ok "set-record --all: the jobs are wrapped again, the dashed one is left and named" || bad "set-record --all (exit $rc): $out"
out=$($S job set-record 2>&1); rc=$?
[ "$rc" = 2 ] && case "$out" in *"give the job's name (or --all)"*"usage: sala job set-record"*) true;; *) false;; esac && ok "set-record with no name: usage" || bad "set-record no name (exit $rc): $out"
out=$($S job set-record nosuchjob 2>&1); rc=$?
[ "$rc" != 0 ] && ok "set-record on a job that does not exist is refused" || bad "set-record nosuchjob: $out"
rm -rf "$T/u/dashed.service" "$T/u/dashed.timer" "$T/hub/units/dashed"
# a system-scope unit gets no wrapper (%h is /root in a system unit, where lib/jobrun.py is not): add leaves it out and says so, set-record refuses it by name,
# --all leaves it and names it, and unset-record still takes a wrapper out of one
out=$($S job add sysrec "${ADD[@]}" --scope system 2>&1); SYSR=$T/hub/units/systemd-system/sysrec.service
[ -f "$SYSR" ] && grep -qxF "ExecStart=$T/hub/scripts/job.sh" "$SYSR" && ! grep -q jobrun "$SYSR" && case "$out" in *"no run record: a system-scope unit gets no run-record wrapper"*) true;; *) false;; esac \
    && ok "add --scope system: no wrapper in the ExecStart=, and the output says why" || bad "add system: $(grep ExecStart= "$SYSR"): $out"
ln -sf "$SYSR" "$T/s/sysrec.service"; ln -sf "$T/hub/units/systemd-system/sysrec.timer" "$T/s/sysrec.timer"; cp "$SYSR" "$T/sysrec.service.orig"
out=$($S job set-record sysrec --quiet 2>&1); rc=$?
[ "$rc" = 1 ] && case "$out" in *"sysrec is a system-scope unit: a system-scope unit gets no run-record wrapper"*) true;; *) false;; esac && cmp -s "$SYSR" "$T/sysrec.service.orig" \
    && ok "set-record on a system-scope unit: refused with the reason, the file untouched" || bad "set-record system (exit $rc): $out"
out=$($S job set-record --all --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && cmp -s "$SYSR" "$T/sysrec.service.orig" && case "$out" in *"left: sysrec is a system-scope unit"*) true;; *) false;; esac \
    && ok "set-record --all leaves a system-scope unit and names it" || bad "set-record --all system (exit $rc): $out"
sed -i "s|^ExecStart=|ExecStart=${REC}|" "$SYSR"
out=$($S job unset-record sysrec --quiet 2>&1); rc=$?
[ "$rc" = 0 ] && cmp -s "$SYSR" "$T/sysrec.service.orig" && ok "unset-record still takes a wrapper out of a system-scope unit" || bad "unset-record system (exit $rc): $out"
rm -f "$T/s/sysrec.service" "$T/s/sysrec.timer" "$SYSR" "$T/hub/units/systemd-system/sysrec.timer" "$T/sysrec.service.orig"

# ---- on / off ----------------------------------------------------------------------------------------------------------------------
$S job add swj "${ADD[@]}" --runs-with home >/dev/null 2>&1
SWL=$SALA_STATE_DIR/job-switch.log
swl() { python3 -c 'import json,sys; rows=[json.loads(l) for l in open(sys.argv[1]).read().splitlines()]; r=[x for x in rows if x["result"]!="started"][int(sys.argv[2])-1]; print("|".join(str(r[k]) for k in sys.argv[3:]))' "$SWL" "$@"; }   # fields of the Nth change's last line (done or failed)
MARK=$SALA_STATE_DIR/job-off/swj; DROP=$T/u/swj.timer.d/sala-job-off.conf
[ -L "$T/u/swj.timer" ] && ok "switch fixture: a job added with sala job add" || bad "the switch fixture was not added"
refused_sw() {  # <label> <want exit> <stderr substring> <args…>: a switch refusal's exit code and wording, and that no marker, log line or systemctl call came of it
    local label=$1 want=$2 sub=$3; shift 3
    local before after out rc; before=$(wc -l < "$T/ctl.log")
    out=$($S job "$@" 2>&1); rc=$?
    after=$(wc -l < "$T/ctl.log")
    [ "$rc" = "$want" ] && case "$out" in *"$sub"*) true;; *) false;; esac && [ "$before" = "$after" ] && [ ! -e "$MARK" ] && [ ! -e "$SWL" ] \
        && ok "switch refused: $label" || bad "switch refusal $label (exit $rc, want $want; ctl calls $((after-before))): $out"
}
: > "$T/ctl.log"
refused_sw "no name" 2 "give the job's name" off
refused_sw "an unknown job" 1 "no job 'nope' in \`sala job list\`" off nope
refused_sw "a name that is no job name" 2 "is not a job name" on "../etc"
refused_sw "a bad flag" 2 "unknown option --force" off swj --force
case "$($S job off 2>&1)" in *"usage: sala job off NAME [--by WHO]"*) ok "off with no name prints its usage line" ;; *) bad "off usage" ;; esac
case "$($S job on 2>&1)" in *"usage: sala job on NAME [--by WHO]"*) ok "on with no name prints its usage line" ;; *) bad "on usage" ;; esac
out=$($S job list 2>&1); case "$out" in *STATE*) ok "list has a STATE column" ;; *) bad "list header: $out" ;; esac
[ "$(printf '%s\n' "$out" | awk '$1 == "swj" {print $NF}')" = on ] && ok "list: a job with no marker is on" || bad "list before off: $out"
: > "$T/ctl.log"
out=$(env -u SALA_SESSION_ID $S job off swj --by "someone one" 2>&1); rc=$?
[ "$rc" = 0 ] && [ -f "$MARK" ] && ok "off writes the marker file (the state a reboot finds)" || bad "off (exit $rc): $out"
grep -qx -- '--user stop swj.timer' "$T/ctl.log" && ok "off stops the timer" || bad "off ctl calls: $(cat "$T/ctl.log")"
! grep -q -- 'disable' "$T/ctl.log" && ok "off never calls systemctl disable (it would delete a linked unit's link)" || bad "off called disable: $(cat "$T/ctl.log")"
[ -L "$T/u/swj.timer" ] && [ -L "$T/u/swj.service" ] && ok "off leaves the unit links alone" || bad "the links are gone: $(ls -l "$T/u")"
grep -qx "ConditionPathExists=!$MARK" "$DROP" && ok "off puts a drop-in beside the timer: not started while the marker is there (a reboot keeps it off)" || bad "drop-in: $(cat "$DROP" 2>&1)"
[ "$(wc -l < "$SWL")" = 2 ] && [ "$(swl 1 switched_by name enabled from to)" = "someone one|swj|False|on|off" ] && [ "$(swl 1 machine account)" = "$(uname -n)|$(id -un)" ] && swl 1 switched_at | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z$' \
    && ok "off logs a line before and after: when, who, job, machine, account, from, to" || bad "log: $(cat "$SWL" 2>&1)"
out=$($S job list 2>&1); [ "$(printf '%s\n' "$out" | awk '$1 == "swj" {print $NF}')" = off ] && ok "list shows the job as off" || bad "list after off: $out"
: > "$T/ctl.log"
out=$($S job off swj 2>&1); rc=$?
[ "$rc" = 0 ] && case "$out" in *"swj is already off"*) true;; *) false;; esac && [ ! -s "$T/ctl.log" ] && [ "$(wc -l < "$SWL")" = 2 ] \
    && ok "off again: said so, no systemctl call, no further log line (idempotent)" || bad "off twice (exit $rc): $out; ctl: $(cat "$T/ctl.log")"
out=$(SALA_SESSION_ID=s1 $S job on swj 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$MARK" ] && grep -qx -- '--user start swj.timer' "$T/ctl.log" && ok "on removes the marker and starts the timer" || bad "on (exit $rc): $out; ctl: $(cat "$T/ctl.log")"
[ ! -e "$DROP" ] && [ ! -e "$T/u/swj.timer.d" ] && ok "on removes the drop-in and its now-empty folder" || bad "on left: $(ls -R "$T/u/swj.timer.d" 2>&1)"
[ "$(grep -nx -- '--user daemon-reload' "$T/ctl.log" | tail -1 | cut -d: -f1)" -lt "$(grep -nx -- '--user start swj.timer' "$T/ctl.log" | tail -1 | cut -d: -f1)" ] && ok "on reloads systemd, then starts the timer" || bad "on ctl calls: $(cat "$T/ctl.log")"
[ "$(swl 2 switched_by name enabled from to)" = "a session|swj|True|off|on" ] && ok "on is logged; a session id the registry does not know is not written" || bad "log: $(cat "$SWL")"
mkdir -p "$SALA_STATE_DIR"; printf '{"sessions":{"s2":{"name":"ada"}}}' > "$SALA_STATE_DIR/sessions.json"
SALA_SESSION_ID=s2 $S job off swj >/dev/null 2>&1
grep -qx "ConditionPathExists=!$MARK" "$DROP" && ok "off after on writes the drop-in again" || bad "drop-in after on then off: $(cat "$DROP" 2>&1)"
[ "$(swl 3 switched_by)" = ada ] && ok "who is the calling session's name (SALA_SESSION_ID looked up in the registry)" || bad "log: $(cat "$SWL")"
env -u SALA_SESSION_ID $S job on swj >/dev/null 2>&1
[ -n "$(swl 4 switched_by)" ] && [ "$(wc -l < "$SWL")" = 8 ] && ok "with no session and no --by, who is the shell's user" || bad "log: $(cat "$SWL")"
out=$($S job on swj 2>&1); case "$out" in *"swj is already on"*) ok "on again: said so (idempotent)" ;; *) bad "on twice: $out" ;; esac
[ "$(wc -l < "$SWL")" = 8 ] && ok "a no-op adds no log line" || bad "log lines: $(wc -l < "$SWL")"
# a failing systemctl: the change is rolled back and logged as failed
printf '#!/bin/sh\ncase "$*" in *stop*|*start*) echo "refused (test)" >&2; exit 1;; esac\nexit 0\n' > "$T/bin/ctl-fail"; chmod +x "$T/bin/ctl-fail"
out=$(SALA_JOB_SYSTEMCTL=$T/bin/ctl-fail $S job off swj 2>&1); rc=$?
[ "$rc" = 1 ] && [ ! -e "$MARK" ] && [ "$(wc -l < "$SWL")" = 10 ] && [ "$(swl 5 enabled from to result)" = "True|on|off|failed" ] && case "$out" in *"could not stop swj.timer"*) true;; *) false;; esac \
    && ok "a stop that fails: the job stays on, no marker, logged as failed, exit 1" || bad "off with a failing stop (exit $rc): $out"
$S job off swj >/dev/null 2>&1
out=$(SALA_JOB_SYSTEMCTL=$T/bin/ctl-fail $S job on swj 2>&1); rc=$?
[ "$rc" = 1 ] && [ -f "$MARK" ] && [ "$(wc -l < "$SWL")" = 14 ] && [ "$(swl 7 enabled from to result)" = "False|off|on|failed" ] && ok "a start that fails: the job stays off, marker kept, logged as failed" || bad "on with a failing start (exit $rc): $out"
[ -f "$DROP" ] && ok "a start that fails: the drop-in is back too" || bad "no drop-in after a failed start"
rm -f "$T/bin/ctl-fail"
out=$($S job remove swj 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$MARK" ] && [ ! -e "$T/u/swj.timer.d" ] && ok "remove clears the marker and the drop-in a switch left" || bad "remove (exit $rc) left: $(ls "$SALA_STATE_DIR/job-off" "$T/u" 2>&1) ($out)"
rm -rf "$T/hub/units"; rm -f "$T/u"/* "$T/s"/*

# ---- --checkout on a flow-main repo: the copy there is changed, the production checkout is not --------------------------------------
# A repo of its own (main flow, with a worktree) and unit folders of its own.
M=$T/cfg W=$T/cfg-wt MU=$T/mu
mkdir -p "$M/scripts" "$MU" "$T/ms"; $G -C "$M" init -q -b main
printf '#!/bin/sh\necho hi\n' > "$M/scripts/job.sh"; chmod +x "$M/scripts/job.sh"
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' cfg "$M" 'units/{name}/systemd' - main projects/example cfg-agent - example-org/team-config > "$T/main.tsv"
menv() { SALA_JOB_USER_DIR=$MU SALA_JOB_SYSTEM_DIR=$T/ms SALA_JOB_REPOS=$T/main.tsv "$@"; }
menv $S job add mj --repo cfg --script "$M/scripts/job.sh" --schedule daily --description 'main job' --lane none --project projects/example > /dev/null 2>&1
MSVC=$M/units/mj/systemd/mj.service MTMR=$M/units/mj/systemd/mj.timer
WSVC=$W/units/mj/systemd/mj.service WTMR=$W/units/mj/systemd/mj.timer
$G -C "$M" add -A; $G -C "$M" commit -q -m job
$G -C "$M" worktree add -q "$W" -b topic
cp "$MSVC" "$T/mj.prod"
in_wt() {  # <label> <text the worktree copy must hold, or !text it must not> <args…>: the edit lands in the worktree, production keeps its bytes
    local label=$1 want=$2 out rc hit; shift 2
    out=$(menv $S job "$@" --checkout "$W" 2>&1); rc=$?
    case "$want" in "!"*) ! grep -q -- "${want#!}" "$WSVC"; hit=$? ;; *) grep -q -- "$want" "$WSVC"; hit=$? ;; esac
    [ "$rc" = 0 ] && [ "$hit" = 0 ] && cmp -s "$MSVC" "$T/mj.prod" && case "$out" in *"git -C $W add -- units/mj/systemd/mj.service"*) true;; *) false;; esac \
        && ok "main repo, --checkout: $label edits the worktree only" || bad "main repo $label --checkout (exit $rc): $out / production: $(diff "$T/mj.prod" "$MSVC")"
    cp "$T/mj.prod" "$MSVC"
}
in_wt set-project '^X-Project=team/demo$' set-project mj team/demo
in_wt set-runs-with '^X-Runs-With=home$' set-runs-with mj home
in_wt unset-record '!jobrun' unset-record mj
in_wt set-record 'jobrun' set-record mj
sed -i '/^OnFailure=\|^ExecStopPost=/d' "$MSVC" "$WSVC"; cp "$MSVC" "$T/mj.prod"
in_wt set-alert '^OnFailure=' set-alert mj
out=$(menv $S job unset-record --all --checkout "$W" 2>&1); rc=$?
[ "$rc" = 0 ] && ! grep -q jobrun "$WSVC" && cmp -s "$MSVC" "$T/mj.prod" && ok "main repo, --checkout: --all edits the worktree of that repo, not production" || bad "unset-record --all --checkout (exit $rc): $out"
git init -q "$T/other"
for d in "$M/units" "$T/other"; do
    out=$(menv $S job unset-record --all --checkout "$d" 2>&1); rc=$?
    [ "$rc" = 2 ] && cmp -s "$MSVC" "$T/mj.prod" && ok "main repo: --all with a --checkout that is no listed repo's checkout is refused (${d##*/})" || bad "unset-record --all --checkout $d (exit $rc): $out"
    cp "$T/mj.prod" "$MSVC"
done
: > "$T/ctl.log"
out=$(menv $S job remove mj --checkout "$T/other" 2>&1); rc=$?
[ "$rc" = 1 ] && [ -L "$MU/mj.timer" ] && [ -L "$MU/mj.service" ] && [ -f "$MSVC" ] && [ -f "$MTMR" ] && [ ! -s "$T/ctl.log" ] && case "$out" in *"is not in $T/other"*) true;; *) false;; esac \
    && ok "main repo: remove with a checkout that lacks the job is refused and touches nothing" || bad "remove from a checkout without the job (exit $rc): $out; ctl: $(cat "$T/ctl.log")"
out=$(menv $S job remove mj --checkout "$W" 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$WSVC" ] && [ ! -e "$WTMR" ] && [ -f "$MSVC" ] && [ -f "$MTMR" ] && case "$out" in *"git -C $W add -- units/mj/systemd/mj.service units/mj/systemd/mj.timer"*) true;; *) false;; esac \
    && ok "main repo, --checkout: remove deletes from the worktree only" || bad "main repo remove --checkout (exit $rc): $out; production: $(ls "$M/units/mj/systemd" 2>&1)"

# ---- remove drops the job's rows from the machine's own config tables; whatever checkout the files go from -------------------
CF=$T/xdgrm/salamander; mkdir -p "$CF" "$SALA_STATE_DIR/failed"
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' cfg "$M" 'units/{name}/systemd' - pr projects/example cfg-agent - example-org/team-config > "$T/pr.tsv"
mkjob() {  # <name>: a job of the flow-main repo, committed, with a worktree $T/wt-<name> that has it
    menv $S job add "$1" --repo cfg --script "$M/scripts/job.sh" --schedule daily --description 'row job' --lane none --project projects/example > /dev/null 2>&1
    $G -C "$M" add -A; $G -C "$M" commit -q -m "$1"; $G -C "$M" worktree add -q "$T/wt-$1" -b "b-$1"
}
tables() {  # <name>: rows for the job, and beside them rows that must stay
    printf '# %s\tnote\n%s\talpha\n%s-two\tbeta\n' "$1" "$1" "$1" > "$CF/job-boards.tsv"
    printf '\357\273\277%s.timer\tone\r\nother\ttwo\r\n' "$1" > "$CF/job-descriptions.ko.tsv"
    printf '@group\tG\n%s\tG\n%s*\tG\n' "$1" "$1" > "$CF/job-groups.tsv"
    printf '%s.service\t0\twhy\nother-*\t0\n' "$1" > "$CF/job-flow.tsv"
    rm -rf "$T/before"; cp -r "$CF" "$T/before"
}
left_only() {  # <name>: the job's own rows are gone and every other byte is as it was
    printf '# %s\tnote\n%s-two\tbeta\n' "$1" "$1" | cmp -s - "$CF/job-boards.tsv" \
        && printf '\357\273\277other\ttwo\r\n' | cmp -s - "$CF/job-descriptions.ko.tsv" \
        && printf '@group\tG\n%s*\tG\n' "$1" | cmp -s - "$CF/job-groups.tsv" && printf 'other-*\t0\n' | cmp -s - "$CF/job-flow.tsv"
}
mkjob rj; tables rj
out=$(XDG_CONFIG_HOME=$T/xdgrm menv $S job remove rj --checkout "$T/wt-rj" 2>&1); rc=$?
[ "$rc" = 0 ] && left_only rj && ok "remove through another checkout of a flow-main repo drops the config rows" || bad "remove --checkout, config rows (exit $rc): $out"
mkjob rk; tables rk; : > "$SALA_STATE_DIR/failed/rk.service"
out=$(XDG_CONFIG_HOME=$T/xdgrm menv $S job remove rk 2>&1); rc=$?
[ "$rc" = 0 ] && left_only rk && ok "remove drops the job's config rows and no others" || bad "remove, config rows (exit $rc): $out; $(head "$CF"/*)"
[ ! -e "$SALA_STATE_DIR/failed/rk.service" ] && ok "remove clears the failed-run marker" || bad "remove left failed/rk.service"
mkjob rp; tables rp
out=$(XDG_CONFIG_HOME=$T/xdgrm SALA_JOB_USER_DIR=$MU SALA_JOB_SYSTEM_DIR=$T/ms SALA_JOB_REPOS=$T/pr.tsv $S job remove rp --checkout "$T/wt-rp" 2>&1); rc=$?
[ "$rc" = 0 ] && left_only rp && ok "remove through a worktree of a flow-pr repo drops the config rows" || bad "flow-pr remove, config rows (exit $rc): $out"
: > "$T/ms/sy.service"; : > "$T/ms/sy.timer"; tables sy
out=$(XDG_CONFIG_HOME=$T/xdgrm menv $S job remove sy 2>&1); rc=$?
[ "$rc" = 0 ] && left_only sy && case "$out" in *"sudo systemctl disable --now sy.timer"*"rows for sy are already gone"*"keeps running until that command is run"*) true;; *) false;; esac \
    && ok "system scope: remove says the rows are gone and the job runs until the root command" || bad "system remove, config rows (exit $rc): $out"

# ---- the units ---------------------------------------------------------------------------------------------------------------------
grep -q '^PathChanged=%h/.config/systemd/user$' "$ROOT/systemd/sala-unit-gaps.path" && grep -q '^PathChanged=/etc/systemd/system$' "$ROOT/systemd/sala-unit-gaps.path" && grep -q '^Unit=sala-unit-gaps.service$' "$ROOT/systemd/sala-unit-gaps.path" \
    && grep -q '^ExecStart=%h/.local/bin/salamander job check --post --quiet$' "$ROOT/systemd/sala-unit-gaps.service" && ok "sala-unit-gaps.path watches both unit folders and starts the check" || bad "the path unit or its service changed shape"
# the burst guard (the path unit once hit its start limit and stayed failed): the service debounces, the limit tolerates a burst
lim=$(awk -F= '$1 == "TriggerLimitBurst" {print $2}' "$ROOT/systemd/sala-unit-gaps.path"); ivl=$(awk -F= '$1 == "TriggerLimitIntervalSec" {print $2}' "$ROOT/systemd/sala-unit-gaps.path")
grep -q '^ExecStartPre=/bin/sleep [1-9][0-9]*$' "$ROOT/systemd/sala-unit-gaps.service" && [ "${ivl%s}" -ge 60 ] 2>/dev/null && [ "${lim:-0}" -ge 20 ] \
    && ok "sala-unit-gaps: the service waits before it checks (debounce) and the path unit allows $lim starts in $ivl" || bad "sala-unit-gaps burst guard: sleep line missing or limit ($lim in $ivl) too low"
echo "jobs: $([ $fail = 0 ] && echo pass || echo FAIL)"
exit $fail
