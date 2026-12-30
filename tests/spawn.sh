#!/usr/bin/env bash
# The project spawn (Thu Oct 15th 2026; lib/spawn.sh THE MANDATE and A PROJECT AGENT, lib/common.sh THE PROJECT
# SPAWN'S CHECKS, lib/op.sh the spawn verb and THE MANDATE'S TRANSPORT): `spawn NAME --project <page key> --role front|back
# [--mandate FILE|TEXT] [--lane L]`, the one path a web request or `sala op spawn` takes to make a project agent's session.
# What is checked guards a session from being made wrong or unregistered, never the wording of a line: the argument matrix
# refused before anything is asked or made; a project record that cannot answer (missing, stale, unreadable, no such project: exit 6, no pane, never fail-open
# for a name the exception list does not cover) and a name not on THAT project's agents map (exit 3, the `REGISTER:` line and the
# `post project-agent` command with the name, the role, front or back and the mandate's first line cut to 70 characters and
# shell-quoted, never an `ADD-TO-PAGE:` block or a page edit, and nobody messaged
# ); a name already live refused with no message; `--dry-run` making, recording and
# calling nothing; the real spawn of a front agent (the orientation line typed with the marker and the absolute path, waiting
# for a confirmation) and of a back agent (starting on it; nobody confirms), the lane row recorded for `--lane`, the register
# hook's arguments and environment, a hook that fails leaving the spawn done; through the queue: the shape refusals with
# nothing queued and no mandate file left, the plan, a TEXT mandate written to its file at queue time (newlines, quotes,
# Japanese, a leading dash kept as bytes) and a FILE passed as it is, a refusal at queue time (exit 3, the register command unindented,
# nothing queued), the end to end (queued → the unit → the session up reading
# its file → done, the file kept), a conflict on one name, and a line removed between the queue and the run → stuck with no
# claude -p; and, for the side conversation (`spawn NAME --side`), the queue's side: its shape refused at queue time, the plan, the marker's
# arguments, a conflict, the retire gate on a side session without its write-up (the session itself is tests/side.sh); the start directory
# (a back agent with no --cwd starts in the directory SALA_BACK_CWD names, else $HOME when it is unset, and refused when it names a directory that is missing; --cwd wins;
# front, plain and side keep $HOME; the dry run and the pane map show it), and the surface (`--surface slack`: a front agent that answers on Slack starts in the directory
# SALA_SLACK_CWD names, refused with a message naming the key when it is unset or missing, refused with a back role or a side session or a bad value; its row carries
# surface: slack, spawn --list and sessions mark it, the register command carries --surface slack; through the queue: the shape, the plan, the marker's arguments) and the launch line's Enter (a pane that shows ble.sh's
# "-- MULTILINE --" banner gets one C-j). stackshot's project record is a file this suite writes (SALA_PROJECT_RECORD), the stackshot client a stub, the register
# hook a stub, systemd-run / systemctl stubs, the claude -p a stub (never the API), Slack a file; isolated HOME, a private
# tmux socket, the compiled fake claude. No real session, page, message or unit is touched.
# Usage: bash tests/spawn.sh   (exit 0 = pass; ~60 s)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_REBOOT SALA_OP_STUCK SALA_REBOOT_HOOKS SALA_NO_RELAUNCH SALA_SPAWN_REGISTER \
      SALA_AGENT_CHECK SALA_BACK_CWD SALA_SLACK_CWD SALA_SPAWN_CWD SALA_OP_FROM SALA_OP_WORDS SALA_OP_ID SALA_OP_PLAN
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, fake_up, tmux_socket_rm; the lane variables unset
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r stackshot_form.py; export LIB_STACKSHOT_FORM_PY=$LIB_FILE
# the made-up fleet these checks were written against: three scopes, so a page the project record does not know is named <scope>-<slug>
# (tests/neutral-defaults.sh covers none set)
export SALA_SCOPES="example demo gamma" SALA_DEFAULT_SCOPE=gamma SALA_PAGE_DIRS="projects example"
TD=""
cleanup() {   # the trap is set before the folder is made (tests/neutral-defaults.sh); SOCK and T come later
    local p
    if [ -n "${SOCK:-}" ]; then $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1; fi
    if [ -n "$TD" ]; then
        for p in $(pgrep -x claude); do [ "$TD/.local/share/claude/versions/9.9.9" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done
        rm -rf "$TD" 2>/dev/null
    fi; true
}; trap cleanup EXIT
TD=$(mktemp -d "${TMPDIR:-/tmp}/sala-spawn.XXXXXX")
exec 8< "$TD"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
export HOME="$TD"; export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/pages/projects" "$HOME/pages/example"
# this box holds a board key, so a record that cannot answer refuses (the keyless section at the end takes it away)
mkdir -p "$HOME/.config/stackshot"; : > "$HOME/.config/stackshot/client.token"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$HOME/.local/share/claude/versions/9.9.9" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
ln -s "$HOME/.local/share/claude/versions/9.9.9" "$HOME/.local/bin/claude"
LAUNCHES="$HOME/systemd-run.txt"
cat > "$HOME/.local/bin/systemd-run" <<'EOF'
#!/bin/bash
# the stub unit (tests/op.sh): records the line; a sala-op-<id> launch runs its command detached in the queue's cgroup,
# unless $HOME/norun exists (a runner that never runs)
echo "$*" >> "$HOME/systemd-run.txt"
case " $* " in *" --on-active="*) exit 0;; esac
case "$*" in *--unit=sala-op-*) ;; *) exit 0;; esac
case "$*" in *-stuck\ *) ;; *) [ -e "$HOME/norun" ] && exit 0;; esac
cmd="${@: -1}"; SALA_CGROUP_FILE="$HOME/op-unit.cgroup" setsid bash -c "$cmd" </dev/null >/dev/null 2>&1 &
exit 0
EOF
echo "0::/user.slice/user-$EUID.slice/user@$EUID.service/app.slice/sala-op-1760000000-1.service" > "$HOME/op-unit.cgroup"
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
echo "$*" >> "$HOME/systemctl.txt"
case "$*" in *is-active*) echo inactive; exit 3 ;; *is-system-running*) echo running; exit 0 ;; *) exit 0 ;; esac
EOF
cat > "$HOME/fake-helper" <<'EOF'
#!/bin/bash
echo "run $(date +%s)" >> "$HOME/helper-runs.txt"; echo "SALA-OP: stuck the test helper does nothing"
EOF
# the project record every check reads (stackshot's published file, SALA_PROJECT_RECORD): rebuilt, fresh, from $HOME/listed.txt (key<TAB>name<TAB>mandate<TAB>front|back, the side
# optional) and the page files under $HOME/pages (a page is a project, empty while nothing is listed on it). `list` and `unlist` rebuild it; mkrec (below) writes a record of its own
# with an age. No pages.py and no keeper message exist any more: stackshot's record alone answers.
rebuild_rec() { python3 - "$HOME" > "$SALA_PROJECT_RECORD.new" <<'PY' && mv -f "$SALA_PROJECT_RECORD.new" "$SALA_PROJECT_RECORD"
import datetime, glob, json, os, re, sys
home = sys.argv[1]; projects = {}; by_key = {}
def proj(k):
    if k not in by_key:
        pid = "prj_%08x" % (len(by_key) + 1); by_key[k] = pid
        projects[pid] = {"id": pid, "key": k, "keeper": "gamma-foo", "agents": {}}
    return projects[by_key[k]]
for f in sorted(glob.glob(home + "/pages/*/*.md")): proj(os.path.relpath(f, home + "/pages")[:-3])
try:
    for ln in open(home + "/listed.txt"):
        if not ln.strip(): continue
        k, n, m, *s = ln.rstrip("\n").split("\t"); side = (s[0] if s else "") or ("front" if re.search(r"-(main|press|fr|sl|rs|slq|plan)$", n) else "back")
        proj(k)["agents"][n] = {"front": side == "front", "role": n.rsplit("-", 1)[-1], "mandate_line": m, **({"surface": "slack"} if re.search(r"-(sl|slq)$", n) else {})}
except FileNotFoundError: pass
t = datetime.datetime.now(datetime.timezone.utc)
print(json.dumps({"schema": 1, "generated": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "projects": projects, "by_key": by_key}))
PY
}
# mkrec <age in seconds> <json {page key: {agent name: [front, mandate line[, page_owed]]}}> → the fake published file, written <age> seconds ago
mkrec() { python3 - "$1" "$2" > "$SALA_PROJECT_RECORD" <<'PY'
import json, sys, datetime
age, spec = float(sys.argv[1]), json.loads(sys.argv[2]); projects, by_key = {}, {}
for i, (k, ags) in enumerate(spec.items()):
    pid = "prj_%08x" % (i + 1)
    projects[pid] = {"id": pid, "key": k, "keeper": "gamma-rec", "agents": {n: {"front": a[0], "role": n.rsplit("-", 1)[-1], "mandate_line": a[1], **({"page_owed": True} if len(a) > 2 else {})} for n, a in ags.items()}}
    by_key[k] = pid
t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=age)
print(json.dumps({"schema": 1, "generated": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "projects": projects, "by_key": by_key}))
PY
}
REC='{"projects/foo": {"gamma-rec-main": [true, "Rowan contact (record)"], "gamma-rec-worker": [false, "background work (record)"], "gamma-rec-owed": [true, "registered, line owed", true]}, "projects/bar": {"gamma-bar-main": [true, "bar main"]}}'
cat > "$HOME/fake-register" <<'EOF'
#!/bin/bash
# the stub register hook (SALA_SPAWN_REGISTER): its four arguments and the SALA_SPAWN_* environment; $HOME/reg-fail makes it exit 7
printf '%s\n' "$@" > "$HOME/reg-args.txt"
env | grep '^SALA_SPAWN_' | sort > "$HOME/reg-env.txt"
[ -e "$HOME/reg-fail" ] && exit 7
exit 0
EOF
chmod +x "$HOME/.local/bin/systemd-run" "$HOME/.local/bin/systemctl" "$HOME/fake-helper" "$HOME/fake-register"
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off
export SALA_PROJECT_RECORD="$HOME/projects.json"   # the check is ON: stackshot's record (rebuild_rec) answers
export SALA_OP_CLAUDE="$HOME/fake-helper" SALA_OP_POLL=1 SALA_OP_LOCK_WAIT=5 SALA_OP_SWEEP_WAIT=60 SALA_OP_SETTLE_WAIT=60 SALA_OP_STUCK_TIME=30 SALA_OP_HELPER_CWD="$HOME"
SALA="$ROOT/bin/salamander"; SOCK="sala-spawn-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$LIB_COMMON"
OPS="$SALA_STATE_DIR/ops"; DONE="$OPS/done"; MANDATES="$SALA_STATE_DIR/mandates"; SPAWNLOG="$HOME/.claude/salamander-spawn.log"
TYPED="$HOME/typed.log"   # every line that reaches a fake's composer (FAKE_TYPED_LOG), marker and all
run() { OUT=$("$SALA" spawn "$@" 2>&1); RC=$?; }
mval() { local f="$OPS/$1.op"; [ -f "$f" ] || f="$DONE/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$f" 2>/dev/null; }
mvals() { local f="$OPS/$1.op"; [ -f "$f" ] || f="$DONE/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2)}' "$f" 2>/dev/null; }
queued() { ls "$OPS"/*.op 2>/dev/null | wc -l; }
nmandates() { ls "$MANDATES"/*.md 2>/dev/null | wc -l; }
tick() { "$SALA" watch --ops >/dev/null 2>&1; }
runs() { grep -c '^run' "$HOME/helper-runs.txt" 2>/dev/null || echo 0; }
sessions() { tmux list-sessions -F '#{session_name}' 2>/dev/null | grep -v '^keep-alive$' | paste -sd' ' -; }
fakeenv() { tmux set-environment -g FAKE_SESSION_ID "$1"; tmux set-environment -g FAKE_NAME "$2"; }   # what the next spawned fake claude registers as
list() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "${4:-}" >> "$HOME/listed.txt"; rebuild_rec; }   # <page key> <name> <mandate> [front|back]: the record's agents map (front unless the name ends -main/-press/-fr/-sl/-rs/-slq/-plan is the default)
unlist() { sed -i "/\t$1\t/d" "$HOME/listed.txt"; rebuild_rec; }
cmdline() { grep -m1 '^python3 '"$ROOT"'/lib/stackshot_form.py run ~/stackshot/stackshot/fleet/client.py post project-agent ' <<< "$1"; }   # <output> → the register command, the stdout line at column 0 (the refusal's own copy on stderr is not at column 0)
noaddpage() { ! grep -qE 'ADD-TO-PAGE|^agents:|^ +background:|Add the line|add the line|Please add this' <<< "$1"; }   # <text> → true when it holds no page-edit instruction or YAML block
touch "$HOME/pages/projects/foo.md" "$HOME/pages/projects/demo-docs.md" "$HOME/pages/example/ops.md"
: > "$HOME/listed.txt"; rebuild_rec
tmux new-session -d -s keep-alive   # the server the spawns land on, with the fake's environment
tmux set-environment -g FAKE_LOG "$FAKE_LOG"; tmux set-environment -g FAKE_TYPED_LOG "$TYPED"
BACKD="$HOME/back-brief"; mkdir -p "$BACKD"; export SALA_BACK_CWD="$BACKD"   # the background brief's directory: a back agent with no --cwd starts here
N48=$(printf '%*s' 48 '' | tr ' ' a); N49="${N48}a"; list projects/foo "$N48" "a long name" front

echo "== the argument matrix: refused before anything is asked or made (exit 1, no stackshot call, no session)"
run x --role back; [ "$RC" = 1 ] && has "$OUT" "--role needs --project" && ok "--role without --project" || bad "role alone: rc=$RC — $OUT"
run x --project projects/foo; [ "$RC" = 1 ] && has "$OUT" "--project needs --role back or none" && ok "--project without --role" || bad "project alone: rc=$RC — $OUT"
run x --project projects/foo --role sideways; [ "$RC" = 1 ] && has "$OUT" "--role takes front, back or none" && ok "--role sideways" || bad "role sideways: rc=$RC — $OUT"
run x --project projects/foo --role back; [ "$RC" = 1 ] && has "$OUT" "a back agent needs --mandate" && ok "a back agent without a mandate" || bad "back no mandate: rc=$RC — $OUT"
for n in Foo_Bar -foo foo- "a.b" "$N49"; do run "$n" --project projects/foo --role front --dry-run; [ "$RC" = 1 ] && { has "$OUT" "is not an agent name" || has "$OUT" "invalid session name" || has "$OUT" "unknown first argument"; } && ok "name '${n:0:12}…' refused" || bad "name '$n': rc=$RC — $OUT"; done
run "$N48" --project projects/foo --role front --dry-run; [ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn '$N48'" && ok "a 48-character name passes the name rule (SALA_AGENT_NAME_MAX)" || bad "48 chars: rc=$RC — $OUT"
for k in Projects/foo projects/Foo foo projects/ other/foo projects/-foo "projects/foo bar"; do run x --project "$k" --role front; [ "$RC" = 1 ] && has "$OUT" "is not a page key" && ok "page key '$k' refused" || bad "key '$k': rc=$RC — $OUT"; done
run x --project projects/foo --role front --mandate ''; [ "$RC" = 1 ] && has "$OUT" "not an empty argument" && ok "--mandate '' refused" || bad "empty mandate: rc=$RC — $OUT"
run x --project projects/foo --role front --brief "$HOME/nope.md"; [ "$RC" = 1 ] && has "$OUT" "brief not readable" && ok "--brief of no such file refused (a file only)" || bad "brief nope: rc=$RC — $OUT"
run x --project projects/foo --role front --lane nope --dry-run; [ "$RC" = 1 ] && has "$OUT" "is not a lane" && ok "--lane nope refused" || bad "lane nope: rc=$RC — $OUT"
run x --project projects/foo --role front --effort huge --dry-run; [ "$RC" = 1 ] && has "$OUT" "invalid --effort" && ok "--effort huge refused" || bad "effort: rc=$RC — $OUT"
[ -z "$(sessions)" ] && ok "the shapes refused above made no session (the 48-character name reached the record and is only a dry run)" || bad "sessions: $(sessions)"

echo "== the record cannot answer: a project spawn of a name the exception list does not cover is refused (exit 6, no pane); an exempt name, SALA_AGENT_CHECK=off and a box with no stackshot are not"
mkrec 5 "$REC"; S0=$(sessions)
recbreak() {  # <how> → the record the checks read, broken that way
    case "$1" in
        missing) rm -f "$SALA_PROJECT_RECORD" ;;
        stale) mkrec 3600 "$REC" ;;
        garbage) echo '{"schema": 1, "proj' > "$SALA_PROJECT_RECORD" ;;
        schema2) mkrec 5 "$REC"; sed -i 's/"schema": 1/"schema": 2/' "$SALA_PROJECT_RECORD" ;;
        nogenerated) mkrec 5 "$REC"; sed -i 's/"generated": "[^"]*", //' "$SALA_PROJECT_RECORD" ;;
    esac
}
declare -A WHY=([missing]="no project record at" [stale]="stale" [garbage]="unreadable" [schema2]="not schema 1" [nogenerated]="unreadable")
for how in missing stale garbage schema2 nogenerated; do
    recbreak "$how"
    run gamma-rec-main --project projects/foo --role front --dry-run
    [ "$RC" = 6 ] && has "$OUT" "stackshot's project record cannot answer (" && has "$OUT" "${WHY[$how]}" && has "$OUT" "starts no pane" && has "$OUT" "retry when it is fresh" && has "$OUT" "SALA_AGENT_CHECK=off to start it unchecked" && ! has "$OUT" "[dry-run] would spawn" \
        && ok "record $how: a project spawn is refused (exit 6), no plan, the reason and the way out in the message" || bad "record $how: rc=$RC — $OUT"
    run gamma-rec-plain --dry-run
    if [ "$how" = missing ]; then   # no record and no client: a box with no stackshot at all has nothing to ask
        [ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn 'gamma-rec-plain'" && ok "record $how and no stackshot client: a plain spawn is not checked (a box with no stackshot)" || bad "plain, no stackshot: rc=$RC — $OUT"
    else
        [ "$RC" = 6 ] && has "$OUT" "stackshot's project record cannot answer (" && has "$OUT" "${WHY[$how]}" && ok "record $how: a plain spawn of a non-exempt name is refused too (exit 6)" || bad "plain record $how: rc=$RC — $OUT"
    fi
    run gamma-rec-test-x --project projects/foo --role front --dry-run
    [ "$RC" = 0 ] && has "$OUT" "not checked (a throwaway's name" && ok "record $how: a throwaway's name (*-test-*) is exempt: the plan passes" || bad "exempt, record $how: rc=$RC — $OUT"
    SALA_AGENT_CHECK=off run gamma-rec-main --project projects/foo --role front --dry-run
    [ "$RC" = 0 ] && has "$OUT" "not checked (SALA_AGENT_CHECK=off)" && ok "record $how: SALA_AGENT_CHECK=off starts it unchecked, as the message says" || bad "check off, record $how: rc=$RC — $OUT"
done
mkrec 5 '{"projects/bar": {"gamma-bar-main": [true, "bar main"]}}'
run gamma-rec-main --project projects/foo --role front --dry-run
[ "$RC" = 6 ] && has "$OUT" "has no project projects/foo" && ok "a fresh record with no such project: no answer for it (exit 6), never 'no page' (exit 4) and never a page asked" || bad "no such project: rc=$RC — $OUT"
mkrec 5 "$REC"
[ "$(sessions)" = "$S0" ] && ok "none of these made a session" || bad "sessions: $(sessions) (was $S0)"
rebuild_rec

echo "== not listed: exit 3, the register command (no page edit), nobody messaged"
run gamma-foo-main --project projects/foo --role front --dry-run
[ "$RC" = 3 ] && has "$OUT" "'gamma-foo-main' is not on the agents map of projects/foo" && ok "a front agent not listed: exit 3" || bad "unlisted front: rc=$RC — $OUT"
[ "$(sed -n '/^REGISTER: /,$p' <<< "$OUT" | grep -v '^   ' | paste -sd'|' -)" = 'REGISTER: projects/foo|python3 '"$ROOT"'/lib/stackshot_form.py run ~/stackshot/stackshot/fleet/client.py post project-agent projects/foo gamma-foo-main --role <role> --front --mandate "<one line>"' ] && ok "stdout: REGISTER: projects/foo, then the post project-agent command (project, name, role, --front, the mandate placeholder)" || bad "block: $OUT"
noaddpage "$OUT" && has "$OUT" "Register it, then spawn again: python3 $LIB_STACKSHOT_FORM_PY run ~/stackshot/stackshot/fleet/client.py post project-agent projects/foo gamma-foo-main" && ok "the refusal names only the register command: no ADD-TO-PAGE, no YAML block, no instruction to edit the page" || bad "page edit in the refusal: $OUT"
L77="Title: $(printf '%*s' 70 '' | tr ' ' x)"
run gamma-foo-worker --project projects/foo --role back --mandate "# $L77"$'\n'"second line" --dry-run
[ "$RC" = 3 ] && [ "$(sed -n '/^REGISTER: /,$p' <<< "$OUT" | grep -v '^   ' | sed -n 1p)" = "REGISTER: projects/foo" ] && cmdline "$OUT" | grep -q -- ' gamma-foo-worker --role <role> --back --mandate ' && noaddpage "$OUT" && ok "a back agent: the command says --back" || bad "back block: $OUT"
[ "$(cmdline "$OUT")" = "python3 $LIB_STACKSHOT_FORM_PY run ~/stackshot/stackshot/fleet/client.py post project-agent projects/foo gamma-foo-worker --role <role> --back --mandate \"${L77:0:70}\"" ] && ok "the mandate line: the heading's # stripped, cut to 70 characters, double-quoted as the command's --mandate" || bad "value: '$(cmdline "$OUT")'"
[ -n "$(cmdline "$OUT")" ] && grep -qF "run ~/stackshot/stackshot/fleet/client.py post project-agent " <<< "$(cmdline "$OUT")" && ! grep -qE "python3 [^ ]+ post project-agent" <<< "$(cmdline "$OUT")" && ok "the REGISTER command runs through the key wrapper (run <client> post ...), not the bare client" || bad "REGISTER command is bare: $(cmdline "$OUT")"
K75=$(python3 -c 'print("あ"*75)')
run gamma-foo-k --project projects/foo --role back --mandate "$K75" --dry-run
V=$(cmdline "$OUT" | sed 's/.* --mandate "\(.*\)"$/\1/'); [ "$RC" = 3 ] && [ "$(python3 -c 'import sys; print(len(sys.argv[1]))' "$V")" = 70 ] && [ "$V" = "${K75:0:70}" ] && ok "a Japanese line is cut at 70 characters, never mid-character" || bad "korean: '$V'"
run gamma-foo-d --project projects/foo --role back --mandate "- a list item" --dry-run; [ "$(cmdline "$OUT" | sed 's/.* --mandate //')" = '"- a list item"' ] && ok "a leading dash: kept inside the quotes" || bad "dash: $OUT"
run gamma-foo-p --project projects/foo --role back --mandate "watch the queue" --dry-run; [ "$(cmdline "$OUT" | sed 's/.* --mandate //')" = '"watch the queue"' ] && ok "a plain line: in double quotes" || bad "plain: $OUT"
run gamma-foo-q --project projects/foo --role back --mandate 'say "hi" to $HOME and `id`' --dry-run
Q=$(cmdline "$OUT" | sed 's/.* --mandate //'); [ "$RC" = 3 ] && [ "$Q" = '"say \"hi\" to \$HOME and \`id\`"' ] && [ "$(eval "printf %s $Q")" = 'say "hi" to $HOME and `id`' ] && ok "a quote, a dollar sign and a backtick in the mandate: escaped, the shell reads the original back and runs nothing" || bad "shell-special: '$Q'"
SALA_SPAWN_REGISTER="$HOME/fake-register \"\$@\"" run gamma-foo-hooked --project projects/foo --role front --dry-run
[ "$RC" = 3 ] && has "$OUT" "REGISTER: projects/foo" && ok "with a register hook configured: refused with the command (the hook registers once the session exists)" || bad "hook+unlisted: rc=$RC — $OUT"
list projects/bar gamma-foo-main "another page's agent"
run gamma-foo-main --project projects/foo --role front --dry-run; [ "$RC" = 3 ] && has "$OUT" "REGISTER: projects/foo" && ok "listed on another page (projects/bar): not on this one — refused with the command" || bad "other page: rc=$RC — $OUT"
unlist gamma-foo-main
run orphan-x --project projects/foo --role front --dry-run; [ "$RC" = 3 ] && has "$OUT" "REGISTER: projects/foo" && ok "a name on no project of the record: not on this one: refused with the command (exit 3)" || bad "orphan: rc=$RC — $OUT"
[ -z "$(sessions)" ] && [ ! -f "$HOME/reg-args.txt" ] && [ ! -r "$SALA_LANES" ] && ok "none of the refusals made a session, called the hook or wrote a lane row" || bad "sessions: $(sessions) reg: $(slurp "$HOME/reg-args.txt")"
# a session with no agent role (--role none): on no agents map, stackshot is not asked, the row is marked, the start folder is $HOME
run gamma-foo-sess --project projects/foo --role none --dry-run
[ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn 'gamma-foo-sess' as a session with no agent role, named after projects/foo" && ! has "$OUT" "REGISTER:" && ! has "$OUT" "[dry-run] register:" && ok "--role none: the plan names no agent role, asks no register, needs no listing" || bad "role none dry run: rc=$RC — $OUT"
has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ! has "$OUT" "$BACKD" && ok "--role none: it starts in \$HOME, not in SALA_BACK_CWD ($BACKD)" || bad "role none cwd: $OUT"
list projects/foo gamma-foo-listed "a listed agent"
run gamma-foo-listed --project projects/foo --role none --dry-run
[ "$RC" != 0 ] && has "$OUT" "'gamma-foo-listed' is on a project's agents map" && has "$OUT" "a session with no agent role takes a name the record does not list" && ok "--role none on a name the record lists as an agent: refused with the record's reason" || bad "role none listed: rc=$RC — $OUT"
unlist gamma-foo-listed
run gamma-foo-sess --project projects/foo --role none --surface sala --dry-run
[ "$RC" = 1 ] && has "$OUT" "--surface sala conflicts with --role none" && ! has "$OUT" "[dry-run]" && ok "--role none --surface sala: refused (exit 1), nothing planned" || bad "role none surface sala: rc=$RC — $OUT"
run gamma-foo-sess --project projects/foo --role none --surface slack --dry-run
[ "$RC" = 1 ] && has "$OUT" "a slack agent is a front agent" && ok "--role none --surface slack: refused as before" || bad "role none surface slack: rc=$RC — $OUT"
# a record that cannot answer is no answer: the listed-name check fails closed (exit 6, no pane), as every other project spawn does; SALA_AGENT_CHECK=off is the one way past
for how in missing stale garbage; do
    recbreak "$how"
    run gamma-foo-sess --project projects/foo --role none --dry-run
    [ "$RC" = 6 ] && has "$OUT" "stackshot's project record cannot answer" && has "$OUT" "a session with no agent role must not take that name" && ok "--role none with a $how project record: refused (exit 6), not started on a guess" || bad "role none $how record: rc=$RC — $OUT"
    SALA_AGENT_CHECK=off run gamma-foo-sess --project projects/foo --role none --dry-run
    [ "$RC" = 0 ] && ok "--role none with a $how record and SALA_AGENT_CHECK=off: goes through" || bad "role none $how, check off: rc=$RC — $OUT"
done
rebuild_rec
SALA_AGENT_CHECK=off run gamma-foo-main --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "not checked (SALA_AGENT_CHECK=off)" && ok "SALA_AGENT_CHECK=off: the record is not read, the dry run says so" || bad "check off: rc=$RC — $OUT"

echo "== listed: the dry run passes and makes, records and calls nothing; a name already live is refused with no message"
list projects/foo gamma-foo-main "Rowan's contact for foo"
run gamma-foo-main --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn 'gamma-foo-main' as a front agent of projects/foo (on its agents map: Rowan's contact for foo) on the Ultra lane" && has "$OUT" "[dry-run] mandate: none" && has "$OUT" "nothing made, recorded or typed" && ok "listed, front, no mandate: the plan" || bad "dry run: rc=$RC — $OUT"
NOPE="$HOME/nope.md"   # the plan line shows the first 70 characters of the mandate, so a long HOME shortens it
run gamma-foo-main --project projects/foo --role front --lane subscription-1 --mandate "$NOPE" --dry-run
[ "$RC" = 0 ] && has "$OUT" "on the Ultra lane (recorded)" && has "$OUT" "[dry-run] mandate: the text typed as the first message: ${NOPE:0:70}" && [ ! -r "$SALA_LANES" ] && ok "--lane subscription-1 --dry-run: the lane named as recorded, no row written; --mandate of no such file is text" || bad "dry lane: rc=$RC — $OUT / $(slurp "$SALA_LANES")"
[ -z "$(sessions)" ] && [ ! -f "$HOME/reg-args.txt" ] && [ ! -f "$SALA_SIDECAR" ] && ok "the dry runs made no session, no pane-map row, no hook call" || bad "sessions: $(sessions)"
run --project projects/foo --role front --dry-run; [ "$RC" = 0 ] && has "$OUT" "would spawn 'gamma-foo-main'" && ok "no NAME with --project: the suggested name (gamma-foo-main) is used" || bad "no name: rc=$RC — $OUT"
tmux new-session -d -s gamma-foo-taken "sleep 300"
run gamma-foo-taken --project projects/foo --role front --dry-run
[ "$RC" = 1 ] && has "$OUT" "tmux session 'gamma-foo-taken' already exists" && ok "a tmux session of the name: refused (nothing asked)" || bad "live tmux: rc=$RC — $OUT"
tmux kill-session -t =gamma-foo-taken
tmux new-session -d -s other-pane -c "$HOME" -e FAKE_SESSION_ID="$(uuid 9)" -e FAKE_NAME=gamma-foo-live -e FAKE_LOG="$FAKE_LOG"; tmux send-keys -t other-pane 'claude' Enter
fake_up gamma-foo-live || bad "the fake under gamma-foo-live did not come up"
run gamma-foo-live --project projects/foo --role front --dry-run
[ "$RC" = 1 ] && has "$OUT" "'gamma-foo-live' is already the name of a live session" && ok "a running claude registered under the name (another pane): refused" || bad "live registry: rc=$RC — $OUT"
tmux kill-session -t =other-pane

echo "== --suggest-name: the convention the pages follow (a suggestion the web form shows, not a check)"
run --suggest-name --project projects/demo-docs --role front --new; [ "$RC" = 0 ] && [ "$OUT" = demo-docs-main ] && ok "projects/demo-docs front, a new project (--new) → demo-docs-main" || bad "suggest demo: $OUT"
run --suggest-name --project example/ops --role back; [ "$RC" = 0 ] && grep -qE '^example-ops-[a-z]+$' <<< "$OUT" && ok "example/ops back → example-ops-<word> ($OUT)" || bad "suggest example: $OUT"
run --suggest-name --project projects/harbor-room-b --role front --new; [ "$RC" = 0 ] && [ "$OUT" = gamma-harbor-room-b-main ] && ok "projects/harbor-room-b front, a new project → gamma-harbor-room-b-main" || bad "suggest harbor: $OUT"
run --suggest-name --project projects/harbor-room-b --role front; [ "$RC" = 0 ] && grep -qE '^gamma-harbor-room-b-[a-z]+$' <<< "$OUT" && [ "$OUT" != gamma-harbor-room-b-main ] && ok "the same without --new and with no project record: a word, never -main ($OUT)" || bad "suggest no record: rc=$RC — $OUT"
run --suggest-name --project projects/foo; [ "$RC" = 1 ] && ok "--suggest-name without --role: refused" || bad "suggest no role: rc=$RC — $OUT"

echo "== --suggest-name never names a taken name; -main only for a project with no agent yet; the prefix is the project record's"
# projects/wiki: its agents are wiki-*, and the page key alone would say gamma-wiki (the wrong prefix)
SUGREC="$HOME/sugg-record.json"
python3 - "$SUGREC" <<'PY'
import datetime, json, sys
def ag(front): return {"front": front, "role": "x", "mandate_line": "m"}
P = {"projects/wiki": {"wiki-main": ag(True), "wiki-builder": ag(False), "wiki-hosting": ag(False)},
     "projects/empty": {}, "example/duo": {"example-duo-builder": ag(False), "example-duo-librarian": ag(False)}, "example/solo": {"example-solo-builder": ag(False)},
     "projects/empty2": {}, "projects/other": {"gamma-empty2-main": ag(True)},
     "projects/full": {"gamma-full-main": ag(True), **{f"gamma-full-{w}": ag(False) for w in ("fox", "lark", "wren", "moss", "ember")}}}
projects = {f"prj_{i:08x}": {"id": f"prj_{i:08x}", "key": k, "keeper": "k", "agents": a} for i, (k, a) in enumerate(P.items(), 1)}
json.dump({"schema": 1, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "projects": projects,
           "by_key": {p["key"]: i for i, p in projects.items()}}, open(sys.argv[1], "w"))
PY
sugg() { SALA_PROJECT_RECORD="$SUGREC" run --suggest-name "$@"; }
bad_n=0; for i in $(seq 1 12); do sugg --project projects/wiki --role front; { [ "$RC" = 0 ] && grep -qE '^wiki-[a-z]+$' <<< "$OUT" && [ "$OUT" != wiki-main ]; } || bad_n=$((bad_n+1)); done
[ "$bad_n" = 0 ] && ok "projects/wiki front (it has agents): wiki-<word>, the record's prefix (not gamma-wiki), never -main, 12 runs" || bad "wiki front: $bad_n of 12 wrong, last: rc=$RC — $OUT"
sugg --project projects/wiki --role back; [ "$RC" = 0 ] && grep -qE '^wiki-[a-z]+$' <<< "$OUT" && ok "projects/wiki back: wiki-<word> ($OUT)" || bad "wiki back: rc=$RC — $OUT"
sugg --project projects/empty --role front; [ "$RC" = 0 ] && [ "$OUT" = gamma-empty-main ] && ok "a project with no agent yet: its first front agent is -main (gamma-empty-main)" || bad "empty front: rc=$RC — $OUT"
sugg --project projects/empty --role back; [ "$RC" = 0 ] && grep -qE '^gamma-empty-[a-z]+$' <<< "$OUT" && [ "$OUT" != gamma-empty-main ] && ok "a back agent is never -main ($OUT)" || bad "empty back: rc=$RC — $OUT"
tmux new-session -d -s gamma-empty-main "sleep 300"
sugg --project projects/empty --role front; [ "$RC" = 0 ] && grep -qE '^gamma-empty-[a-z]+$' <<< "$OUT" && [ "$OUT" != gamma-empty-main ] && ok "-main live as a tmux session: a word instead ($OUT)" || bad "empty front, main live: rc=$RC — $OUT"
tmux kill-session -t =gamma-empty-main
sugg --project projects/empty2 --role front; [ "$RC" = 0 ] && grep -qE '^gamma-empty2-[a-z]+$' <<< "$OUT" && [ "$OUT" != gamma-empty2-main ] && ok "-main listed on another project's agents map: a word instead ($OUT)" || bad "empty2 front: rc=$RC — $OUT"
sugg --project example/duo --role front; [ "$RC" = 0 ] && grep -qE '^example-duo-[a-z]+$' <<< "$OUT" && ok "no -main agent: the prefix all its agents share (example-duo)" || bad "duo: rc=$RC — $OUT"
sugg --project example/solo --role back; [ "$RC" = 0 ] && grep -qE '^example-solo-[a-z]+$' <<< "$OUT" && ok "one agent (example-solo-builder): its role part is cut (example-solo)" || bad "solo: rc=$RC — $OUT"
tmux new-session -d -s gamma-full-heron "sleep 300"; tmux new-session -d -s gamma-full-otter "sleep 300"
seen=""; bad_n=0; for i in $(seq 1 30); do sugg --project projects/full --role back; seen="$seen $OUT"; case "$OUT" in gamma-full-fox|gamma-full-lark|gamma-full-wren|gamma-full-moss|gamma-full-ember|gamma-full-heron|gamma-full-otter|gamma-full-main) bad_n=$((bad_n+1));; esac; done
[ "$bad_n" = 0 ] && ok "30 suggestions for a project with agents fox lark wren moss ember (map) and heron otter (tmux): none of them taken" || bad "taken words suggested ($bad_n):$seen"
tmux kill-session -t =gamma-full-heron; tmux kill-session -t =gamma-full-otter
SALA_PROJECT_RECORD="$SUGREC" run --suggest-name --project projects/newthing --role front --prefix demo-newthing --new
[ "$RC" = 0 ] && [ "$OUT" = demo-newthing-main ] && ok "--new --prefix on a project the record does not know: <prefix>-main" || bad "prefix new: rc=$RC — $OUT"
SALA_PROJECT_RECORD="$SUGREC" run --suggest-name --project projects/newthing --role front --prefix demo-newthing
[ "$RC" = 0 ] && grep -qE '^demo-newthing-[a-z]+$' <<< "$OUT" && [ "$OUT" != demo-newthing-main ] && ok "…without --new the unknown project gets a word, not -main ($OUT)" || bad "unknown, no --new: rc=$RC — $OUT"
tmux new-session -d -s demo-newthing-main "sleep 300"
SALA_PROJECT_RECORD="$SUGREC" run --suggest-name --project projects/newthing --role front --prefix demo-newthing --new
[ "$RC" = 0 ] && grep -qE '^demo-newthing-[a-z]+$' <<< "$OUT" && [ "$OUT" != demo-newthing-main ] && ok "…and a word when that -main is a live session ($OUT)" || bad "prefix new, taken: rc=$RC — $OUT"
tmux kill-session -t =demo-newthing-main
SALA_PROJECT_RECORD="$SUGREC" run --suggest-name --project projects/wiki --role front --prefix wk
[ "$RC" = 0 ] && grep -qE '^wk-[a-z]+$' <<< "$OUT" && ok "--prefix wins over the record's prefix ($OUT)" || bad "prefix over record: rc=$RC — $OUT"
SALA_PROJECT_RECORD=/nonexistent run --suggest-name --project projects/wiki --role front; [ "$RC" = 0 ] && grep -qE '^gamma-wiki-[a-z]+$' <<< "$OUT" && [ "$OUT" != gamma-wiki-main ] && ok "no record: the page key's convention for the prefix, but a word, never -main ($OUT)" || bad "no record: rc=$RC — $OUT"
SALA_PROJECT_RECORD=/nonexistent run --suggest-name --project projects/wiki --role front --new; [ "$RC" = 0 ] && [ "$OUT" = gamma-wiki-main ] && ok "no record and --new: gamma-wiki-main" || bad "no record, new: rc=$RC — $OUT"
python3 - "$SUGREC" "$HOME/sugg-stale.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["generated"] = "2020-01-01T00:00:00Z"; json.dump(d, open(sys.argv[2], "w"))
PY
SALA_PROJECT_RECORD="$HOME/sugg-stale.json" run --suggest-name --project projects/empty --role front; [ "$RC" = 0 ] && grep -qE '^gamma-empty-[a-z]+$' <<< "$OUT" && [ "$OUT" != gamma-empty-main ] && ok "a stale record (2020) is no ground for -main: a word ($OUT)" || bad "stale record: rc=$RC — $OUT"
# the real spawn with no NAME keeps the older rule: a front is <prefix>-main (the record's prefix when it knows the project), a back agent a word
SALA_PROJECT_RECORD="$SUGREC" run --project projects/wiki --role front --dry-run; [ "$RC" = 0 ] && has "$OUT" "would spawn 'wiki-main'" && ok "a real spawn with no NAME, front, project with agents: wiki-main (the older rule, the record's prefix), not a word that is off the map" || bad "real front, no name: rc=$RC — $OUT"
SALA_PROJECT_RECORD=/nonexistent run --project projects/foo --role front --dry-run; [ "$RC" = 6 ] && has "$OUT" "stackshot's project record cannot answer" && has "$OUT" "'gamma-foo-main'" && ok "a real spawn with no NAME and no record: gamma-foo-main is the name, and the record cannot answer for it: exit 6, no pane (it fails closed)" || bad "real front, no record: rc=$RC — $OUT"
SALA_AGENT_CHECK=off SALA_PROJECT_RECORD=/nonexistent run --project projects/foo --role front --dry-run; [ "$RC" = 0 ] && has "$OUT" "would spawn 'gamma-foo-main'" && ok "the same with SALA_AGENT_CHECK=off: gamma-foo-main, unchecked" || bad "real front, no record, check off: rc=$RC — $OUT"
# --prefix long: -main needs room (prefix + 5 <= 48), the number fallback leaves no double dash
long="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"  # 45 characters: 45 + 5 > 48
SALA_PROJECT_RECORD=/nonexistent run --suggest-name --project projects/newthing --role front --prefix "$long" --new; [ "$RC" = 0 ] && grep -qE '^a+-[a-z]+$' <<< "$OUT" && [ "${#OUT}" -le 48 ] && ok "a prefix with no room for -main (45 + 5 > 48): a word ($OUT)" || bad "long prefix: rc=$RC — $OUT"
run --suggest-name --side --project projects/foo --new; [ "$RC" = 1 ] && has "$OUT" "--new goes with --suggest-name" && ok "--new with --side is refused" || bad "new side: rc=$RC — $OUT"
run gamma-foo-main --project projects/foo --role front --new --dry-run; [ "$RC" = 1 ] && has "$OUT" "--new goes with --suggest-name" && ok "--new without --suggest-name is refused" || bad "new alone: rc=$RC — $OUT"
run --suggest-name --project projects/foo --role front --prefix "Bad Prefix"; [ "$RC" = 1 ] && has "$OUT" "--prefix takes lowercase letters" && ok "a bad --prefix is refused" || bad "bad prefix: rc=$RC — $OUT"
run gamma-foo-main --project projects/foo --role front --prefix gamma-foo --dry-run; [ "$RC" = 1 ] && has "$OUT" "--prefix goes with --suggest-name" && ok "--prefix without --suggest-name is refused" || bad "prefix alone: rc=$RC — $OUT"

echo "== the spawn of a front agent with a file mandate (relative path): the orientation line typed with the marker, waiting for a confirmation; no hook → the page's line is the record"
printf '# Foo main\n\nthe mandate body\n' > "$HOME/m1.md"
fakeenv "$(uuid 11)" gamma-foo-main
OUT=$(cd "$HOME" && "$SALA" spawn gamma-foo-main --project projects/foo --role front --mandate m1.md --cwd "$HOME" 2>&1); RC=$?
[ "$RC" = 0 ] && has "$OUT" "✅ spawned 'gamma-foo-main'" && has "$OUT" "project : projects/foo — front agent (on its agents map: Rowan's contact for foo)" && tmux has-session -t =gamma-foo-main 2>/dev/null && ok "spawned: exit 0, the session up, the project line" || { bad "front spawn: rc=$RC — $OUT"; }
# the four typed-line waits below are 120 half-seconds, deadlines only (a held wait returns at once): on a CI runner none of these lines ever came
# typed_ctx prints the fake's state, stdin and pane (tests/lib.sh typed_diag) so the next failing log says why
waitfor "grep -qF \"$(uuid 11) $SALA_MSG_MARK Read $HOME/m1.md in full — that is your mandate for this session.\" '$TYPED'" 120 && ok "the orientation line: typed with the marker, the mandate's ABSOLUTE path (m1.md given relative to where spawn ran)" || bad "typed: $(typed_ctx "$TYPED" "$(uuid 11)")"
grep "^$(uuid 11) " "$TYPED" | grep -qF "Do not act on it until I confirm." && ok "a front agent waits for a confirmation" || bad "confirm wording: $(typed_ctx "$TYPED" "$(uuid 11)")"
[ "$(grep "^$(uuid 11) " "$TYPED" | grep -v "^$(uuid 11) /rename gamma-foo-main$" | grep -vcF "$(uuid 11) $SALA_MSG_MARK ")" = 0 ] && ok "every other line typed into it was a slash command (nothing of sala's passes as Rowan's)" || bad "typed into gamma-foo-main: $(typed_ctx "$TYPED" "$(uuid 11)")"
grep -q "^gamma-foo-main	$(uuid 11)	" "$SALA_SIDECAR" 2>/dev/null && ok "the pane map has its row (a reboot brings it back)" || bad "pane map: $(slurp "$SALA_SIDECAR")"
[ -z "$(lane_row gamma-foo-main)" ] && has "$OUT" "lane    : subscription-1 (the default;" && ok "no --lane: no lane row, the default named" || bad "lane: '$(lane_row gamma-foo-main)' — $OUT"
has "$OUT" "register: no hook configured (SALA_SPAWN_REGISTER) — the line on projects/foo is the record" && grep -q "spawn gamma-foo-main: spawn-register: no hook configured (SALA_SPAWN_REGISTER); front agent of projects/foo, mandate $HOME/m1.md" "$SPAWNLOG" && [ ! -f "$HOME/reg-args.txt" ] \
    && ok "no register hook (the default): the no-op said and logged, nothing run" || bad "register default: $OUT / $(<"$SPAWNLOG")"
has "$OUT" "mandate : $HOME/m1.md (waits for a confirmation)" && ok "the report names the mandate file" || bad "report: $OUT"

echo "== the spawn of a back agent with a file mandate and --lane subscription-1: starts on it (nobody confirms), the lane row recorded, the register hook's arguments and environment"
list projects/foo gamma-foo-worker "the queue's worker"; printf 'Worker: do the work\nmore\n' > "$HOME/m2.md"
fakeenv "$(uuid 12)" gamma-foo-worker
SALA_SPAWN_REGISTER="\"$HOME/fake-register\" \"\$@\"" run gamma-foo-worker --project projects/foo --role back --mandate "$HOME/m2.md" --lane subscription-1 --cwd "$HOME"
[ "$RC" = 0 ] && has "$OUT" "✅ spawned 'gamma-foo-worker'" && tmux has-session -t =gamma-foo-worker 2>/dev/null && ok "spawned: exit 0, the session up" || bad "back spawn: rc=$RC — $OUT"
waitfor "grep -qF \"$(uuid 12) $SALA_MSG_MARK Read $HOME/m2.md in full\" '$TYPED'" 120 && grep "^$(uuid 12) " "$TYPED" | grep -qF "Then start on it; nobody is waiting to confirm." && ok "a back agent's orientation line: starts on it, nobody is waiting to confirm (--role back implies --no-confirm)" || bad "back typed: $(typed_ctx "$TYPED" "$(uuid 12)")"
[ "$(lane_row gamma-foo-worker)" = subscription-1 ] && has "$OUT" "lane    : subscription-1 (recorded: every relaunch keeps it)" && ok "--lane subscription-1: the row recorded (every relaunch keeps it)" || bad "lane row: '$(lane_row gamma-foo-worker)' — $OUT"
[ "$(paste -sd'|' "$HOME/reg-args.txt" 2>/dev/null)" = "gamma-foo-worker|projects/foo|back|$HOME/m2.md" ] && ok "the hook's four arguments: name, page key, role, mandate file" || bad "reg args: $(slurp "$HOME/reg-args.txt")"
E=$(slurp "$HOME/reg-env.txt"); has "$E" "SALA_SPAWN_NAME=gamma-foo-worker" && has "$E" "SALA_SPAWN_PROJECT=projects/foo" && has "$E" "SALA_SPAWN_ROLE=back" && has "$E" "SALA_SPAWN_MANDATE_FILE=$HOME/m2.md" && has "$E" "SALA_SPAWN_MANDATE_LINE=Worker: do the work" \
    && has "$E" "SALA_SPAWN_UUID=$(uuid 12)" && has "$E" "SALA_SPAWN_LANE=subscription-1" && ok "its environment: SALA_SPAWN_NAME/PROJECT/ROLE/MANDATE_FILE/MANDATE_LINE/UUID/LANE" || bad "reg env: $E"
has "$OUT" "register: the hook ran (SALA_SPAWN_REGISTER)" && grep -q "spawn gamma-foo-worker: spawn-register: the hook ran" "$SPAWNLOG" && ok "the hook's run said and logged" || bad "hook ran: $OUT"
grep -q "^gamma-foo-worker	$(uuid 12)	" "$SALA_SIDECAR" && ok "the pane map has its row" || bad "pane map: $(<"$SALA_SIDECAR")"
sreg() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); r=[x for x in d["sessions"].values() if x["name"]==sys.argv[2]]; print(len(r), r[0]["project"], r[0]["role"], r[0]["lane"], r[0]["transcripts"][0]["id"])' "$SALA_SESSIONS_FILE" "$1" 2>&1; }
[ "$(sreg gamma-foo-main)" = "1 projects/foo front None $(uuid 11)" ] && [ "$(sreg gamma-foo-worker)" = "1 projects/foo back subscription-1 $(uuid 12)" ] && ok "the session registry's rows carry project, role and the recorded lane (board#33, phase 1)" || bad "registry: $(sreg gamma-foo-main) / $(sreg gamma-foo-worker)"

echo "== the spawn of a front agent with a text mandate (--prompt) and a failing hook: the text typed as the first message, the hook's failure one ⚠ line, the spawn done"
list projects/foo gamma-foo-press "press"; rm -f "$HOME/reg-args.txt" "$HOME/reg-env.txt"; touch "$HOME/reg-fail"
fakeenv "$(uuid 13)" gamma-foo-press
# a claude.ai login file and an API that refuses the connection: the title step (rc --titles, lib/spawn.sh THE CLAUDE.AI TITLE) fails, and that is one warning line
mkdir -p "$HOME/.claude"; printf '{"claudeAiOauth":{"accessToken":"example-token-not-real"}}\n' > "$HOME/.claude/.credentials.json"
SALA_ANTHROPIC_API="http://127.0.0.1:1" SALA_SPAWN_REGISTER="\"$HOME/fake-register\" \"\$@\"" run gamma-foo-press --project projects/foo --role front --prompt "hello: there" --cwd "$HOME"
rm -f "$HOME/reg-fail" "$HOME/.claude/.credentials.json"
[ "$RC" = 0 ] && [ "$(grep -c 'the claude.ai title was not set' <<< "$OUT")" = 1 ] && has "$OUT" "sala rc --titles --apply --only gamma-foo-press retries it" && ! has "$OUT" "example-token-not-real" && ok "a title step that fails (claude.ai unreachable): one warning line, no token, the spawn still done" || bad "title warning: rc=$RC — $OUT"
[ "$RC" = 0 ] && has "$OUT" "✅ spawned 'gamma-foo-press'" && tmux has-session -t =gamma-foo-press 2>/dev/null && grep -q "^gamma-foo-press	$(uuid 13)	" "$SALA_SIDECAR" && ok "spawned and mapped: exit 0 although the hook failed" || bad "press spawn: rc=$RC — $OUT"
waitfor "grep -qxF \"$(uuid 13) $SALA_MSG_MARK hello: there\" '$TYPED'" 120 && ok "the text mandate typed as the first message, with the marker, one line" || bad "press typed: $(typed_ctx "$TYPED" "$(uuid 13)")"
has "$OUT" "⚠ register: the hook exited 7 (SALA_SPAWN_REGISTER; its output: $SPAWNLOG) — the session is up; register it by hand" && has "$OUT" "mandate : typed as the first message" && ok "the failing hook: one ⚠ line naming the exit code and the log; the session is up" || bad "hook fail: $OUT"
[ "$(paste -sd'|' "$HOME/reg-args.txt")" = "gamma-foo-press|projects/foo|front|" ] && has "$(<"$HOME/reg-env.txt")" "SALA_SPAWN_MANDATE_LINE=hello: there" && has "$(<"$HOME/reg-env.txt")" "SALA_SPAWN_MANDATE_FILE=" && ok "a text mandate: the hook's file argument empty, the line in SALA_SPAWN_MANDATE_LINE" || bad "reg: $(cat "$HOME/reg-args.txt" "$HOME/reg-env.txt")"

echo "== the start directory: a back agent with no --cwd starts in the background brief's directory; --cwd wins; a front agent, a plain spawn and a side session keep \$HOME; a missing directory is refused"
BACKD=$(cd "$BACKD" && pwd -P); OTHERD="$HOME/other-dir"; mkdir -p "$OTHERD"; OTHERD=$(cd "$OTHERD" && pwd -P)
list projects/foo gamma-foo-cwd "cwd test"
run gamma-foo-cwd --project projects/foo --role back --mandate "work" --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $BACKD, model" && ok "back, no --cwd: the dry run shows the background brief's directory ($BACKD)" || bad "back dry: rc=$RC — $OUT"
run gamma-foo-cwd --project projects/foo --role back --mandate "work" --cwd "$OTHERD" --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $OTHERD, model" && ok "back with --cwd: the dry run shows the directory given" || bad "back --cwd dry: rc=$RC — $OUT"
run gamma-foo-cwd --project projects/foo --role back --mandate "work" --cwd "$HOME" --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ok "back with --cwd \$HOME: an explicit --cwd wins even when it is \$HOME" || bad "back --cwd home dry: rc=$RC — $OUT"
list projects/foo gamma-foo-fr "front cwd"
run gamma-foo-fr --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ok "front, no --cwd: \$HOME as before" || bad "front dry: rc=$RC — $OUT"
list projects/foo orphan-cwd "a plain spawn" back
run orphan-cwd --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ok "a plain spawn, no --cwd: \$HOME as before" || bad "plain dry: rc=$RC — $OUT"
SALA_BACK_CWD="$HOME/no-such-brief-dir" run gamma-foo-cwd --project projects/foo --role back --mandate "work" --dry-run
[ "$RC" != 0 ] && has "$OUT" "does not exist here: $HOME/no-such-brief-dir" && has "$OUT" "SALA_BACK_CWD" && ! has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ok "SALA_BACK_CWD set but missing: the spawn is refused and the message names the directory (no quiet start in \$HOME)" || bad "missing dir: rc=$RC — $OUT"
[ -z "$($T list-sessions 2>/dev/null | grep gamma-foo-cwd)" ] && ok "the refused spawn made no session" || bad "a session exists after the refusal"
SALA_BACK_CWD="$HOME/no-such-brief-dir" run gamma-foo-cwd --project projects/foo --role back --mandate "work" --cwd "$OTHERD" --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $OTHERD, model" && ! has "$OUT" "does not exist here" && ok "the directory missing but --cwd given: --cwd wins, no refusal" || bad "missing dir + cwd: rc=$RC — $OUT"
SALA_BACK_CWD="$HOME/no-such-brief-dir" run gamma-foo-fr --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && ! has "$OUT" "does not exist here" && ok "the directory missing, a front agent: not looked at" || bad "missing dir front: rc=$RC — $OUT"
mkdir -p "$HOME/config-repo/roles/background"
OUT=$(env -u SALA_BACK_CWD "$SALA" spawn gamma-foo-cwd --project projects/foo --role back --mandate "work" --dry-run 2>&1); RC=$?
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ! has "$OUT" "does not exist here" && ok "SALA_BACK_CWD unset: \$HOME, even where a conventional config-repo directory exists" || bad "default dir: rc=$RC — $OUT"
rm -rf "$HOME/config-repo"
mkdir -p "$HOME/back-tilde"; OUT=$(SALA_BACK_CWD='~/back-tilde' "$SALA" spawn gamma-foo-cwd --project projects/foo --role back --mandate "work" --dry-run 2>&1); RC=$?
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME/back-tilde" && pwd -P), model" && ok "SALA_BACK_CWD with a leading ~ is the home directory's" || bad "tilde dir: rc=$RC — $OUT"
rmdir "$HOME/back-tilde"
fakeenv "$(uuid 15)" gamma-foo-cwd
run gamma-foo-cwd --project projects/foo --role back --mandate "work" --lane subscription-1
[ "$RC" = 0 ] && has "$OUT" "(cwd $BACKD)" && [ "$(tmux display -p -t gamma-foo-cwd:0 '#{pane_current_path}' 2>/dev/null)" = "$BACKD" ] && ok "a real back spawn: the pane's shell started in the brief's directory" || bad "real back: rc=$RC — $OUT / $(tmux display -p -t gamma-foo-cwd:0 '#{pane_current_path}' 2>&1)"
[ "$(awk -F'\t' -v n=gamma-foo-cwd '$1==n {print $4}' "$SALA_SIDECAR")" = "$BACKD" ] && ok "the pane map's cwd column records it (sala restore recreates the session there)" || bad "pane map: $(grep gamma-foo-cwd "$SALA_SIDECAR")"

echo "== the surface: a front agent that answers on Slack starts in the Slack brief's directory (SALA_SLACK_CWD); only a front agent; refusals name the key; no fallback"
SLACKD="$HOME/slack-brief"; mkdir -p "$SLACKD"; SLACKD=$(cd "$SLACKD" && pwd -P)
list projects/foo gamma-foo-sl "chat front"
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --project projects/foo --role front --surface slack --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $SLACKD, model" && has "$OUT" "as a front agent on the slack surface of projects/foo" && ok "front --surface slack, no --cwd: the dry run shows the Slack brief's directory and the surface" || bad "slack dry: rc=$RC — $OUT"
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --project projects/foo --role front --surface slack --cwd "$OTHERD" --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $OTHERD, model" && ok "--cwd given: it wins over SALA_SLACK_CWD" || bad "slack --cwd: rc=$RC — $OUT"
SALA_SLACK_CWD="$SLACKD" run gamma-foo-fr --project projects/foo --role front --surface sala --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ! has "$OUT" "slack" && ok "--surface sala: the default, \$HOME as before, no mention of Slack" || bad "sala dry: rc=$RC — $OUT"
SALA_SLACK_CWD="$SLACKD" run gamma-foo-fr --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ok "a front agent with no --surface ignores SALA_SLACK_CWD" || bad "no surface: rc=$RC — $OUT"
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --project projects/foo --role back --mandate "work" --surface slack --dry-run
[ "$RC" != 0 ] && has "$OUT" "a slack agent is a front agent" && ok "--surface slack with --role back is refused" || bad "slack back: rc=$RC — $OUT"
OUT=$(env -u SALA_SLACK_CWD "$SALA" spawn gamma-foo-sl --project projects/foo --role front --surface slack --dry-run 2>&1); RC=$?
[ "$RC" != 0 ] && has "$OUT" "SALA_SLACK_CWD" && has "$OUT" "not set" && ! has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ok "SALA_SLACK_CWD unset: refused, the message names the key (no start in \$HOME)" || bad "slack unset: rc=$RC — $OUT"
SALA_SLACK_CWD="" run gamma-foo-sl --project projects/foo --role front --surface slack --dry-run
[ "$RC" != 0 ] && has "$OUT" "SALA_SLACK_CWD" && ok "SALA_SLACK_CWD empty is unset" || bad "slack empty: rc=$RC — $OUT"
SALA_SLACK_CWD="$HOME/no-such-slack-dir" run gamma-foo-sl --project projects/foo --role front --surface slack --dry-run
[ "$RC" != 0 ] && has "$OUT" "does not exist here: $HOME/no-such-slack-dir" && has "$OUT" "SALA_SLACK_CWD" && ! has "$OUT" "cwd $(cd "$HOME" && pwd -P), model" && ok "SALA_SLACK_CWD naming a missing directory: refused, the message names the key and the directory" || bad "slack missing: rc=$RC — $OUT"
[ -z "$(tmux list-sessions 2>/dev/null | grep gamma-foo-sl)" ] && ok "a refused slack spawn made no session" || bad "a session exists after the refusal"
mkdir -p "$HOME/slack-tilde"; SALA_SLACK_CWD='~/slack-tilde' run gamma-foo-sl --project projects/foo --role front --surface slack --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $(cd "$HOME/slack-tilde" && pwd -P), model" && ok "SALA_SLACK_CWD with a leading ~ is the home directory's" || bad "slack tilde: rc=$RC — $OUT"
rmdir "$HOME/slack-tilde"
for v in telegram Slack ""; do
    SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --project projects/foo --role front --surface "$v" --dry-run
    [ "$RC" != 0 ] && has "$OUT" "--surface takes sala or slack" && ok "--surface '$v' is refused" || bad "surface '$v': rc=$RC — $OUT"
done
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --surface slack --dry-run
[ "$RC" != 0 ] && has "$OUT" "--surface goes with --project" && ok "--surface without --project and --role is refused" || bad "surface alone: rc=$RC — $OUT"
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --project projects/foo --surface slack --dry-run
[ "$RC" != 0 ] && ok "--surface with --project and no --role is refused" || bad "surface, no role: rc=$RC — $OUT"
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --side --fork-of gamma-foo-fr --surface slack --dry-run
[ "$RC" != 0 ] && has "$OUT" "--side takes no --surface" && ok "a side session takes no --surface" || bad "side surface: rc=$RC — $OUT"
unlist gamma-foo-sl
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --project projects/foo --role front --surface slack --dry-run
[ "$RC" = 3 ] && grep -qx 'python3 '"$ROOT"'/lib/stackshot_form.py run ~/stackshot/stackshot/fleet/client.py post project-agent projects/foo gamma-foo-sl --role sl --front --surface slack --mandate "<one line>"' <<< "$OUT" && ok "an unlisted slack agent: the register command it prints carries --surface slack" || bad "slack register: rc=$RC — $OUT"
run gamma-foo-sl --project projects/foo --role front --dry-run
[ "$RC" = 3 ] && ! has "$OUT" "--surface" && ok "an unlisted sala agent: the register command carries no --surface" || bad "sala register: rc=$RC — $OUT"
list projects/foo gamma-foo-sl "chat front"
fakeenv "$(uuid 61)" gamma-foo-sl
SALA_SLACK_CWD="$SLACKD" run gamma-foo-sl --project projects/foo --role front --surface slack --lane subscription-1
[ "$RC" = 0 ] && has "$OUT" "(cwd $SLACKD)" && has "$OUT" "slack surface" && [ "$(tmux display -p -t gamma-foo-sl:0 '#{pane_current_path}' 2>/dev/null)" = "$SLACKD" ] && ok "a real slack spawn: the pane's shell started in SALA_SLACK_CWD's directory" || bad "real slack: rc=$RC — $OUT / $(tmux display -p -t gamma-foo-sl:0 '#{pane_current_path}' 2>&1)"
[ "$(awk -F'\t' -v n=gamma-foo-sl '$1==n {print $4}' "$SALA_SIDECAR")" = "$SLACKD" ] && ok "the pane map's cwd column records it (revive and sala restore start it there)" || bad "slack pane map: $(grep gamma-foo-sl "$SALA_SIDECAR")"
sregf() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); r=[x for x in d["sessions"].values() if x["name"]==sys.argv[2] and x["state"]=="live"][0]; print(r["project"], r["role"], r.get(sys.argv[3], "<absent>"))' "$SALA_SESSIONS_FILE" "$1" "$2" 2>&1; }
[ "$(sregf gamma-foo-sl surface)" = "projects/foo front slack" ] && ok "the registry row carries surface: slack beside project and role" || bad "slack row: $(sregf gamma-foo-sl surface)"
[ "$(sregf gamma-foo-main surface)" = "projects/foo front <absent>" ] && [ "$(sregf gamma-foo-worker surface)" = "projects/foo back <absent>" ] && ok "a sala agent's row has no surface key" || bad "sala rows: $(sregf gamma-foo-main surface) / $(sregf gamma-foo-worker surface)"
OUT=$("$SALA" spawn --list 2>&1); RC=$?
[ "$RC" = 0 ] && grep -E '^gamma-foo-sl +' <<< "$OUT" | grep -q '\[slack\]$' && ! grep -E '^gamma-foo-main +' <<< "$OUT" | grep -q 'slack' && ok "spawn --list marks the slack agent [slack] at the end of its line and no other" || bad "spawn --list: rc=$RC — $OUT"
OUT=$("$SALA" sessions 2>&1)
grep -E '^[0-9a-f]{8} +gamma-foo-sl ' <<< "$OUT" | grep -q 'front \[slack\]' && ok "sessions marks it after the role" || bad "sessions: $OUT"
tmux kill-session -t gamma-foo-sl 2>/dev/null

echo "== the surface follows the project record, not the flag alone: a registered Slack agent spawned without --surface starts in the Slack brief's directory (what tag --auto lists it as)"
SURFREC="$HOME/surface-record.json"
# mksurf <json {agent name: [front, surface or ""]}> → a fresh record with one project, projects/foo. "" is NO surface field (absent: sala);
# "EMPTY" writes `"surface": ""` and "NULL" writes `"surface": null` (a present, empty value: refused, never read as sala)
mksurf() { python3 - "$1" > "$SURFREC" <<'PY'
import json, sys, datetime
spec = json.loads(sys.argv[1])
ags = {n: dict({"front": a[0], "role": n.rsplit("-", 1)[-1], "mandate_line": "m"}, **({"surface": {"EMPTY": "", "NULL": None}.get(a[1], a[1])} if a[1] else {})) for n, a in spec.items()}
t = datetime.datetime.now(datetime.timezone.utc)
print(json.dumps({"schema": 1, "generated": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "projects": {"prj_example": {"id": "prj_example", "key": "projects/foo", "agents": ags}}, "by_key": {"projects/foo": "prj_example"}}))
PY
}
mksurf '{"gamma-foo-rs": [true, "slack"], "gamma-foo-ra": [true, ""], "gamma-foo-rw": [false, ""], "gamma-foo-rb": [false, "slack"], "gamma-foo-rt": [true, "telegram"], "gamma-foo-re": [true, "EMPTY"], "gamma-foo-rn": [true, "NULL"]}'
HOMED=$(cd "$HOME" && pwd -P)
rsrun() { SALA_PROJECT_RECORD="$SURFREC" SALA_SLACK_CWD="$SLACKD" run "$@"; }
rsrun gamma-foo-rs --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $SLACKD, model" && has "$OUT" "as a front agent on the slack surface of projects/foo" && ok "a slack agent in the record, no --surface: the dry run starts it in the Slack brief's directory" || bad "record slack, no flag: rc=$RC — $OUT"
rsrun gamma-foo-rs --project projects/foo --role front --surface slack --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $SLACKD, model" && ok "the record and --surface slack agree: the Slack brief's directory" || bad "record slack, flag slack: rc=$RC — $OUT"
rsrun gamma-foo-rs --project projects/foo --role front --surface sala --dry-run
[ "$RC" != 0 ] && has "$OUT" "--surface sala conflicts" && has "$OUT" "surface slack" && ! has "$OUT" "[dry-run]" && ok "--surface sala against a slack entry is refused, the message names both values" || bad "flag sala vs slack: rc=$RC — $OUT"
rsrun gamma-foo-ra --project projects/foo --role front --surface slack --dry-run
[ "$RC" != 0 ] && has "$OUT" "--surface slack conflicts" && has "$OUT" "surface sala" && ok "--surface slack against an entry with no surface is refused, the message names both values" || bad "flag slack vs sala: rc=$RC — $OUT"
rsrun gamma-foo-ra --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $HOMED, model" && ! has "$OUT" "slack" && ok "an agent whose entry has no surface keeps \$HOME and no mention of Slack, even with SALA_SLACK_CWD set" || bad "record sala: rc=$RC — $OUT"
rsrun gamma-foo-rw --project projects/foo --role back --mandate work --dry-run
[ "$RC" = 0 ] && has "$OUT" "as a back agent of projects/foo" && ! has "$OUT" "slack" && ok "a back agent in the record is unchanged" || bad "record back: rc=$RC — $OUT"
rsrun gamma-foo-rs --project projects/foo --role back --mandate work --dry-run
[ "$RC" != 0 ] && ! has "$OUT" "[dry-run]" && ok "a slack entry spawned --role back is still refused" || bad "slack entry as back: rc=$RC — $OUT"
rsrun gamma-foo-rb --project projects/foo --role back --mandate work --dry-run
[ "$RC" != 0 ] && has "$OUT" "project record" && has "$OUT" "a slack agent is a front agent" && ! has "$OUT" "[dry-run]" && ok "a back entry the record calls slack: the spawn is refused, the message names the project record and says why" || bad "back+slack entry: rc=$RC — $OUT"
rsrun gamma-foo-rt --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "project record" && has "$OUT" "surface 'telegram'" && ! has "$OUT" "[dry-run]" && ok "an entry with a surface sala does not know: the spawn is refused, the message names the project record and the value" || bad "record telegram: rc=$RC — $OUT"
rsrun gamma-foo-rt --project projects/foo --role front --surface sala --dry-run
[ "$RC" != 0 ] && has "$OUT" "surface 'telegram'" && ok "... with --surface sala too" || bad "record telegram, flag sala: rc=$RC — $OUT"
rsrun gamma-foo-rt --project projects/foo --role front --cwd "$OTHERD" --dry-run
[ "$RC" != 0 ] && has "$OUT" "surface 'telegram'" && ok "... and with --cwd (the directory is not the question: the row would be refused by tag --auto)" || bad "record telegram, --cwd: rc=$RC — $OUT"
SALA_AGENT_CHECK=off rsrun gamma-foo-rt --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "surface 'telegram'" && ok "... and with SALA_AGENT_CHECK=off (the record is read either way)" || bad "record telegram, check off: rc=$RC — $OUT"
rsrun gamma-foo-rt --dry-run
[ "$RC" != 0 ] && has "$OUT" "surface 'telegram'" && ok "a bare spawn of such a name is refused too" || bad "bare telegram: rc=$RC — $OUT"
SALA_SESSIONS=off rsrun gamma-foo-rs --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $SLACKD, model" && ok "SALA_SESSIONS=off (registry writes off) does not stop the read of the record: a slack entry still starts in the Slack brief's directory" || bad "sessions off, record slack: rc=$RC — $OUT"
SALA_SESSIONS=off rsrun gamma-foo-ra --project projects/foo --role front --surface slack --dry-run
[ "$RC" != 0 ] && has "$OUT" "--surface slack conflicts" && ok "SALA_SESSIONS=off: the conflict with the record is refused as well" || bad "sessions off, conflict: rc=$RC — $OUT"
rsrun gamma-foo-re --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "project record" && has "$OUT" "empty surface: a surface is sala or slack" && ! has "$OUT" "[dry-run]" && ok "an entry with an explicit empty surface (\"\"): the spawn is refused, the message names the project record and the empty value" || bad "record empty: rc=$RC — $OUT"
rsrun gamma-foo-rn --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "empty surface" && ! has "$OUT" "[dry-run]" && ok "... and an explicit null surface is refused the same way" || bad "record null: rc=$RC — $OUT"
rsrun gamma-foo-re --project projects/foo --role front --surface sala --dry-run
[ "$RC" != 0 ] && has "$OUT" "empty surface" && ok "... with --surface sala too (an empty entry is not read as sala)" || bad "record empty, flag sala: rc=$RC — $OUT"
rsrun gamma-foo-re --dry-run
[ "$RC" != 0 ] && has "$OUT" "empty surface" && ok "... and a bare spawn of such a name is refused too" || bad "bare empty: rc=$RC — $OUT"
# a registry that cannot be read must not change the answer: the record alone places the name (it used to fall back to the flag and the default directory)
REGKEEP="$SALA_SESSIONS_FILE.keep"; cp "$SALA_SESSIONS_FILE" "$REGKEEP"; echo '{this is not json' > "$SALA_SESSIONS_FILE"
rsrun gamma-foo-rs --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $SLACKD, model" && ok "a corrupt registry does not change the surface: a slack entry still starts in the Slack brief's directory" || bad "corrupt registry, record slack: rc=$RC — $OUT"
rsrun gamma-foo-re --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "empty surface" && ok "a corrupt registry does not change a refusal either" || bad "corrupt registry, record empty: rc=$RC — $OUT"
mv -f "$REGKEEP" "$SALA_SESSIONS_FILE"
# a record that cannot answer is refused (exit 6) before the surface is read; SALA_AGENT_CHECK=off is the way past it, and then the flag alone decides (a spawn does not depend on the surface the record gives)
SALA_PROJECT_RECORD=/nonexistent SALA_SLACK_CWD="$SLACKD" run gamma-foo-rs --project projects/foo --role front --dry-run
[ "$RC" = 6 ] && has "$OUT" "project record cannot answer" && ok "a missing record: refused (exit 6), the surface is not read" || bad "missing record: rc=$RC — $OUT"
SALA_AGENT_CHECK=off SALA_PROJECT_RECORD=/nonexistent SALA_SLACK_CWD="$SLACKD" run gamma-foo-rs --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $HOMED, model" && ok "a missing record with the check off: no refusal, the flag alone decides" || bad "missing record, check off: rc=$RC — $OUT"
cp "$SURFREC" "$SURFREC.keep"; python3 -c 'import json,sys; f=sys.argv[1]; d=json.load(open(f)); d["generated"]="2020-01-01T00:00:00Z"; json.dump(d, open(f,"w"))' "$SURFREC"
rsrun gamma-foo-rs --project projects/foo --role front --surface slack --dry-run
[ "$RC" = 6 ] && has "$OUT" "stale" && ok "a stale record: refused (exit 6)" || bad "stale record: rc=$RC — $OUT"
SALA_AGENT_CHECK=off rsrun gamma-foo-rs --project projects/foo --role front --surface slack --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $SLACKD, model" && ok "a stale record with the check off: the flag alone decides" || bad "stale record, check off: rc=$RC — $OUT"
mv "$SURFREC.keep" "$SURFREC"
OUT=$(env -u SALA_SLACK_CWD SALA_PROJECT_RECORD="$SURFREC" "$SALA" spawn gamma-foo-rs --project projects/foo --role front --dry-run 2>&1); RC=$?
[ "$RC" != 0 ] && has "$OUT" "SALA_SLACK_CWD" && has "$OUT" "not set" && ! has "$OUT" "[dry-run]" && ok "a slack entry, SALA_SLACK_CWD unset: refused naming the key, never started in \$HOME" || bad "record slack, unset: rc=$RC — $OUT"
SALA_PROJECT_RECORD="$SURFREC" SALA_SLACK_CWD="$HOME/no-such-slack-dir" run gamma-foo-rs --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "does not exist here: $HOME/no-such-slack-dir" && ok "a slack entry, SALA_SLACK_CWD naming a missing directory: refused" || bad "record slack, missing dir: rc=$RC — $OUT"
rsrun gamma-foo-rs --project projects/foo --role front --cwd "$OTHERD" --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $OTHERD, model" && ok "--cwd still wins over the record's surface" || bad "record slack, --cwd: rc=$RC — $OUT"
rsrun gamma-foo-rs --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $SLACKD, model" && ok "a bare spawn of a name the record lists as slack (tag --auto marks the row slack) starts in the Slack brief's directory too" || bad "bare slack: rc=$RC — $OUT"
rsrun gamma-foo-ra --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $HOMED, model" && ok "a bare spawn of a sala entry keeps \$HOME" || bad "bare sala: rc=$RC — $OUT"
# a real spawn: the pane starts in the Slack brief's directory and the row says slack, with no flag at all
fakeenv "$(uuid 16)" gamma-foo-rs
rsrun gamma-foo-rs --project projects/foo --role front --lane subscription-1
[ "$RC" = 0 ] && [ "$(tmux display -p -t gamma-foo-rs:0 '#{pane_current_path}' 2>/dev/null)" = "$SLACKD" ] && [ "$(sregf gamma-foo-rs surface)" = "projects/foo front slack" ] && ok "a real spawn with no --surface: the pane's shell is in the Slack brief's directory and the row says slack" || bad "real record slack: rc=$RC — $OUT / $(tmux display -p -t gamma-foo-rs:0 '#{pane_current_path}' 2>&1) / $(sregf gamma-foo-rs surface)"
tmux kill-session -t gamma-foo-rs 2>/dev/null
rm -f "$SURFREC"

echo "== the surface through the queue: the shape, the plan, the marker's arguments"
for args in "spawn x --project projects/foo --role back --mandate m --surface slack --from t --words x" "spawn x --project projects/foo --role front --surface telegram --from t --words x" \
            "spawn x --project projects/foo --role front --surface --from t --words x" "spawn x --side --fork-of gamma-foo-fr --surface slack --from t --words x" \
            "spawn x --project projects/foo --role none --surface sala --from t --words x"; do
    eval "enq $args"; [ "$RC" = 2 ] && has "$OUT" "✗" && ok "refused (exit 2): op ${args% --from*}" || bad "op $args: rc=$RC — $OUT"
done
[ "$(queued)" = 0 ] && ok "nothing queued by those" || bad "left: $(ls "$OPS" 2>/dev/null)"
list projects/foo gamma-foo-slq "slack queued"
SALA_SLACK_CWD="$SLACKD" enq --plan spawn gamma-foo-slq --project projects/foo --role front --surface slack
[ "$RC" = 0 ] && has "$OUT" "plan: salamander spawn gamma-foo-slq --project projects/foo --role front --surface slack" && has "$OUT" "on the slack surface" && has "$OUT" "plan only: nothing queued" && [ "$(queued)" = 0 ] && ok "--plan: the slack surface in the command and the dry run, nothing queued" || bad "slack plan: rc=$RC — $OUT"
SALA_SLACK_CWD="$SLACKD" enq spawn gamma-foo-slq --project projects/foo --role front --surface slack --from sala-test-h --words "queue the slack one"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mvals "$ID" arg | paste -sd'|' -)" = "gamma-foo-slq|--project|projects/foo|--role|front|--surface|slack" ] && ok "the marker's arg= lines carry --surface slack" || bad "slack queued: rc=$RC $(mvals "$ID" arg | paste -sd'|' -) — $OUT"
"$SALA" op --cancel "$ID" >/dev/null 2>&1
enq spawn gamma-foo-fr --project projects/foo --role front --surface sala --from sala-test-h --words "queue the sala one"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mvals "$ID" arg | paste -sd'|' -)" = "gamma-foo-fr|--project|projects/foo|--role|front|--surface|sala" ] && ok "--surface sala is accepted: the marker keeps the arguments as typed" || bad "sala queued: rc=$RC $(mvals "$ID" arg | paste -sd'|' -)"
"$SALA" op --cancel "$ID" >/dev/null 2>&1
unlist gamma-foo-slq

echo "== the launch line's Enter: a pane at a shell that shows ble.sh's multiline banner after the Enter gets one C-j; a pane without it gets none"
STUCKF="$HOME/stuck-cj.txt"; SHELLP="stuck-shell"
tmux new-session -d -s "$SHELLP" -x 100 -y 30 "bash --norc --noprofile -i"
tmux send-keys -t "$SHELLP" "PS1='\$ '; bind -x '\"\\C-j\": echo GOTCJ >> $STUCKF'; clear" Enter; sleep 0.5
shell_send "$SHELLP" "echo ran-one >> $HOME/stuck-ran.txt" 2>"$HOME/stuck-err.txt"
[ ! -e "$STUCKF" ] && grep -q ran-one "$HOME/stuck-ran.txt" && ok "no banner: the line ran on the Enter and no C-j was sent" || bad "clean pane: cj=$(slurp "$STUCKF") ran=$(slurp "$HOME/stuck-ran.txt")"
tmux send-keys -t "$SHELLP" "printf -- '-- MULTILINE --\\n'" Enter; sleep 0.5
shell_send "$SHELLP" "echo ran-two >> $HOME/stuck-ran.txt" 2>"$HOME/stuck-err.txt"
[ "$(grep -c GOTCJ "$STUCKF" 2>/dev/null)" = 1 ] && grep -q ran-two "$HOME/stuck-ran.txt" && ok "the banner on the screen after the Enter: C-j sent once" || bad "stuck pane: cj=$(slurp "$STUCKF") ran=$(slurp "$HOME/stuck-ran.txt")"
has "$(slurp "$HOME/stuck-err.txt")" "still shows the multiline banner" && ok "the banner still there on the second look (this fake never clears it): said on stderr, no second C-j" || bad "stderr: $(slurp "$HOME/stuck-err.txt")"
tmux kill-session -t "$SHELLP" 2>/dev/null
tmux new-session -d -s "$SHELLP" -x 100 -y 30 "sleep 30"
waitfor '[ "$(tmux display-message -p -t "$SHELLP" "#{pane_current_command}")" = sleep ]'   # the pane has exec'd sleep (under load it reports the wrapper shell for a moment)
tmux send-keys -t "$SHELLP" -l -- "-- MULTILINE --"; shell_stuck "$SHELLP" && bad "a banner under a program that is not a shell counted as stuck" || ok "the banner under a program that is not a shell (claude already running): not stuck"
tmux kill-session -t "$SHELLP" 2>/dev/null

echo "== the queue, the shape: a spawn outside the table is refused with nothing queued and no mandate file left"
for args in "spawn --from t --words x" "spawn -x --project projects/foo --role front --from t --words x" "spawn Bad_Name --project projects/foo --role front --from t --words x" \
            "spawn x --project projects/foo --from t --words x" "spawn x --role front --from t --words x" "spawn x --project projects/foo --role back --from t --words x" \
            "spawn x --project projects/foo --role front --bogus --from t --words x" "spawn x --project projects/foo --role front --lane nope --from t --words x" \
            "spawn x --project projects/foo --role back --brief $HOME/nope.md --from t --words x" "spawn x --project projects/foo --role back --mandate '' --from t --words x" \
            "spawn x --project projects/foo --role sideways --mandate 'some text' --from t --words x" "spawn x --project projects/foo --role front --effort huge --from t --words x"; do
    eval "enq $args"; [ "$RC" = 2 ] && has "$OUT" "✗" && ok "refused (exit 2): op ${args% --from*}" || bad "op $args: rc=$RC — $OUT"
done
[ "$(queued)" = 0 ] && [ "$(nmandates)" = 0 ] && ok "nothing queued, no mandate file left (the text written before the shape check is removed)" || bad "left: $(ls "$OPS" "$MANDATES" 2>/dev/null)"
list projects/foo gamma-foo-plan "planned"
enq --plan spawn gamma-foo-plan --project projects/foo --role front --mandate $'line one\nline two'
[ "$RC" = 0 ] && has "$OUT" "plan: salamander spawn gamma-foo-plan --project projects/foo --role front --mandate" && has "$OUT" "[dry-run] would spawn 'gamma-foo-plan'" && has "$OUT" "mandate: the text typed as the first message: line one" && has "$OUT" "plan only: nothing queued" && [ "$(nmandates)" = 0 ] && [ "$(queued)" = 0 ] \
    && ok "--plan: the dry run shown with the mandate's first line, nothing queued, no file written" || bad "--plan: rc=$RC — $OUT"

echo "== the queue, a refusal at queue time: not listed → exit 3 with the register command unindented, nothing queued, no file; a record that cannot answer → exit 6"
enq spawn gamma-foo-new --project projects/foo --role back --mandate "new work" --from sala-test-h --words "make gamma-foo-new"
[ "$RC" = 3 ] && has "$OUT" "did not pass (exit 3) — nothing queued" && grep -qx 'REGISTER: projects/foo' <<< "$OUT" && grep -qxF 'python3 '"$ROOT"'/lib/stackshot_form.py run ~/stackshot/stackshot/fleet/client.py post project-agent projects/foo gamma-foo-new --role new --back --mandate "new work"' <<< "$OUT" && noaddpage "$OUT" && ok "exit 3, the REGISTER: line and the command once more at column 0 (the web layer reads it), no ADD-TO-PAGE" || bad "unlisted at queue: rc=$RC — $OUT"
[ "$(queued)" = 0 ] && [ "$(nmandates)" = 0 ] && ok "nothing queued, the mandate file removed" || bad "left: $(ls "$OPS" "$MANDATES" 2>/dev/null)"
enq spawn gamma-nope-main --project projects/nope --role front --from t --words w
[ "$RC" = 1 ] && has "$OUT" "did not pass (exit 6)" && has "$OUT" "has no project projects/nope" && [ "$(queued)" = 0 ] && ! grep -q "^NO-PAGE" <<< "$OUT" && ok "a project the record does not have, at queue time: the plan fails (exit 6), nothing queued, no NO-PAGE line" || bad "no project at queue: rc=$RC — $OUT"

echo "== the mandate's transport: a TEXT mandate written to its file at queue time (bytes kept), the marker carrying the path; a FILE passed as it is; cancel removes the file"
list projects/foo gamma-foo-queued "queued work"
TEXT=$'# Queued: work\n\n- "quoted" line\n日本語の行 — そのまま\n- ends with dash -'
enq spawn gamma-foo-queued --project projects/foo --role back --mandate "$TEXT" --from sala-test-h --words "queue it"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" verb)" = spawn ] && ok "queued op $ID" || { bad "enqueue: rc=$RC — $OUT"; }
MF="$MANDATES/$ID-gamma-foo-queued.md"
[ "$(mvals "$ID" arg | paste -sd'|' -)" = "gamma-foo-queued|--project|projects/foo|--role|back|--mandate|$MF" ] && ok "the marker's arg= lines: the name, the options, --mandate and the FILE's path (never the text)" || bad "args: $(mvals "$ID" arg | paste -sd'|' -)"
[ -f "$MF" ] && printf '%s\n' "$TEXT" | same_file - "$MF" && ok "the file's bytes are the text: newlines, quotes, Japanese, the dashes" || bad "file: $(slurp "$MF")"
"$SALA" op --cancel "$ID" >/dev/null 2>&1; [ ! -f "$MF" ] && [ "$(queued)" = 0 ] && ok "--cancel: the file removed with the marker archived" || bad "after cancel: $(ls "$MANDATES" "$OPS" 2>/dev/null)"
enq spawn gamma-foo-queued --project projects/foo --role back --mandate "$HOME/m2.md" --from t --words "file it"
[ "$RC" = 0 ] && [ "$(mvals "$ID" arg | tail -1)" = "$HOME/m2.md" ] && [ "$(nmandates)" = 0 ] && ok "a readable FILE given: passed as it is, nothing written" || bad "file mandate: $(mvals "$ID" arg | paste -sd'|' -) / $(ls "$MANDATES" 2>/dev/null)"
"$SALA" op --cancel "$ID" >/dev/null 2>&1
enq spawn gamma-foo-queued --project projects/foo --role back --prompt "$HOME/m2.md" --from t --words "text it"
[ "$RC" = 0 ] && [ "$(mvals "$ID" arg | tail -1)" = "$MANDATES/$ID-gamma-foo-queued.md" ] && [ "$(<"$MANDATES/$ID-gamma-foo-queued.md")" = "$HOME/m2.md" ] && ok "--prompt of a path that is a file: text all the same, written to its file" || bad "prompt path: $(mvals "$ID" arg | paste -sd'|' -)"
"$SALA" op --cancel "$ID" >/dev/null 2>&1; [ "$(nmandates)" = 0 ] || bad "mandates left: $(ls "$MANDATES")"

echo "== end to end: queued → the unit → the session up, reading its file → done, the file kept, one post, no claude -p"
: > "$POSTS"; : > "$LAUNCHES"; rm -f "$HOME/helper-runs.txt"
fakeenv "$(uuid 14)" gamma-foo-queued
enq spawn gamma-foo-queued --project projects/foo --role back --mandate "queued text mandate" --from sala-test-h --words "spawn the queued one"
[ "$RC" = 0 ] && [ -n "$ID" ] && has "$OUT" "[dry-run] would spawn 'gamma-foo-queued' as a back agent of projects/foo" && ok "queued op $ID with the plan shown" || { bad "enqueue: rc=$RC — $OUT"; }
MF="$MANDATES/$ID-gamma-foo-queued.md"
tick; grep -q -- "--unit=sala-op-$ID " "$LAUNCHES" && ok "the tick started unit sala-op-$ID" || bad "launches: $(<"$LAUNCHES")"
waitfor "[ -f '$DONE/$ID.op' ]" 120 && [ "$(mval "$ID" state)" = done ] && ok "done, archived" || bad "state: $(mval "$ID" state) — $(tail -8 "$HOME/.claude/salamander-op-$ID.log" 2>/dev/null)"
tmux has-session -t =gamma-foo-queued 2>/dev/null && grep -q "^gamma-foo-queued	$(uuid 14)	" "$SALA_SIDECAR" && ok "the session is up and mapped" || bad "session: $(sessions); map: $(<"$SALA_SIDECAR")"
waitfor "grep -qF \"$(uuid 14) $SALA_MSG_MARK Read $MF in full\" '$TYPED'" 120 && grep "^$(uuid 14) " "$TYPED" | grep -qF "nobody is waiting to confirm" && ok "the session reads the mandate file the queue wrote, and starts on it" || bad "queued typed: $(typed_ctx "$TYPED" "$(uuid 14)")"
[ -f "$MF" ] && [ "$(<"$MF")" = "queued text mandate" ] && ok "the mandate file is still there after the operation (the session reads it at its first prompt)" || bad "file gone: $(ls "$MANDATES" 2>/dev/null)"
[ "$(nposts '✅ *spawned gamma-foo-queued* · asked by sala-test-h · log ')" = 1 ] && [ "$(nposts '')" = 1 ] && [ "$(runs)" = 0 ] && ok "one ✅ post, no claude -p" || bad "posts: $(<"$POSTS"); runs=$(runs)"
grep -q "spawn gamma-foo-queued: spawn-register: no hook configured" "$SPAWNLOG" && ok "the register no-op logged from the unit too" || bad "spawn log: $(<"$SPAWNLOG")"

echo "== a conflict: two queued spawns of one name → the second refused, its file removed; cancelling the first removes its file"
touch "$HOME/norun"; list projects/foo gamma-foo-two "two"
enq spawn gamma-foo-two --project projects/foo --role back --mandate "first" --from t --words "one"; C1="$ID"; [ -n "$C1" ] || bad "first not queued: $OUT"
enq spawn gamma-foo-two --project projects/foo --role back --mandate "second" --from t --words "two"
[ "$RC" != 0 ] && has "$OUT" "names the same session" && [ "$(queued)" = 1 ] && [ "$(ls "$MANDATES"/*-gamma-foo-two.md | wc -l)" = 1 ] && [ -f "$MANDATES/$C1-gamma-foo-two.md" ] && ok "the second: refused (the same session twice), its file removed, the first's kept" || bad "conflict: rc=$RC — $OUT / $(ls "$MANDATES")"
"$SALA" op --cancel "$C1" >/dev/null 2>&1; [ "$(queued)" = 0 ] && [ ! -f "$MANDATES/$C1-gamma-foo-two.md" ] && ok "the first cancelled, its file gone" || bad "after cancel: $(ls "$OPS" "$MANDATES")"
rm -f "$HOME/norun"

echo "== the line removed between the queue and the run: stuck with no claude -p, no session made"
: > "$POSTS"; rm -f "$HOME/helper-runs.txt"; list projects/foo gamma-foo-late "late"
enq spawn gamma-foo-late --project projects/foo --role back --mandate "late work" --from sala-test-h --words "spawn late"
[ "$RC" = 0 ] && [ -n "$ID" ] && ok "queued op $ID (listed at queue time)" || bad "late enqueue: rc=$RC — $OUT"
unlist gamma-foo-late
tick; waitfor "[ -f '$DONE/$ID.op' ]" 120
[ "$(mval "$ID" state)" = stuck ] && has "$(mval "$ID" result)" "exited 3" && has "$(mval "$ID" result)" "no claude -p: only stackshot can register the agent" && ok "stuck: exited 3, the result says only stackshot can register the agent" || bad "late: $(cat "$OPS/$ID.op" "$DONE/$ID.op" 2>/dev/null)"
[ "$(runs)" = 0 ] && [ -z "$(mval "$ID" helper)" ] && ! tmux has-session -t =gamma-foo-late 2>/dev/null && ok "no claude -p, no session made" || bad "runs=$(runs) sessions: $(sessions)"
[ "$(nposts '🚨 *spawn of gamma-foo-late is stuck*')" = 1 ] && [ "$(nposts '')" = 1 ] && ok "one 🚨 post" || bad "posts: $(<"$POSTS")"
[ -f "$MANDATES/$ID-gamma-foo-late.md" ] && ok "its mandate file stays (the spawn runs again once the line is there)" || bad "late file gone"

echo "== the queue, a side conversation (tests/side.sh checks the session itself): the shape refused at queue time, the plan, the marker's arguments, a conflict, the retire gate"
for args in "spawn x --side --from t --words x" "spawn gamma-foo-side-wren01 --side --role front --project projects/foo --item board#9001 --from t --words x" \
            "spawn gamma-foo-side-wren01 --side --project projects/foo --from t --words x" "spawn gamma-foo-side-wren01 --side --project projects/foo --item foo --from t --words x" \
            "spawn gamma-foo-side-wren01 --side --fork-of gamma-foo-main --project projects/foo --from t --words x" "spawn gamma-foo-side-wren01 --side --fork-of gamma-foo-main --agents a,b --from t --words x" \
            "spawn gamma-foo-side-wren01 --side --project projects/foo --item board#9001 --agents 'A B' --from t --words x" "spawn gamma-foo-side-wren01 --side --project Projects/foo --item board#9001 --from t --words x" \
            "spawn gamma-foo-side-wren01 --side --from t --words x" "spawn gamma-foo-wren01 --side --project projects/foo --item board#9001 --from t --words x" \
            "spawn gamma-foo-side-wren01 --project projects/foo --role front --item board#9001 --from t --words x" "spawn gamma-foo-side-wren01 --fork-of gamma-foo-main --from t --words x" \
            "spawn gamma-foo-side-wren01 --side --project projects/foo --item board#9001 --bogus --from t --words x"; do
    eval "enq $args"; [ "$RC" = 2 ] && has "$OUT" "✗" && ok "refused (exit 2): op ${args% --from*}" || bad "op $args: rc=$RC — $OUT"
done
NM0=$(nmandates)   # the files earlier sections left (a spawn that is stuck keeps its file)
[ "$(queued)" = 0 ] && [ "$(nmandates)" = "$NM0" ] && ok "nothing queued, no mandate file written" || bad "left: $(ls "$OPS" "$MANDATES" 2>/dev/null)"
enq --plan spawn gamma-foo-side-mica07 --side --project projects/foo --item board#12 --agents gamma-foo-main
[ "$RC" = 0 ] && has "$OUT" "plan: salamander spawn gamma-foo-side-mica07 --side --project projects/foo --item board#12 --agents gamma-foo-main" && has "$OUT" "[dry-run] would spawn 'gamma-foo-side-mica07' as a side session" \
    && has "$OUT" "a side conversation, on no agents map" && has "$OUT" "plan only: nothing queued" && [ "$(queued)" = 0 ] && ok "--plan: the dry run, the side note; nothing queued (the name is on no agents map and needs none)" || bad "side --plan: rc=$RC — $OUT"
enq spawn gamma-foo-side-mica07 --side --project projects/foo --item board#12 --agents gamma-foo-main --mandate "Look at the deploy only." --from sala-test-h --words "talk about 12"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" verb)" = spawn ] && [ "$(mvals "$ID" arg | paste -sd'|' -)" = "gamma-foo-side-mica07|--side|--project|projects/foo|--item|board#12|--agents|gamma-foo-main|--mandate|$MANDATES/$ID-gamma-foo-side-mica07.md" ] \
    && ok "queued op $ID: the marker's arguments carry --side, the project, the item, the agents and the mandate's FILE" || bad "side enqueue: rc=$RC — $OUT / $(mvals "$ID" arg | paste -sd'|' -)"
SID="$ID"
enq spawn gamma-foo-side-mica07 --side --project projects/foo --item board#13 --from t --words "again"
[ "$RC" != 0 ] && has "$OUT" "names the same session" && [ "$(queued)" = 1 ] && ok "a second spawn of the same name: refused (one session, one op)" || bad "side conflict: rc=$RC — $OUT"
"$SALA" op --cancel "$SID" >/dev/null 2>&1; [ "$(queued)" = 0 ] && [ "$(nmandates)" = "$NM0" ] && ok "cancelled: the marker archived, the mandate file removed" || bad "after cancel: $(ls "$OPS" "$MANDATES")"
enq --plan spawn gamma-foo-side-nopage --side --project projects/nope --item board#12 --from t --words w
[ "$RC" = 0 ] && has "$OUT" "plan only: nothing queued" && ! has "$OUT" "NO-PAGE" && [ "$(queued)" = 0 ] && ok "a start about an item of a project the record does not have: not checked (a side session is on no agents map), the plan passes" || bad "side, no project: rc=$RC — $OUT"
fakeenv "$(uuid 51)" gamma-foo-side-wren51
run gamma-foo-side-wren51 --side --project projects/foo --item board#12 --no-confirm --cwd "$HOME"; fake_up gamma-foo-side-wren51
enq retire gamma-foo-side-wren51 --from t --words "close the side one"
[ "$RC" != 0 ] && has "$OUT" "is a side session and its write-up is not done" && [ "$(queued)" = 0 ] && ok "op retire of a side session without its marker: refused at queue time (the plan), nothing queued" || bad "side retire at queue: rc=$RC — $OUT"
printf '%s by test\n' "$(date +%s)" > "$SALA_STATE_DIR/side/gamma-foo-side-wren51.done"
enq --plan retire gamma-foo-side-wren51
[ "$RC" = 0 ] && has "$OUT" "plan only: nothing queued" && ! has "$OUT" "would refuse" && ok "with the marker the plan passes" || bad "side retire plan with marker: rc=$RC — $OUT"
tmux kill-session -t =gamma-foo-side-wren51 2>/dev/null; rm -f "$SALA_STATE_DIR/side/gamma-foo-side-wren51".*

echo "== the project record: stackshot's projects.json answers, and only it"
S0=$(sessions)
mkrec 5 "$REC"
run gamma-rec-main --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn 'gamma-rec-main' as a front agent of projects/foo (on its agents map: Rowan contact (record))" && ok "listed in the record (front): the plan passes" || bad "record front: rc=$RC — $OUT"
run gamma-rec-worker --project projects/foo --role back --mandate "watch" --dry-run
[ "$RC" = 0 ] && has "$OUT" "as a back agent of projects/foo (on its agents map: background work (record))" && ok "listed in the record with front: false, spawned --role back: passes" || bad "record back: rc=$RC — $OUT"
run gamma-rec-main --project projects/foo --role back --mandate "watch" --dry-run
[ "$RC" = 1 ] && has "$OUT" "lists 'gamma-rec-main' on projects/foo as a front agent" && has "$OUT" "not a back agent" && has "$OUT" "--role front" && ok "a front entry spawned --role back: refused (exit 1) from the record's front field, nobody asked" || bad "front as back: rc=$RC — $OUT"
run gamma-rec-worker --project projects/foo --role front --dry-run
[ "$RC" = 1 ] && has "$OUT" "lists 'gamma-rec-worker' on projects/foo as a back agent" && ok "a back entry spawned --role front: refused (exit 1)" || bad "back as front: rc=$RC — $OUT"
run gamma-rec-owed --project projects/foo --role front --dry-run
[ "$RC" = 0 ] && has "$OUT" "registered, line owed (the page's line is still owed: registered through client.py post project-agent)" && ok "page_owed: true (registered through post project-agent): listed, the dry run says the page's line is owed" || bad "page_owed: rc=$RC — $OUT"
run gamma-bar-main --project projects/foo --role front --dry-run
[ "$RC" = 3 ] && has "$OUT" "'gamma-bar-main' is not on the agents map of projects/foo" && has "$OUT" "main agent: gamma-rec-main" && has "$OUT" "REGISTER: projects/foo" && noaddpage "$OUT" && ok "another project's agent: not listed on this one - exit 3, REGISTER, the project's -main agent named, pages.py not called" || bad "unlisted: rc=$RC — $OUT"
has "$OUT" "client.py post project-agent projects/foo gamma-bar-main --role <role> --front" && ok "the refusal names stackshot's register command (post project-agent)" || bad "register hint: $OUT"
# the role is the part of the name after the project's name, cut by the -main agent the record gives (gamma-rec-main gives gamma-rec-)
run gamma-rec-scout --project projects/foo --role back --mandate "scout the queue" --dry-run
[ "$RC" = 3 ] && [ "$(cmdline "$OUT")" = 'python3 '"$ROOT"'/lib/stackshot_form.py run ~/stackshot/stackshot/fleet/client.py post project-agent projects/foo gamma-rec-scout --role scout --back --mandate "scout the queue"' ] && [ "$(sed -n '/^REGISTER: /,$p' <<< "$OUT" | grep -v '^   ' | grep -c .)" = 2 ] && noaddpage "$OUT" && ok "an unlisted back agent of a project with a -main agent: the command carries --role scout (the part after gamma-rec-), --back and the mandate; stdout is the two lines only" || bad "role cut: rc=$RC — $OUT"
run gamma-rec-main2 --project projects/foo --role front --dry-run
[ "$RC" = 3 ] && [ "$(cmdline "$OUT")" = 'python3 '"$ROOT"'/lib/stackshot_form.py run ~/stackshot/stackshot/fleet/client.py post project-agent projects/foo gamma-rec-main2 --role main2 --front --mandate "<one line>"' ] && ok "a front agent with no mandate: --role cut the same way, the mandate placeholder" || bad "role cut front: rc=$RC — $OUT"
mkrec 5 '{"projects/foo": {"gamma-rec-solo": [true, "a"], "gamma-rec-b-main": [true, "b"], "gamma-rec-a-main": [true, "a main"], "gamma-rec-0-main": [false, "a back entry ending in -main"]}}'
run gamma-rec-new --project projects/foo --role front --dry-run
[ "$RC" = 3 ] && has "$OUT" "main agent: gamma-rec-a-main" && ok "the project's main is a front entry ending in -main (the first of two by name; a back entry ending so does not count)" || bad "main: rc=$RC — $OUT"

echo "== the lead: a project with no front -main is looked up through its one agent not marked front"
# every lookup of a project's -main, against records of: a front -main beside a lead · a lead alone (named -engineer, -main, or neither) · a lead beside a
# front agent that is no -main · no agents · two agents not marked front · a sole agent with no front/back mark · a record that cannot be read. gamma-lamp
# is not the page's conventional prefix (gamma-foo), so each answer says where it came from
declare -A LAMP=(
  [both]='{"gamma-lamp-main": [true, "m"], "gamma-lamp-engineer": [false, "e"]}'
  [lead]='{"gamma-lamp-engineer": [false, "e"]}'
  [leadmain]='{"gamma-lamp-main": [false, "m"]}'
  [leadfront]='{"gamma-lamp-engineer": [false, "e"], "gamma-desk-rowan": [true, "r"]}'
  [named]='{"gamma-lamp-worker": [false, "w"]}'
  [empty]='{}'
  [two]='{"gamma-lamp-engineer": [false, "e"], "gamma-lamp-scout": [false, "s"]}'
  [unmarked]='{"gamma-lamp-engineer": [null, "e"]}'
)
lamprec() { if [ "$1" = unreadable ]; then recbreak garbage; else mkrec 5 "{\"projects/foo\": ${LAMP[$1]}}"; fi; }
same() { [ "$2" = "$3" ] && ok "$1: $(tr '\n' ' ' <<< "$3")" || bad "$1: wanted '$3', got '$2'"; }
LN=gamma-lamp-new-scout; LOLD=gamma-lamp-side-old91; LSIDE=gamma-lamp-side-wren91
mkdir -p "$SALA_SIDE_DIR"; printf 'name=%s\nproject=projects/foo\n' "$LOLD" > "$(side_file "$LOLD")"
# record|rc of the contact read|contact|third line|project that owns a new name|role word|what the refusal calls the contact|role in the register command|side prefix|summary to|agent prefix
while IFS='|' read -r -u 3 f crc contact kind owner role label cmdrole sidep sumto agentp; do
    lamprec "$f"
    out=$(project_record_agent projects/foo side-probe-nobody); rc=$?
    if [ "$crc" = 1 ]; then same "$f, the contact read" "$rc" 1; else same "$f, the contact and its kind" "$rc|$(sed -n 2p <<< "$out")|$(sed -n 3p <<< "$out")" "3|$contact|$kind"; fi
    out=$(project_for_name "$LN") || out=none
    same "$f, the project that owns $LN" "$out" "$owner"
    same "$f, the role word of $LN" "$(agent_role_word "$LN" "$contact")" "$role"
    rename_side_plan "$LOLD" "$LN"; same "$f, a renamed side session's role" "$RL_ROLE" "$role"
    run "$LN" --project projects/foo --role back --mandate scout --dry-run
    if [ "$crc" = 1 ]; then
        [ "$RC" = 6 ] && ok "$f, a project spawn: exit 6, no pane" || bad "$f project spawn: rc=$RC — $OUT"
    else
        [ "$RC" = 3 ] && [[ $(cmdline "$OUT") == *"projects/foo $LN --role $cmdrole --back "* ]] && ok "$f, a project spawn's register command: --role $cmdrole" || bad "$f register command: rc=$RC — $OUT"
        if [ -n "$label" ]; then has "$OUT" "; $label: $contact)" && ok "$f, the refusal calls $contact the $label" || bad "$f label: $OUT"
        else ! has "$OUT" "main agent:" && ! has "$OUT" "; lead:" && ok "$f, the refusal names no contact" || bad "$f label: $OUT"; fi
    fi
    run "$LN" --dry-run
    if [ "$crc" = 1 ]; then [ "$RC" = 6 ] && ok "$f, a plain spawn: exit 6, no pane" || bad "$f plain spawn: rc=$RC — $OUT"
    elif [ "$owner" = none ]; then [ "$RC" = 3 ] && has "$OUT" "no project of the record owns the name" && ! has "$OUT" "REGISTER:" && ok "$f, a plain spawn: refused, no project guessed" || bad "$f plain spawn: rc=$RC — $OUT"
    else [ "$RC" = 3 ] && has "$OUT" "REGISTER: $owner" && [[ $(cmdline "$OUT") == *"$owner $LN --role $role "* ]] && ok "$f, a plain spawn: REGISTER $owner, --role $role" || bad "$f plain spawn: rc=$RC — $OUT"; fi
    run --suggest-name --side --project projects/foo
    [ "$RC" = 0 ] && grep -qE "^$sidep-side-[a-z]+[0-9]{2}\$" <<< "$OUT" && ok "$f, a side session's name: $sidep-side-…" || bad "$f side name: rc=$RC — $OUT"
    run "$LSIDE" --side --project projects/foo --item board#12 --dry-run
    [ "$RC" = 0 ] && has "$OUT" "its write-up summary goes to $sumto)" && ok "$f, a side session's summary goes to $sumto" || bad "$f summary: rc=$RC — $OUT"
    run --suggest-name --project projects/foo --role back
    [ "$RC" = 0 ] && grep -qE "^$agentp-[a-z]+\$" <<< "$OUT" && ok "$f, a new agent's name: $agentp-…" || bad "$f agent name: rc=$RC — $OUT"
done 3<<'T'
both|3|gamma-lamp-main||projects/foo|new-scout|main agent|new-scout|gamma-lamp|gamma-lamp-main|gamma-lamp
lead|3|gamma-lamp-engineer|lead|projects/foo|new-scout|lead|new-scout|gamma-lamp|gamma-lamp-engineer|gamma-lamp
leadmain|3|gamma-lamp-main|lead|projects/foo|new-scout|lead|new-scout|gamma-lamp|gamma-lamp-main|gamma-lamp
leadfront|3|gamma-lamp-engineer|lead|projects/foo|new-scout|lead|new-scout|gamma-lamp|gamma-lamp-engineer|gamma-lamp
named|3|gamma-lamp-worker|lead|none|scout|lead|<role>|gamma-foo|gamma-lamp-worker|gamma-lamp
empty|3|||none|scout||<role>|gamma-foo|gamma-foo-main|gamma-foo
two|3|||none|scout||<role>|gamma-foo|gamma-foo-main|gamma-lamp
unmarked|3|||none|scout||<role>|gamma-foo|gamma-foo-main|gamma-lamp
unreadable|1|||none|scout|||gamma-foo|gamma-foo-main|gamma-foo
T
rm -f "$(side_file "$LOLD")"

echo "== record_name_unlisted (a plain spawn's and rename's question): listed → no; on no project → yes; the record cannot answer → rc 2 with the reason; the exemptions and SALA_AGENT_CHECK=off → no"
mkrec 5 "$REC"
record_name_unlisted gamma-rec-worker; rc=$?; [ "$rc" = 1 ] && ok "listed on a project of the record (a back agent): not unlisted" || bad "unlisted listed: rc=$rc"
record_name_unlisted gamma-rec-owed; rc=$?; [ "$rc" = 1 ] && ok "a name registered through post project-agent (page line owed): not unlisted" || bad "owed: rc=$rc"
record_name_unlisted gamma-foo-zzz; rc=$?; [ "$rc" = 0 ] && ok "on no project of a fresh record: unlisted (rc 0)" || bad "unlisted: rc=$rc"
record_name_unlisted gamma-foo-test-zzz; rc=$?; [ "$rc" = 1 ] && ok "a throwaway's name: the gate does not apply (rc 1)" || bad "exempt: rc=$rc"
SALA_AGENT_CHECK=off record_name_unlisted gamma-foo-zzz; rc=$?; [ "$rc" = 1 ] && ok "SALA_AGENT_CHECK=off: the gate does not apply (rc 1)" || bad "check off: rc=$rc"
for how in missing stale garbage; do
    recbreak "$how"; record_name_unlisted gamma-foo-zzz; rc=$?
    w=${WHY[$how]}; [ "$rc" = 2 ] && [[ $RL_WHY == *"$w"* ]] && ok "record $how: the record cannot answer (rc 2), the reason in RL_WHY ($RL_WHY)" || bad "record $how: rc=$rc why=$RL_WHY"
done
mkrec 5 "$REC"
run gamma-rec-worker --dry-run; [ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn 'gamma-rec-worker'" && ok "a plain spawn of a record-listed name passes" || bad "plain listed: rc=$RC — $OUT"
run gamma-rec-zzz --dry-run; [ "$RC" = 3 ] && has "$OUT" "REGISTER: projects/foo" && has "$OUT" "post project-agent projects/foo gamma-rec-zzz --role zzz --front|--back --mandate" && noaddpage "$OUT" && ok "a plain spawn of an unlisted name: the record decides (THE SPAWN GATE), the register command names the project and the role" || bad "plain unlisted: rc=$RC — $OUT"
rebuild_rec

echo "== THE SPAWN GATE: the record decides first, stackshot's register call is the yes, the pane starts only on it (a stub client.py, no network)"
# the stub stackshot client (SALA_STACKSHOT_CLIENT): `post project-agent` adds the agent to the fake record unless the mode says otherwise and logs whether the pane existed AT THE CALL;
# $HOME/client-mode: ok (default) | 409 | 403 | 400 (stackshot's refusal) | down (not reached) | noshow (200, but the record shows nothing) | stale (200, but the published
# record is an hour old and does not list it yet, and the live answer does not come: the read-back cannot be made)
cat > "$HOME/fake-client.py" <<'PY'
import datetime, json, os, subprocess, sys
home = os.environ["HOME"]; rec = os.environ["SALA_PROJECT_RECORD"]; a = sys.argv[1:]
open(home + "/client-calls.txt", "a").write(" ".join(a) + "\n")
mode = open(home + "/client-mode").read().strip() if os.path.exists(home + "/client-mode") else "ok"
def load(): return json.load(open(rec))
def save(d): d["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"); json.dump(d, open(rec, "w"))
def proj(d, key):
    pid = d["by_key"].get(key); return d["projects"].get(pid) if pid else None
if a[:2] == ["post", "project-agent"]:
    key, name = a[2], a[3]
    o = {a[i]: (a[i + 1] if i + 1 < len(a) else "") for i in range(4, len(a)) if a[i].startswith("--")}
    r = subprocess.run(["tmux", "-S", os.environ["SALA_TMUX_SOCKET"], "has-session", "-t", "=" + name], capture_output=True)
    open(home + "/client-pane-at-call.txt", "a").write("%s %s\n" % (name, "pane-existed" if r.returncode == 0 else "no-pane"))
    if key.count("/") > 1 or (proj(load(), key) or {}).get("hub"):   # stackshot keeps an agents map on a hub page only: a sub-page, or a page with a hub: line, is a 400 naming the page to use
        sys.stderr.write("stackshot: agent not registered [400] %s is not a hub page: the agents map is kept on %s; list the agent there\n" % (key, key)); sys.exit(1)
    if mode == "down": sys.stderr.write("stackshot: not reached [0] connection refused\n"); sys.exit(1)
    if mode in ("409", "403", "400"): sys.stderr.write("stackshot: agent not registered [%s] stub reason %s for %s\n" % (mode, mode, name)); sys.exit(1)
    if mode == "stale":   # the published file stays as it was but is an hour old, and it does not list the name yet
        d = load(); d["generated"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"); json.dump(d, open(rec, "w"))
    elif mode != "noshow":
        d = load(); p = proj(d, key); p["agents"][name] = {"front": "--front" in a, "role": a[a.index("--role") + 1], "mandate_line": a[a.index("--mandate") + 1]}; save(d)
    print(json.dumps({"project": key, "agent": name, "page_owed": False, "note": "registered"})); sys.exit(0)
if a[:2] == ["get", "project"]:
    if mode in ("down", "stale"): sys.stderr.write("stackshot: not reached [0] connection refused\n"); sys.exit(1)
    p = proj(load(), a[2])
    if p is None: sys.stderr.write("stackshot: no such project [404]\n"); sys.exit(1)
    print(json.dumps(p)); sys.exit(0)
if a[:2] == ["get", "roster"]:   # every agent the record lists; with $HOME/roster-lag (NAME [COUNT]), that registration is left out of the first COUNT answers (default 1) that could hold it (stackshot publishes its roster a little after the record)
    d = load(); names = [n for p in d["projects"].values() for n in p.get("agents", {})]
    if os.path.exists(home + "/roster-lag"):
        late, left = (open(home + "/roster-lag").read().split() + ["1"])[:2]
        if late in names:
            names.remove(late)
            if int(left) > 1: open(home + "/roster-lag", "w").write("%s %d" % (late, int(left) - 1))
            else: os.remove(home + "/roster-lag")
    print(json.dumps({"schema": 1, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "board": "alpha", "agents": {n: {"board": "alpha"} for n in names}, "projects": {}})); sys.exit(0)
sys.stderr.write("fake client: unexpected %s\n" % " ".join(a)); sys.exit(2)
PY
export SALA_STACKSHOT_CLIENT="$HOME/fake-client.py" SALA_READBACK_WAIT=2 SALA_READBACK_POLL=1
cposts() { local n; n=$(grep -c '^post project-agent ' "$HOME/client-calls.txt" 2>/dev/null); echo "${n:-0}"; }   # (grep -c prints 0 and exits 1: no `|| echo 0`)
creset() { : > "$HOME/client-calls.txt"; : > "$HOME/client-pane-at-call.txt"; rm -f "$HOME/client-mode"; }
mkrec 5 "$REC"; creset; S0=$(sessions)

# listed -> the pane starts, stackshot is not asked to register
fakeenv "$(uuid 41)" gamma-rec-worker
run gamma-rec-worker --lane subscription-1
[ "$RC" = 0 ] && [ "$(cposts)" = 0 ] && tmux has-session -t =gamma-rec-worker 2>/dev/null && ok "gate: a name the record lists: the pane starts, no register call" || bad "gate listed: rc=$RC calls=$(cposts) — $OUT"
tmux kill-session -t =gamma-rec-worker 2>/dev/null

# unlisted, no --role/--mandate: refused (3) with the reason and the register command, no pane, no call
creset; run gamma-rec-nobody
[ "$RC" = 3 ] && has "$OUT" "is not on stackshot's project record" && has "$OUT" "REGISTER: projects/foo" && [ -n "$(cmdline "$OUT")" ] && [ "$(cposts)" = 0 ] && [ "$(sessions)" = "$S0" ] && ok "gate: unlisted with no flags: refused (exit 3) with the reason and the register command, no call, no pane" || bad "gate unlisted: rc=$RC calls=$(cposts) sessions=$(sessions) — $OUT"
run gamma-rec-nobody --role nobody
[ "$RC" = 3 ] && [ "$(cposts)" = 0 ] && [ "$(sessions)" = "$S0" ] && ok "gate: --role with no --mandate is no registration either: refused, no pane" || bad "gate role only: rc=$RC — $OUT"
run gamma-zzz-nobody --dry-run
[ "$RC" = 3 ] && has "$OUT" "no project of the record owns the name" && ok "gate: a name no project of the record owns: refused, the reason says so" || bad "gate no owner: rc=$RC — $OUT"

# unlisted with --role and --mandate: registered with sala-spawn BEFORE the pane exists, the pane starts after the 200, the record is read back
creset; fakeenv "$(uuid 42)" gamma-rec-zed
run gamma-rec-zed --role zed --mandate "zed's work" --lane subscription-1
[ "$RC" = 0 ] && tmux has-session -t =gamma-rec-zed 2>/dev/null && grep -qx "post project-agent projects/foo gamma-rec-zed --role zed --back --mandate zed's work --sender sala-spawn" "$HOME/client-calls.txt" && ok "gate: unlisted with --role/--mandate: post project-agent with the label sala-spawn, a back agent by default, then the pane" || bad "gate register: rc=$RC — $OUT $(cat "$HOME/client-calls.txt")"
grep -qx "gamma-rec-zed no-pane" "$HOME/client-pane-at-call.txt" && ok "gate: the pane did not exist when stackshot was asked (the pane starts only on the 200)" || bad "gate order: $(cat "$HOME/client-pane-at-call.txt")"
has "$OUT" "read back from the record" && ok "gate: the registration is read back" || bad "gate read-back line: $OUT"
tmux kill-session -t =gamma-rec-zed 2>/dev/null
creset; fakeenv "$(uuid 43)" gamma-rec-fronty
run gamma-rec-fronty --role fronty --front --mandate "front work" --lane subscription-1
[ "$RC" = 0 ] && grep -q "post project-agent projects/foo gamma-rec-fronty --role fronty --front --mandate front work --sender sala-spawn" "$HOME/client-calls.txt" && ok "gate: --front lists a front agent" || bad "gate front: rc=$RC — $OUT"
tmux kill-session -t =gamma-rec-fronty 2>/dev/null
# a project spawn of a name the record lacks, with a mandate: registered the same way (the role is the part after the project's name)
creset; fakeenv "$(uuid 44)" gamma-rec-newb
run gamma-rec-newb --project projects/foo --role back --mandate "newb work" --lane subscription-1
[ "$RC" = 0 ] && grep -q "post project-agent projects/foo gamma-rec-newb --role newb --back --mandate newb work --sender sala-spawn" "$HOME/client-calls.txt" && ok "gate: a project spawn of a name the record lacks (with its mandate): registered, then the pane" || bad "gate project register: rc=$RC — $OUT $(cat "$HOME/client-calls.txt")"
tmux kill-session -t =gamma-rec-newb 2>/dev/null
# a front project agent with no mandate has nothing to list it with: refused as before
creset; run gamma-rec-nofront --project projects/foo --role front
[ "$RC" = 3 ] && [ "$(cposts)" = 0 ] && ok "gate: a front project agent with no mandate: refused as before (exit 3), no call" || bad "gate no mandate: rc=$RC — $OUT"
# --dry-run asks nothing and makes nothing
creset; run gamma-rec-dry --role dry --mandate "dry" --dry-run
[ "$RC" = 0 ] && has "$OUT" "stackshot is asked to list it on projects/foo as a back agent" && [ "$(cposts)" = 0 ] && [ "$(sessions)" = "$S0" ] && ok "gate: --dry-run says it would register and asks nothing" || bad "gate dry: rc=$RC calls=$(cposts) — $OUT"

# stackshot's refusal (409, 403, 400): no pane, its reason printed, exit 6
for st in 409 403 400; do
    creset; echo "$st" > "$HOME/client-mode"; run gamma-rec-no$st --role r$st --mandate "no"
    [ "$RC" = 6 ] && has "$OUT" "[$st] stub reason $st" && has "$OUT" "so no session was made" && [ "$(sessions)" = "$S0" ] && ok "gate: stackshot answers $st: stackshot's reason is printed, exit 6, no pane" || bad "gate $st: rc=$RC sessions=$(sessions) — $OUT"
done
# stackshot unreachable: refused, no pane
creset; echo down > "$HOME/client-mode"; run gamma-rec-nodown --role nodown --mandate "no"
[ "$RC" = 6 ] && has "$OUT" "[0]" && [ "$(sessions)" = "$S0" ] && ok "gate: stackshot not reached: refused (exit 6), no pane" || bad "gate down: rc=$RC — $OUT"
# 200 but the record does not show it: no pane
creset; echo noshow > "$HOME/client-mode"; run gamma-rec-noshow --role noshow --mandate "no"
[ "$RC" = 6 ] && has "$OUT" "does not show it" && [ "$(sessions)" = "$S0" ] && ok "gate: the read-back fails: refused (exit 6), no pane left behind" || bad "gate noshow: rc=$RC sessions=$(sessions) — $OUT"
rm -f "$HOME/client-mode"
# the read-back failing leaves a name the record may or may not show: the refusal says to run the same spawn again
creset; echo noshow > "$HOME/client-mode"; run gamma-rec-noshow2 --role noshow2 --mandate "no"
[ "$RC" = 6 ] && has "$OUT" "run the same spawn again" && ok "gate: the read-back refusal says how to go on (run the same spawn again)" || bad "gate noshow retry text: rc=$RC — $OUT"
rm -f "$HOME/client-mode"
# stackshot said yes, and only the READ-BACK cannot be made (its live answer is not there and the published record is an hour old): no pane, and the message says the name IS registered
cp "$SALA_PROJECT_RECORD" "$HOME/rec-before-stale.json"
creset; echo stale > "$HOME/client-mode"; run gamma-rec-stale1 --role stale1 --mandate "no"
[ "$RC" = 6 ] && has "$OUT" "the name IS registered" && has "$OUT" "run the same spawn again" && has "$OUT" "stackshot's project record cannot answer" && [ "$(sessions)" = "$S0" ] && ok "gate: the registration is made and only the read-back cannot be (stale record): exit 6, no pane, the message says the name IS registered" || bad "gate stale read-back: rc=$RC sessions=$(sessions) — $OUT"
[ "$(grep -c '^post project-agent .* gamma-rec-stale1 ' "$HOME/client-calls.txt")" = 1 ] && ok "gate: exactly one registration call was made for it" || bad "stale: calls $(grep gamma-rec-stale1 "$HOME/client-calls.txt")"
rm -f "$HOME/client-mode"; cp "$HOME/rec-before-stale.json" "$SALA_PROJECT_RECORD"; rm -f "$HOME/rec-before-stale.json"   # the record as it was (fresh, without the stale one's entry)
# AFTER the 200 and the read-back the pane cannot be made (a local launch failure): the name is registered and no session exists. The message says so and how to retry,
# and the same spawn again succeeds without registering twice (the record lists the name now, so the pane simply starts)
eval "tmux() { if [ -e \"$HOME/tmux-fail-new\" ] && [ \"\${1:-}\" = new-session ]; then return 1; fi; command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
creset; fakeenv "$(uuid 45)" gamma-rec-rcv; : > "$HOME/tmux-fail-new"
run gamma-rec-rcv --role rcv --mandate "rcv work" --lane subscription-1
rm -f "$HOME/tmux-fail-new"
[ "$RC" != 0 ] && [ "$(cposts)" = 1 ] && ! tmux has-session -t =gamma-rec-rcv 2>/dev/null && has "$OUT" "'gamma-rec-rcv' is registered with stackshot on projects/foo" && has "$OUT" "run the same spawn again" && has "$OUT" "same --role, --front/--back and --mandate" \
    && ok "gate: registered, then the pane cannot be made: no session, the message says the name is registered and how to retry (rc $RC)" || bad "gate launch failure: rc=$RC calls=$(cposts) — $OUT"
fakeenv "$(uuid 45)" gamma-rec-rcv
run gamma-rec-rcv --role rcv --mandate "rcv work" --lane subscription-1
[ "$RC" = 0 ] && [ "$(cposts)" = 1 ] && tmux has-session -t =gamma-rec-rcv 2>/dev/null && ! has "$OUT" "is registered with stackshot on projects/foo but" && ok "gate: the same spawn again is idempotent: the pane starts, no second registration" || bad "gate repeat: rc=$RC calls=$(cposts) — $OUT"
tmux kill-session -t =gamma-rec-rcv 2>/dev/null
# a retry that names the other side is refused by the record (the registration's side is the record's), nothing registered twice
creset; : > "$HOME/tmux-fail-new"; run gamma-rec-rcv2 --project projects/foo --role back --mandate "rcv2 work" --lane subscription-1; rm -f "$HOME/tmux-fail-new"
run gamma-rec-rcv2 --project projects/foo --role front --mandate "rcv2 work" --lane subscription-1
[ "$RC" != 0 ] && [ "$(cposts)" = 1 ] && has "$OUT" "as a back agent" && ! tmux has-session -t =gamma-rec-rcv2 2>/dev/null && ok "gate: a retry that names the other side is refused by the record, nothing registered twice" || bad "gate repeat other side: rc=$RC calls=$(cposts) — $OUT"

# THE AGENT KEY comes after the roster: the gate's own checks have just read a roster without the new name, and stackshot's next one can trail the registration too
printf '#!/bin/sh\necho ssk_FAKEFAKEFAKE\n' > "$HOME/.local/bin/ssh"; chmod +x "$HOME/.local/bin/ssh"
rid_of() { python3 -I -c 'import json,sys; print(next((i for i,r in json.load(open(sys.argv[1]))["sessions"].items() if r.get("name")==sys.argv[2]), "none"))' "$HOME/.local/state/salamander/sessions.json" "$1"; }   # <name> → its registry id
creset; fakeenv "$(uuid 46)" gamma-rec-keyed; echo gamma-rec-keyed > "$HOME/roster-lag"; KN=gamma-rec-keyed
SALA_AGENT_KEY_MCP_URL=https://stackshot.example.test/mcp SALA_AGENT_KEY_PANES=gamma-rec-keyed SALA_AGENT_KEY_BOARD_HOST=board-host.example.test SALA_AGENT_KEY_ISSUE_CMD='issue {agent} {board}' \
    run gamma-rec-keyed --role keyed --mandate "keyed work" --lane subscription-1
KF="$HOME/.local/state/salamander/agent-keys/alpha-$(rid_of "$KN")"; [ "$RC" = 0 ] && [ -s "$KF.key" ] && [ ! -e "$HOME/roster-lag" ] && ok "agent key: a name just registered is waited for on the roster, and the pane's key is there before it launches" || bad "agent key after roster: rc=$RC $(grep gamma-rec-keyed "$HOME/.local/state/salamander/lanes.log") — $OUT"
LAUNCH=$(tmux capture-pane -J -p -S - -t =gamma-rec-keyed:0 2>&1)
has "$LAUNCH" "--mcp-config $KF.mcp.json" && ok "agent key: claude is launched with the pane's config file" || bad "agent key launch line: $LAUNCH"
tmux kill-session -t =gamma-rec-keyed 2>/dev/null
# two publish timers can put the name on the roster about two minutes late. The wait's own sleep only moves the shell's clock here, so 3 s polls cost no wall time
sleep() { if [ "${FUNCNAME[1]:-}" = spawn_await_roster ]; then SECONDS=$((SECONDS + $1)); else command sleep "$@"; fi; }
export -f sleep
creset; fakeenv "$(uuid 47)" gamma-rec-late; echo "gamma-rec-late 40" > "$HOME/roster-lag"; KN=gamma-rec-late
SALA_AGENT_KEY_MCP_URL=https://stackshot.example.test/mcp SALA_AGENT_KEY_PANES=gamma-rec-late SALA_AGENT_KEY_BOARD_HOST=board-host.example.test SALA_AGENT_KEY_ISSUE_CMD='issue {agent} {board}' \
    run gamma-rec-late --role late --mandate "late work" --lane subscription-1
LAUNCH=$(tmux capture-pane -J -p -S - -t =gamma-rec-late:0 2>&1)
KF="$HOME/.local/state/salamander/agent-keys/alpha-$(rid_of "$KN")"; [ "$RC" = 0 ] && [ -s "$KF.key" ] && [ ! -e "$HOME/roster-lag" ] && has "$LAUNCH" "--mcp-config $KF.mcp.json" && ok "agent key: a name the roster places after more than 90 s of polls still gets its key and launch line" || bad "agent key placed late: rc=$RC $(grep gamma-rec-late "$HOME/.local/state/salamander/lanes.log") — $LAUNCH"
tmux kill-session -t =gamma-rec-late 2>/dev/null
creset; fakeenv "$(uuid 48)" gamma-rec-never; echo "gamma-rec-never 1000" > "$HOME/roster-lag"; KN=gamma-rec-never
SALA_AGENT_KEY_MCP_URL=https://stackshot.example.test/mcp SALA_AGENT_KEY_PANES=gamma-rec-never SALA_AGENT_KEY_BOARD_HOST=board-host.example.test SALA_AGENT_KEY_ISSUE_CMD='issue {agent} {board}' \
    run gamma-rec-never --role never --mandate "never work" --lane subscription-1
KF="$HOME/.local/state/salamander/agent-keys/alpha-$(rid_of "$KN")"; [ "$RC" = 0 ] && [ "${KF##*/}" != none ] && [ ! -e "$KF.key" ] && tmux has-session -t =gamma-rec-never 2>/dev/null && grep gamma-rec-never "$HOME/.local/state/salamander/lanes.log" | grep -q "the pane launches without its key: .*the roster does not place gamma-rec-never" \
    && ok "agent key: a name the roster never places ends the wait, and the pane launches without its key, logged" || bad "agent key never placed: rc=$RC $(grep gamma-rec-never "$HOME/.local/state/salamander/lanes.log") — $OUT"
tmux kill-session -t =gamma-rec-never 2>/dev/null; unset -f sleep; rm -f "$HOME/roster-lag" "$HOME/.local/bin/ssh"
# A SUB-PAGE (or a page with a hub: line) is no hub page: stackshot keeps the agents map on the hub page and answers a 400 for any other. The spawn lists the agent on the hub page, before any pane
HUBREC='{"projects/foo": {"gamma-rec-main": [true, "Rowan contact (record)"]}, "projects/foo/sub": {}, "projects/foo/sub/deep": {}, "example/comp": {}}'
hubrec() { mkrec 5 "$HUBREC"; python3 - "$SALA_PROJECT_RECORD" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
for v in d["projects"].values():
    if v["key"] == "example/comp": v["hub"] = "projects/foo"
json.dump(d, open(p, "w"))
PY
}
hubrec; creset; S0=$(sessions)
fakeenv "$(uuid 71)" gamma-rec-subp
run gamma-rec-subp --project projects/foo/sub --role back --mandate "sub work" --lane subscription-1
[ "$RC" = 0 ] && [ "$(cposts)" = 1 ] && grep -q "post project-agent projects/foo gamma-rec-subp --role subp --back --mandate sub work --sender sala-spawn" "$HOME/client-calls.txt" && has "$OUT" "projects/foo/sub is not a hub page: its agents map is kept on projects/foo" && tmux has-session -t =gamma-rec-subp 2>/dev/null \
    && ok "hub: a spawn on a sub-page lists the agent on its hub page (projects/foo), says so, and starts the pane" || bad "hub sub-page: rc=$RC calls=$(cat "$HOME/client-calls.txt") — $OUT"
[ "$(cat "$HOME/client-pane-at-call.txt")" = "gamma-rec-subp no-pane" ] && ok "hub: the registration was asked before the pane existed" || bad "hub pane at call: $(cat "$HOME/client-pane-at-call.txt")"
tmux kill-session -t =gamma-rec-subp 2>/dev/null
creset; fakeenv "$(uuid 72)" gamma-rec-deepp
run gamma-rec-deepp --project projects/foo/sub/deep --role back --mandate "deep work" --lane subscription-1
[ "$RC" = 0 ] && grep -q "post project-agent projects/foo gamma-rec-deepp --role deepp --back" "$HOME/client-calls.txt" && ok "hub: a page two levels down lists on the top-level hub page" || bad "hub deep: rc=$RC calls=$(cat "$HOME/client-calls.txt") — $OUT"
tmux kill-session -t =gamma-rec-deepp 2>/dev/null
creset; fakeenv "$(uuid 73)" gamma-rec-linked
run gamma-rec-linked --project example/comp --role back --mandate "linked work" --lane subscription-1
[ "$RC" = 0 ] && grep -q "post project-agent projects/foo gamma-rec-linked --role linked --back" "$HOME/client-calls.txt" && ok "hub: a page whose record entry names a hub lists on that hub page" || bad "hub line: rc=$RC calls=$(cat "$HOME/client-calls.txt") — $OUT"
tmux kill-session -t =gamma-rec-linked 2>/dev/null
creset; echo 400 > "$HOME/client-mode"; S0=$(sessions); run gamma-rec-subno --project projects/foo/sub --role back --mandate "sub work"
[ "$RC" = 6 ] && [ "$(sessions)" = "$S0" ] && [ "$(cat "$HOME/client-pane-at-call.txt")" = "gamma-rec-subno no-pane" ] && ok "hub: a refusal on the hub page still ends before any pane (exit 6, no session)" || bad "hub refused: rc=$RC sessions=$(sessions) — $OUT"
rm -f "$HOME/client-mode"
creset; run gamma-rec-subdry --project projects/foo/sub --role back --mandate "sub work" --dry-run
[ "$RC" = 0 ] && has "$OUT" "list it on projects/foo as a back agent" && [ "$(cposts)" = 0 ] && [ "$(sessions)" = "$S0" ] && ok "hub: the dry run names the hub page and asks nothing" || bad "hub dry: rc=$RC — $OUT"
# THE NAME of a sub-page's agent is asked about on the page it will be listed on. The stub answers as stackshot's get agent-name does: a sub-page (or a page with a hub: line) is code hub
# for every name; on a hub page every name is valid, as with a listing page whose sub-pages share its name space, or ($HOME/namecheck-clash) every name is the 409's code clash
cat > "$HOME/sub-namecheck" <<'EOF'
#!/usr/bin/env python3
import json, os, sys
home, key, names = os.environ["HOME"], sys.argv[1], sys.argv[2:]
open(home + "/sub-namecheck-calls.txt", "a").write(key + "\n")
code = "hub" if key.count("/") > 1 or key == "example/comp" else "clash" if os.path.exists(home + "/namecheck-clash") else "ok"
print(json.dumps({"results": [{"name": n, "valid": code == "ok", "code": code, "reason": "" if code == "ok" else "refused (%s)" % code} for n in names]}))
EOF
chmod +x "$HOME/sub-namecheck"
subsugg() { : > "$HOME/sub-namecheck-calls.txt"; SALA_AGENT_NAME_CMD="$HOME/sub-namecheck" run "$@"; }
for k in projects/foo/sub projects/foo/sub/deep example/comp; do
    hubrec; subsugg --suggest-name --project "$k" --role back
    [ "$RC" = 0 ] && grep -qE '^[a-z0-9-]+$' <<< "$OUT" && [ "$(cat "$HOME/sub-namecheck-calls.txt")" = projects/foo ] \
        && ok "hub name: a suggestion for $k asks about projects/foo, the page it is listed on ($OUT)" || bad "hub name $k: rc=$RC asked=$(cat "$HOME/sub-namecheck-calls.txt") — $OUT"
done
creset; subsugg --project projects/foo/sub --role back --mandate "sub work" --lane subscription-1 --dry-run
[ "$RC" = 0 ] && has "$OUT" "list it on projects/foo as a back agent" && ok "hub name: a spawn with no name on a sub-page gets one and lists it on the hub page" || bad "hub name unnamed spawn: rc=$RC — $OUT"
: > "$HOME/namecheck-clash"; subsugg --suggest-name --project projects/foo/sub --role back
[ "$RC" = 1 ] && has "$OUT" "[clash]" && [ "$(wc -l < "$HOME/sub-namecheck-calls.txt")" = 1 ] && ok "hub name: a clash on the listing page is reported, asked once, no other name made up" || bad "hub name clash: rc=$RC — $OUT"
rm -f "$HOME/namecheck-clash"
# the extra agent of a sub-page's lead (<lead>-N) is registered on the hub page under the sub-page's own name, and started, once stackshot takes it there
mkrec 5 '{"projects/foo": {"gamma-rec-main": [true, "contact"], "gamma-rec-sub-lead": [false, "sub lead"]}, "projects/foo/sub": {}}'; creset
run --suggest-name --project projects/foo/sub --role back --numbered-of gamma-rec-sub-lead; numbered=$OUT
fakeenv "$(uuid 74)" "$numbered"; run "$numbered" --project projects/foo/sub --role back --mandate "sub work" --lane subscription-1
[ "$numbered" = gamma-rec-sub-lead-2 ] && [ "$RC" = 0 ] && grep -q "post project-agent projects/foo gamma-rec-sub-lead-2 " "$HOME/client-calls.txt" && tmux has-session -t =gamma-rec-sub-lead-2 2>/dev/null \
    && ok "hub name: a sub-page lead's numbered agent is listed on the hub page and started" || bad "hub numbered: name=$numbered rc=$RC calls=$(cat "$HOME/client-calls.txt") — $OUT"
tmux kill-session -t =gamma-rec-sub-lead-2 2>/dev/null
mkrec 5 "$REC"; creset

# a real spawn with --role none: the pane starts, the row has the project, no role and no_role=1, nothing is registered with stackshot
creset; run gamma-rec-sess --project projects/foo --role none
[ "$RC" = 0 ] && [ "$(sregf gamma-rec-sess no_role)" = "projects/foo None 1" ] && [ "$(cposts)" = 0 ] && tmux has-session -t =gamma-rec-sess 2>/dev/null && ok "--role none: the pane starts, the row has the project and no_role=1 and no role, nothing registered" || bad "role none real: rc=$RC row='$(sregf gamma-rec-sess no_role)' — $OUT"
[ "$(tmux display -p -t gamma-rec-sess:0 '#{pane_current_path}' 2>/dev/null)" = "$HOME" ] && ok "--role none: the pane starts in \$HOME, not in SALA_BACK_CWD" || bad "role none pane cwd: '$(tmux display -p -t gamma-rec-sess:0 '#{pane_current_path}' 2>/dev/null)' (home $HOME, back $BACKD)"
tmux kill-session -t =gamma-rec-sess 2>/dev/null

# THE EXEMPTION'S REACH on a project spawn: it skips the requirement to be listed, never the role of a name the record DOES list
mkrec 5 '{"projects/foo": {"gamma-rec-main": [true, "main"], "gamma-rec-test-role": [false, "back one"], "gamma-rec-probe-front": [true, "front one"]}}'; creset
run gamma-rec-test-role --project projects/foo --role front --mandate "x" --dry-run
[ "$RC" = 1 ] && has "$OUT" "lists 'gamma-rec-test-role' on projects/foo as a back agent" && has "$OUT" "not a front agent" && [ "$(cposts)" = 0 ] && ok "exempt name, listed with the other role: a --project spawn is refused (exit 1), as for any name" || bad "exempt role mismatch: rc=$RC — $OUT"
run gamma-rec-probe-front --project projects/foo --role back --mandate "x" --dry-run
[ "$RC" = 1 ] && has "$OUT" "lists 'gamma-rec-probe-front' on projects/foo as a front agent" && ok "exempt name (*-probe-*), listed as front, spawned back: refused" || bad "exempt role mismatch 2: rc=$RC — $OUT"
run gamma-rec-test-role --project projects/foo --role back --mandate "x" --dry-run
[ "$RC" = 0 ] && has "$OUT" "on its agents map: back one" && ok "exempt name, listed with the same role: passes, the record's line is shown" || bad "exempt role match: rc=$RC — $OUT"
echo down > "$HOME/client-mode"
run gamma-rec-test-fresh --project projects/foo --role back --mandate "x" --dry-run
[ "$RC" = 0 ] && has "$OUT" "not checked (a throwaway's name" && [ "$(cposts)" = 0 ] && ok "exempt name the record does not list: still no registration, no stackshot call" || bad "exempt unlisted project spawn: rc=$RC — $OUT"
rm -f "$HOME/client-mode"; mkrec 5 "$REC"
# the queue: an exit 6 is stuck with no claude -p (no pane was made)
: > "$POSTS"; rm -f "$HOME/helper-runs.txt"; echo 409 > "$HOME/client-mode"
enq spawn gamma-rec-opq --project projects/foo --role back --mandate "queue work" --from sala-test-h --words "spawn opq"
tick; waitfor "[ -f '$DONE/$ID.op' ]" 120
[ "$(mval "$ID" state)" = stuck ] && has "$(mval "$ID" result)" "exited 6" && has "$(mval "$ID" result)" "stackshot would not register the agent" && [ "$(runs)" = 0 ] && ! tmux has-session -t =gamma-rec-opq 2>/dev/null && ok "gate through the queue: exit 6 is stuck with no claude -p and no pane" || bad "gate op: $(cat "$OPS/$ID.op" "$DONE/$ID.op" 2>/dev/null)"
rm -f "$HOME/client-mode"

# THE EXCEPTIONS (a closed list, one function): each class skips the check, so a stackshot that is down asks nothing and refuses nothing
echo down > "$HOME/client-mode"; creset; echo down > "$HOME/client-mode"
for ex in scratch-abc gamma-rec-check-1 gamma-rec-test-1 gamma-rec-probe-1; do
    run "$ex" --dry-run
    [ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn '$ex'" && ok "gate exception: $ex (a throwaway's name): no check" || bad "gate exception $ex: rc=$RC — $OUT"
done
run --dry-run; [ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn 'scratch-" && ok "gate exception: no name at all (an auto-generated throwaway): no check" || bad "gate exception generated: rc=$RC — $OUT"
run gamma-rec-side-wren70 --side --project projects/foo --item board#9001 --dry-run
[ "$RC" = 0 ] && ok "gate exception: a side session (spawn --side): no check" || bad "gate exception side: rc=$RC — $OUT"
[ "$(cposts)" = 0 ] && ok "gate exceptions: stackshot was not asked at all" || bad "gate exceptions asked: $(cat "$HOME/client-calls.txt")"
SALA_SHELL_SESSION=sala-shell agent_gate_exempt sala-shell 0 0 >/dev/null && ok "gate exception: sala's own shell session (SALA_SHELL_SESSION)" || bad "gate exception shell"
agent_gate_exempt gamma-rec-zzz 0 0 >/dev/null && bad "gate exception: an ordinary agent name is not exempt" || ok "gate: an ordinary agent name is not on the exceptions list"
agent_gate_exempt gamma-rec-zzz 1 0 >/dev/null && ok "gate exception: the side flag" || bad "gate exception side flag"
agent_gate_exempt gamma-rec-zzz 0 1 >/dev/null && ok "gate exception: the generated flag" || bad "gate exception generated flag"
rm -f "$HOME/client-mode"

echo "== agent_name_check (spawn --suggest-name): stackshot's name check when it answers, sala's own suggestion when it does not (a stub command)"
cat > "$HOME/fake-namecheck" <<'EOF'
#!/bin/bash
# <key> <name> [<name> ...] (stackshot's `client.py get agent-name` form) → stackshot's answer: the FIRST name invalid (taken), the others valid; $HOME/namecheck-mode:
#   allbad | 404 | garbage | slow | prefix | listed | pending | hub | retired (every name invalid with that code, `listed` only for the first)
key=$1; shift; echo "$key $(IFS=,; echo "$*")" >> "$HOME/namecheck-calls.txt"
mode=$(cat "$HOME/namecheck-mode" 2>/dev/null)
case "$mode" in
    404) echo "stackshot: no such route [404]" >&2; exit 1 ;;
    garbage) echo "<html>not json</html>"; exit 0 ;;
    slow) sleep 30; exit 0 ;;
esac
python3 -c '
import json, sys
mode, key, ns = sys.argv[1], sys.argv[2], sys.argv[3:]
texts = {"prefix": "an agent of %s is called gamma-rec-<role>" % key, "listed": "already listed on %s" % key, "pending": "pending for another sender on %s" % key,
         "hub": "%s is a hub: its agents are not changed" % key, "retired": "%s is retired" % key, "allbad": "taken in stub"}
if mode in texts:
    res = [{"name": n, "valid": False, "code": ("listed" if mode == "listed" and i == 0 else "prefix" if mode == "listed" else "taken" if mode == "allbad" else mode), "reason": texts[mode]} for i, n in enumerate(ns)]
    print(json.dumps({"results": res, "first_free": None, "prefixes": ["gamma-rec"]}))
else:
    print(json.dumps({"results": [{"name": n, "valid": i > 0, "code": "ok" if i > 0 else "taken", "reason": "" if i > 0 else "taken in stub"} for i, n in enumerate(ns)], "first_free": ns[1] if len(ns) > 1 else None, "prefixes": ["gamma-rec"]}))
' "$mode" "$key" "$@"
EOF
chmod +x "$HOME/fake-namecheck"; : > "$HOME/namecheck-calls.txt"; rm -f "$HOME/namecheck-mode"
export SALA_AGENT_NAME_CMD="$HOME/fake-namecheck"
out=$(agent_name_check projects/foo gamma-rec-a gamma-rec-b gamma-rec-c); rc=$?
[ "$rc" = 0 ] && [ "$out" = gamma-rec-b ] && [ "$(cat "$HOME/namecheck-calls.txt")" = "projects/foo gamma-rec-a,gamma-rec-b,gamma-rec-c" ] && ok "name check: the first name stackshot calls valid is the answer; the key and the names are passed as one comma list" || bad "name check: rc=$rc out=$out calls=$(cat "$HOME/namecheck-calls.txt")"
echo allbad > "$HOME/namecheck-mode"; out=$(agent_name_check projects/foo gamma-rec-a gamma-rec-b); rc=$?
[ "$rc" = 2 ] && has "$out" "gamma-rec-a: taken in stub" && ok "name check: none valid: rc 2 with the reasons" || bad "name check allbad: rc=$rc out=$out"
# stackshot's live codes (stubs, never the real endpoint): the reason and the code reach the caller; a `listed` name is "already ours" (rc 3, no refusal); pending, hub and retired are not valid
echo prefix > "$HOME/namecheck-mode"; out=$(agent_name_check projects/foo gamma-foo-zz); rc=$?
[ "$rc" = 2 ] && [ "$out" = "gamma-foo-zz: an agent of projects/foo is called gamma-rec-<role> [prefix]" ] && ok "name check: a prefix refusal's text and code are printed to the caller (rc 2)" || bad "name check prefix: rc=$rc out=$out"
echo listed > "$HOME/namecheck-mode"; out=$(agent_name_check projects/foo gamma-rec-a gamma-rec-b); rc=$?
[ "$rc" = 3 ] && has "$out" "gamma-rec-a: already on the record: already listed on projects/foo [listed]" && ok "name check: a listed name is \"already ours\" (rc 3), not a refusal" || bad "name check listed: rc=$rc out=$out"
for m in pending hub retired; do
    echo "$m" > "$HOME/namecheck-mode"; out=$(agent_name_check projects/foo gamma-rec-a); rc=$?
    [ "$rc" = 2 ] && has "$out" "[$m]" && ok "name check: code $m is not valid (rc 2), the reason printed" || bad "name check $m: rc=$rc out=$out"
done
rm -f "$HOME/namecheck-mode"
many=(); for i in $(seq 1 25); do many+=("gamma-rec-n$i"); done; : > "$HOME/namecheck-calls.txt"
out=$(agent_name_check projects/foo "${many[@]}"); n=$(cut -d' ' -f2 "$HOME/namecheck-calls.txt" | tr ',' '\n' | wc -l)
[ "$n" = 20 ] && ok "name check: stackshot's 20-name limit is respected (25 candidates, 20 asked)" || bad "name check limit: asked $n"
for m in 404 garbage; do
    echo "$m" > "$HOME/namecheck-mode"; out=$(agent_name_check projects/foo gamma-rec-a gamma-rec-b); rc=$?
    [ "$rc" = 1 ] && [ -z "$out" ] && ok "name check: an answer that is $m (the route is not live): unavailable, nothing printed" || bad "name check $m: rc=$rc out=$out"
done
echo slow > "$HOME/namecheck-mode"; out=$(SALA_AGENT_NAME_TIMEOUT=1 agent_name_check projects/foo gamma-rec-a); rc=$?
[ "$rc" = 1 ] && ok "name check: a timeout is unavailable" || bad "name check slow: rc=$rc"
out=$(SALA_AGENT_NAME_CMD="$HOME/nowhere" agent_name_check projects/foo gamma-rec-a); rc=$?
[ "$rc" = 1 ] && ok "name check: a command that does not exist is unavailable" || bad "name check missing cmd: rc=$rc"
out=$(SALA_AGENT_NAME_CMD="" agent_name_check projects/foo gamma-rec-a); rc=$?
[ "$rc" = 1 ] && ok "name check: an empty command is never asked" || bad "name check empty: rc=$rc"
# --suggest-name uses it: the first candidate stackshot calls invalid is skipped
rm -f "$HOME/namecheck-mode"; : > "$HOME/namecheck-calls.txt"
run --suggest-name --project projects/foo --role back --prefix gamma-rec
n1=$(cut -d' ' -f2 "$HOME/namecheck-calls.txt" | head -1 | cut -d, -f1)
[ "$RC" = 0 ] && [ -n "$n1" ] && [ "$OUT" != "$n1" ] && has "$(cut -d' ' -f2 "$HOME/namecheck-calls.txt" | head -1)" "$OUT" && ok "--suggest-name: skips the candidate stackshot calls invalid and prints the next ($n1 skipped, $OUT)" || bad "suggest with check: rc=$RC out=$OUT calls=$(cat "$HOME/namecheck-calls.txt")"
# with the route not live (404, garbage, no client) the suggestion is sala's own, said calmly
for m in 404 garbage; do
    echo "$m" > "$HOME/namecheck-mode"; run --suggest-name --project projects/foo --role back --prefix gamma-rec
    [ "$RC" = 0 ] && grep -qE '^gamma-rec-[a-z0-9]+$' <<< "$OUT" && ! has "$OUT" "stackshot" && ok "--suggest-name with the check $m: sala's own suggestion, nothing alarming ($OUT)" || bad "suggest fallback $m: rc=$RC — $OUT"
done
SALA_AGENT_NAME_CMD="" run --suggest-name --project projects/foo --role back --prefix gamma-rec
[ "$RC" = 0 ] && grep -qE '^gamma-rec-[a-z0-9]+$' <<< "$OUT" && ok "--suggest-name with no name-check command: sala's own suggestion" || bad "suggest no cmd: rc=$RC — $OUT"
# stackshot ANSWERED and calls none of the candidates valid (taken, a prefix it does not know, a retired, hidden or hub project): no unchecked numbered name comes back,
# stackshot's own reasons are printed and the exit is nonzero; the unavailable cases above keep sala's own suggestion
for m in allbad prefix retired hub pending listed; do
    echo "$m" > "$HOME/namecheck-mode"; run --suggest-name --project projects/foo --role back --prefix gamma-rec
    [ "$RC" != 0 ] && ! grep -qE '^gamma-rec-[a-z0-9]+$' <<< "$OUT" && grep -qE '^   gamma-rec-[a-z0-9]+: ' <<< "$OUT" && has "$OUT" "stackshot answered and calls none of the names it was asked about valid" && ok "--suggest-name, stackshot answers $m for every candidate: no name returned, its reason printed (exit $RC)" || bad "suggest all invalid ($m): rc=$RC — $OUT"
done
echo allbad > "$HOME/namecheck-mode"; run --project projects/foo --role back --mandate "m" --dry-run
[ "$RC" != 0 ] && has "$OUT" "no free agent name for projects/foo" && ok "a spawn with no NAME and no valid candidate stops (nonzero), no unchecked name used" || bad "spawn no name, none valid: rc=$RC — $OUT"
unset SALA_AGENT_NAME_CMD; rm -f "$HOME/namecheck-mode"
echo "== a member's own two agents (SALA_MEMBER_AGENTS, contrib/member): on no project's map, taken from the board record's front and back"
# the stub answers `get roster` with the board record's named agents in $HOME/member-fields (none: the client cannot answer) and refuses anything else
cat > "$HOME/member-client.py" <<'PY'
import datetime, json, os, sys
home = os.environ["HOME"]; a = sys.argv[1:]
agents = json.load(open(home + "/member-agents")) if os.path.exists(home + "/member-agents") else {}
if a[:2] != ["get", "roster"] or not os.path.exists(home + "/member-fields"):
    sys.stderr.write("stackshot: not reached [0] connection refused\n"); sys.exit(1)
print(json.dumps({"schema": 1, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "board": "alpha", "agents": agents, "projects": {}, "fields": json.load(open(home + "/member-fields"))}))
PY
mkrec 5 "$REC"; creset; mkdir -p "$HOME/cos/front" "$HOME/cos/back"; S0=$(sessions)
export SALA_STACKSHOT_CLIENT="$HOME/member-client.py"
echo '{"front": "acme-cos", "back": "acme-cos-back"}' > "$HOME/member-fields"
# mrow <name> → "<role> <throwaway>" of its registry row
mrow() { python3 -I -c '
import json, sys
def rows(x):
    if isinstance(x, dict):
        if x.get("name") == sys.argv[2]: yield x
        for v in x.values(): yield from rows(v)
    elif isinstance(x, list):
        for v in x: yield from rows(v)
for r in rows(json.load(open(sys.argv[1]))): print(r.get("role") or "-", r.get("throwaway") or "-")
' "$SALA_SESSIONS_FILE" "$1"; }
run acme-cos --lane subscription-1
[ "$RC" = 3 ] && [ "$(sessions)" = "$S0" ] && ok "a machine with no SALA_MEMBER_AGENTS: the board record naming a front changes nothing, the gate refuses the name (exit 3)" || bad "member unset: rc=$RC — $OUT"
# THE BOARD'S OWN PAIR ON NO PROJECT (no SALA_MEMBER_AGENTS): the roster lists each with no project and names them front and back
echo '{"acme-cos": {"board": "alpha", "front": true, "projects": []}, "acme-cos-back": {"board": "alpha", "front": false, "projects": []}}' > "$HOME/member-agents"
n=90
for side in front back; do
    name=acme-cos; [ "$side" = back ] && name=acme-cos-back; n=$((n + 1))
    fakeenv "$(uuid $n)" "$name"; run "$name" --lane subscription-1
    [ "$RC" = 0 ] && [ "$(mrow "$name")" = "$side -" ] && ok "the board's own $side agent on no project spawns: role $side, no throwaway tag" || bad "board $side: rc=$RC row=$(mrow "$name") — $OUT"
    tmux kill-session -t "=$name" 2>/dev/null
done
fakeenv "$(uuid 93)" acme-cos; run acme-cos --role x --mandate m --back
[ "$RC" = 0 ] && [ "$(mrow acme-cos)" = "front -" ] && ok "the board's front agent asked for with register words is admitted as the board's own, its role the board's, nothing listed" || bad "board front --back: rc=$RC row=$(mrow acme-cos) — $OUT"
tmux kill-session -t =acme-cos 2>/dev/null
# --project: the pair is listed nowhere again (the stub client refuses every post, so a listing call would stop the spawn)
n=93
for side in front back; do
    name=acme-cos; [ "$side" = back ] && name=acme-cos-back; n=$((n + 1))
    fakeenv "$(uuid $n)" "$name"; run "$name" --project projects/foo --role "$side" --mandate "the board's own" --lane subscription-1
    [ "$RC" = 0 ] && has "$OUT" "not listed: the board's own $side agent, on no project" && [ "$(mrow "$name")" = "$side -" ] && ok "--project spawn of the board's $side agent on no project: not listed again, the row takes the role" || bad "board $side --project: rc=$RC row=$(mrow "$name") — $OUT"
    tmux kill-session -t "=$name" 2>/dev/null
done
S0=$(sessions); run acme-cos --project projects/foo --role back --mandate m
[ "$RC" != 0 ] && has "$OUT" "takes the role the board gives: --role front" && [ "$(sessions)" = "$S0" ] && ok "--project spawn of the board's front agent as back: refused" || bad "board front as back: rc=$RC — $OUT"
run acme-cos --project projects/foo --role none
[ "$RC" != 0 ] && has "$OUT" "takes another name" && [ "$(sessions)" = "$S0" ] && ok "a session with no agent role does not take the board's front agent's name" || bad "board front --role none: rc=$RC — $OUT"
# the roster cannot answer: a name the last roster kept here gives as one of the pair stops, with a project and without, with register words, with none and with no agent role; a dry run says so and goes on
mv "$HOME/member-fields" "$HOME/member-fields.away"; KEPT="$SALA_STATE_DIR/record-live/roster.json"
for args in "acme-cos --project projects/foo --role front --mandate m" "acme-cos-back --project projects/foo --role back --mandate m" "acme-cos --role x --mandate m" "acme-cos-back --role x --back --mandate m" "acme-cos" "acme-cos --project projects/foo --role none"; do
    run $args --dry-run; r1=$RC o1=$OUT; run $args
    [ "$RC" = 6 ] && has "$OUT" "the last one kept here names" && ! has "$OUT" "asked to list it" && ! has "$OUT" "REGISTER:" && [ "$(sessions)" = "$S0" ] && ok "the roster cannot answer, spawn $args: a name of the pair is refused (exit 6), nothing listed, no pane" || bad "no roster, $args: rc=$RC — $OUT"
    [ "$r1" = 0 ] && has "$o1" "the last one kept here names" && has "$o1" "the spawn itself stops here (exit 6)" && ! has "$o1" "asked to list it" && ok "its dry run says so and is not refused" || bad "no roster, $args --dry-run: rc=$r1 — $o1"
done
# any other name goes on to stackshot's own answer (this stub refuses every post)
for args in "gamma-rec-nine --project projects/foo --role back" "gamma-rec-nine --role nine"; do
    run $args --mandate m --dry-run; r1=$RC o1=$OUT; run $args --mandate m
    [ "$r1" = 0 ] && has "$o1" "asked to list it" && [ "$RC" = 6 ] && has "$OUT" "did not register" && ! has "$OUT" "roster cannot answer" && ok "the roster cannot answer, spawn $args: another name is not stopped by it, stackshot is asked to list it" || bad "other name, $args: rc=$r1/$RC — $o1 / $OUT"
done
run gamma-scratch-nine --project projects/foo --role none --dry-run
[ "$RC" = 0 ] && ! has "$OUT" "roster cannot answer" && ok "the roster cannot answer, --role none: another name is not stopped by it" || bad "other name, --role none: rc=$RC — $OUT"
for i in 1 2; do
    fakeenv "$(uuid 9$((i + 4)))" gamma-rec-worker; run gamma-rec-worker --project projects/foo --role back --mandate m --lane subscription-1
    [ "$RC" = 0 ] && tmux has-session -t =gamma-rec-worker 2>/dev/null && ok "the roster cannot answer: a session the record lists starts, run $i" || bad "known session, run $i: rc=$RC — $OUT"
    tmux kill-session -t =gamma-rec-worker 2>/dev/null
done
# which kept roster counts: the newer of the last live answer and the file copy, whatever its age; one that cannot be read is passed over; none at all stops nobody
kept() { printf '{"schema":1,"generated":"%s","board":"alpha","agents":{},"projects":{},"fields":{"front":"%s"}}\n' "$2" "$3" > "$1"; }
pair() { SALA_ROSTER_FILE="$HOME/copy.json" run acme-cos --project projects/foo --role front --mandate m --dry-run; }
kept "$HOME/copy.json" 2020-01-01T00:00:00Z acme-cos; kept "$KEPT" 2020-01-02T00:00:00Z someone-else; pair
[ "$RC" = 0 ] && has "$OUT" "asked to list it" && ok "the last live answer is the newer and names another agent: not stopped" || bad "kept live newer: rc=$RC — $OUT"
kept "$HOME/copy.json" 2020-01-03T00:00:00Z acme-cos; pair
has "$OUT" "the last one kept here names" && ok "the file copy is the newer and names it: a stop" || bad "kept copy newer: rc=$RC — $OUT"
echo '{' > "$HOME/copy.json"; pair; o1=$OUT; kept "$KEPT" 2020-01-02T00:00:00Z acme-cos; pair
has "$o1" "asked to list it" && has "$OUT" "the last one kept here names" && ok "a copy that cannot be read is passed over for the other one" || bad "kept broken: $o1 / $OUT"
rm -f "${KEPT:?}" "$HOME/copy.json"; pair
[ "$RC" = 0 ] && has "$OUT" "asked to list it" && ok "no roster was ever kept here: no name is stopped" || bad "none kept: rc=$RC — $OUT"
mv "$HOME/member-fields.away" "$HOME/member-fields"
rm -f "$HOME/member-agents"
export SALA_MEMBER_AGENTS="acme-cos acme-cos-back"
n=80
for side in front back; do
    name=acme-cos; [ "$side" = back ] && name=acme-cos-back; n=$((n + 1))
    fakeenv "$(uuid $n)" "$name"; run "$name" --lane subscription-1
    at=$(tmux display -p -t "$name:0" '#{pane_current_path}' 2>/dev/null)
    [ "$RC" = 0 ] && [ "$at" = "$(cd "$HOME/cos/$side" && pwd -P)" ] && [ "$(mrow "$name")" = "$side -" ] \
        && ok "member $side agent: spawns with no project, in ~/cos/$side, role $side and no throwaway tag" || bad "member $side: rc=$RC cwd=$at row=$(mrow "$name") — $OUT"
    tmux kill-session -t "=$name" 2>/dev/null
done
S0=$(sessions)
run acme-other
[ "$RC" = 3 ] && ok "a member machine: a name that is not one of its two is refused as before" || bad "member other: rc=$RC — $OUT"
echo '{"front": "acme-cos", "back": "acme-cos-back", "builder": "acme-build"}' > "$HOME/member-fields"
run acme-build
[ "$RC" = 3 ] && ok "a member machine: another agent the board record names is refused" || bad "member builder: rc=$RC — $OUT"
echo '{"front": "someone-else"}' > "$HOME/member-fields"
run acme-cos
[ "$RC" = 3 ] && ok "a name in SALA_MEMBER_AGENTS that the board record names as neither front nor back is refused" || bad "member not named: rc=$RC — $OUT"
rm -f "$HOME/member-fields" "$SALA_PROJECT_RECORD"; rm -f "${SALA_ROSTER_FILE:-$(dirname "$SALA_PROJECT_RECORD")/roster.json}"
run acme-cos
[ "$RC" = 6 ] && has "$OUT" "stackshot client install" && [ "$(sessions)" = "$S0" ] && ok "a member agent with a board record that cannot answer: refused (exit 6), no pane, the client's install is named" || bad "member no record: rc=$RC — $OUT"
unset SALA_MEMBER_AGENTS; rm -f "$HOME/member-client.py"
unset SALA_STACKSHOT_CLIENT SALA_READBACK_WAIT SALA_READBACK_POLL SALA_PROJECT_RECORD
# ONE FRONT AGENT: with SALA_CHAT_SESSION set, a front spawn of any other name is refused before a pane is made; back and none are not
SALA_CHAT_SESSION=gamma-chat run gamma-foo-two --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "SALA_CHAT_SESSION=gamma-chat" && has "$OUT" "--role back" && ok "SALA_CHAT_SESSION set: a second front agent is refused (the message names the setting and says a lead is --role back)" || bad "second front: rc=$RC — $OUT"
SALA_CHAT_SESSION=gamma-chat run --project projects/foo --role front --dry-run
[ "$RC" != 0 ] && has "$OUT" "SALA_CHAT_SESSION=gamma-chat" && ok "SALA_CHAT_SESSION set: a front spawn with no name is refused too" || bad "front, no name: rc=$RC — $OUT"
SALA_CHAT_SESSION=gamma-chat run gamma-foo-bk --project projects/foo --role back --mandate "work" --dry-run
! has "$OUT" "SALA_CHAT_SESSION=" && ok "SALA_CHAT_SESSION set: --role back is not refused" || bad "back with setting: rc=$RC — $OUT"
SALA_CHAT_SESSION=gamma-chat run gamma-foo-nr --project projects/foo --role none --dry-run
! has "$OUT" "SALA_CHAT_SESSION=" && ok "SALA_CHAT_SESSION set: --role none is not refused" || bad "none with setting: rc=$RC — $OUT"
SALA_CHAT_SESSION=gamma-chat run gamma-chat --project projects/foo --role front --dry-run
! has "$OUT" "SALA_CHAT_SESSION=gamma-chat is set" && ok "SALA_CHAT_SESSION set: the chat session's own name is not refused by the gate" || bad "chat itself: rc=$RC — $OUT"
[ -z "$(tmux list-sessions 2>/dev/null | grep gamma-foo-two)" ] && ok "a refused second front made no session" || bad "a session exists after the refusal"
[ "$(sessions)" = "$S0" ] && ok "the gate section left no session behind" || bad "gate sessions: $(sessions) (was $S0)"

# A CLAUDE CODE FIRST-RUN DIALOG (lib/spawn.sh, spawn_ready): a spawn whose pane never shows a composer types nothing, says what it is
# stopped at and fails. The screens are Claude Code 2.1.358's. SALA_SPAWN_CWD: the folder a spawn with no --cwd starts in.
D="$HOME/dialog.txt"; DK="$HOME/dialog-keys.txt"
tmux set-environment -g FAKE_PROMPT_FILE "$D"; tmux set-environment -g FAKE_PROMPT_KEY_LOG "$DK"
dialog() {  # <label> <screen> <a line of it>
    printf '%s\n' "$2" > "$D"; rm -f "$DK"; : >> "$TYPED"; n=$(wc -l < "$TYPED"); fakeenv "$(uuid "$4")" "gamma-test-dlg$4"
    SALA_SPAWN_READY_WAIT=3 run "gamma-test-dlg$4" --mandate "do the work"
    [ "$RC" != 0 ] && has "$OUT" "$3" && has "$OUT" "was not typed" && ! has "$OUT" "✅ spawned" && ok "$1: the spawn fails and says what it is stopped at" || bad "$1: rc=$RC — $OUT"
    [ "$(wc -l < "$TYPED")" = "$n" ] && [ ! -s "$DK" ] && ok "$1: nothing is typed into it, no key sent" || bad "$1: typed '$(tail -n +"$((n+1))" "$TYPED")' keys '$(cat "$DK" 2>/dev/null)'"
    tmux kill-session -t "=gamma-test-dlg$4" 2>/dev/null
}
RULE='────────────────────────────────────────'
dialog "the folder trust question" "$RULE
 Trust this folder?
 ❯ No, exit
   Yes, I trust this folder
 enter to confirm · esc to cancel" "Trust this folder?" 71
dialog "the theme question" " Choose the text style that looks best with your terminal
 ❯ ✔ Auto (match terminal)
     Dark mode
 ↑/↓ to navigate · enter to continue · ctrl+t to disable highlighting" "Choose the text style" 72
dialog "the security notes" " Security notes:
 1. Claude can make mistakes.
 Press Enter to continue" "Security notes:" 73
dialog "a numbered menu with no footer" "$RULE
 Pick one to continue
 ❯ 1. Yes, proceed
   2. No, exit" "Pick one to continue" 74
rm -f "$D"; tmux set-environment -g -u FAKE_PROMPT_FILE; tmux set-environment -g -u FAKE_PROMPT_KEY_LOG
mkdir -p "$HOME/work"
SALA_SPAWN_CWD="$HOME/work" run gamma-test-wd --dry-run
[ "$RC" = 0 ] && has "$OUT" "cwd $HOME/work" && ok "SALA_SPAWN_CWD: a spawn with no --cwd starts there" || bad "spawn cwd: rc=$RC — $OUT"
SALA_SPAWN_CWD="$HOME/work" run gamma-test-wd --cwd "$HOME" --dry-run
[ "$RC" = 0 ] && ! has "$OUT" "cwd $HOME/work" && ok "SALA_SPAWN_CWD: --cwd wins" || bad "spawn cwd with --cwd: rc=$RC — $OUT"
SALA_SPAWN_CWD="$HOME/no-such-dir" run gamma-test-wd --dry-run
[ "$RC" != 0 ] && has "$OUT" "SALA_SPAWN_CWD" && ok "SALA_SPAWN_CWD set but missing: refused" || bad "spawn cwd missing: rc=$RC — $OUT"

echo "== a box with no stackshot key: a plain spawn has no board to ask; a keyed one refuses as before; local names still collide"
# the account's home is this sandbox too, by a stub getent; the stub client fails every call
printf '#!/bin/sh\necho "u:x:0:0::%s:/bin/sh"\n' "$HOME" > "$HOME/.local/bin/getent"; chmod +x "$HOME/.local/bin/getent"
echo 'import sys; sys.exit(1)' > "$HOME/board-client.py"
export SALA_STACKSHOT_CLIENT="$HOME/board-client.py" SALA_PROJECT_RECORD="$HOME/projects.json"
CFG="$HOME/.config/stackshot"; rm -rf "$HOME/.config/stackshot"; rm -f "$SALA_PROJECT_RECORD"
# an items command (tests/lib.sh sets one) and a pane's agent key (left by the sections above) are both keys: take them away
SAVED_ITEMS_CMD=$SALA_RETIRE_ITEMS_CMD; export SALA_RETIRE_ITEMS_CMD=''
KEYS="$HOME/.local/state/salamander/agent-keys"; rm -rf "$HOME/.local/state/salamander/agent-keys"
keyless_plans() {  # <what is on the box>
    run gamma-keyless-plain --dry-run
    [ "$RC" = 0 ] && has "$OUT" "[dry-run] would spawn 'gamma-keyless-plain'" && has "$OUT" "this machine has no stackshot key" && ok "no key, $1: a plain spawn passes" || bad "keyless, $1: rc=$RC — $OUT"
}
keyless_plans "no address file"
mkdir -p "$CFG"; echo "https://board.example.com" > "$CFG/client.url"; keyless_plans "an address file"
printf '[client]\nurl = "https://board.example.com"\n' > "$CFG/stackshot.toml"; keyless_plans "an address in the settings file"
fakeenv "$(uuid 81)" gamma-keyless-plain; run gamma-keyless-plain
[ "$RC" = 0 ] && has "$OUT" "gamma-keyless-plain" && tmux has-session -t "=gamma-keyless-plain" 2>/dev/null && ok "no key: the real spawn makes the session, with no override" || bad "keyless real spawn: rc=$RC — $OUT"
run gamma-keyless-plain
[ "$RC" != 0 ] && has "$OUT" "tmux session 'gamma-keyless-plain' already exists" && ok "no key: a name already live is still refused" || bad "keyless collision: rc=$RC — $OUT"
tmux kill-session -t "=gamma-keyless-plain" 2>/dev/null
run gamma-keyless-plain --role worker --mandate "do the work" --dry-run
[ "$RC" = 6 ] && ok "no key: a spawn that asks to be registered is still refused" || bad "keyless register: rc=$RC — $OUT"
run gamma-keyless-plain --project projects/foo --role front --dry-run
[ "$RC" = 6 ] && ok "no key: a project spawn is still refused" || bad "keyless project: rc=$RC — $OUT"
keyed_refuses() {  # <what makes it keyed>
    run gamma-keyless-plain --dry-run
    [ "$RC" = 6 ] && has "$OUT" "stackshot's project record cannot answer (" && ok "keyed ($1): the spawn is refused" || bad "keyed, $1: rc=$RC — $OUT"
}
: > "$CFG/client.token"; keyed_refuses "a token, the board not reached"
chmod 000 "$CFG/client.token"; keyed_refuses "a token that cannot be read"; rm -f "$CFG/client.token"
ln -s "$HOME/no-such-token" "$CFG/client.token"; keyed_refuses "a token that is a link to nothing"; rm -f "$CFG/client.token"
STACKSHOT_CLIENT_PASS=x keyed_refuses "a pass in the environment"
printf '[paths\n' > "$CFG/stackshot.toml"; keyed_refuses "a settings file that cannot be parsed"; rm -f "$HOME/.config/stackshot/stackshot.toml"
SALA_RETIRE_ITEMS_CMD=true keyed_refuses "an items command"
mkdir -p "$KEYS"; : > "$KEYS/gamma-some-pane.key"; keyed_refuses "a pane's agent key"
rm -rf "$HOME/.config/stackshot" "$HOME/.local/state/salamander/agent-keys"; rm -f "$HOME/.local/bin/getent" "$HOME/board-client.py"
export SALA_RETIRE_ITEMS_CMD=$SAVED_ITEMS_CMD; unset SALA_STACKSHOT_CLIENT

[ "$fail" = 0 ] && echo "spawn: pass" || echo "spawn: FAIL"
exit $fail
