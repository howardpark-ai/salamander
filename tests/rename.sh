#!/usr/bin/env bash
# `sala rename` has stackshot rename OLD's entry on the project's page in place, and a status it cannot read is unknown, not busy (
# Tue Oct 27th 2026; lib/rename.sh, lib/common.sh "THE RENAME RENAMES ITS ENTRY"). Until then a NEW its project's page did not list was refused
# (only the page's keeper could unblock it) and a pane whose registry row gave no status was waited on for 2 h. Isolated HOME, a private tmux
# socket, the compiled fake claude (tests/fake-claude.c). the
# project record a file in the contract's schema, and stackshot's client.py a stub (SALA_STACKSHOT_CLIENT) that logs its arguments and answers
# in the real client's words per mode: no network, no stackshot write, no real pane. Cases: a dry run prints the plan and calls nothing; "renamed"
# (the call is `post project-agent-rename <hub> OLD NEW --sender sala-rename`, nothing else) and the rename goes on; "already renamed" is
# taken only as the retry of a rename sala started (after an unreached call) and refused otherwise; 409, 404, 403 and an unreachable stackshot
# are refusals that rename nothing (tmux session and pane map unchanged); no client, and a hand rename (--sync), never call; an unreadable
# status goes ahead, a busy one is still named. The spawn window: a session whose spawn has not landed its pane-map row yet (a young
# session, or a spawn operation in flight) is waited for, its registry entry and its row on one budget; any other session without them, and
# --sync, is refused at once (exit 4 for the row). A side spawn's .side file lands later still, and the side-or-in-place decision waits for it on
# the same budget (the last section: lands 3 s late = the side plan; never = the in-place plan after the wait; a non-side session and --sync
# never wait; the spawn operation's own --side decides over the name).
# A SIDE SESSION renamed to an agent name (the last section): with a side record the rename lists NEW through `post project-agent
# <project> NEW --role R --front --mandate L --sender sala-web` (the stub's client-mode-agent: recorded, 403, 400, 409, unreachable) and then ends
# the record (side/retired/, registry side fields cleared, row tagged project / front); a refusal renames nothing and keeps the record; no project
# on the record or its origin is refused in --dry-run; the origin's project is the fallback; an already listed NEW makes no call; --sync never calls.
# WITH SALA_CHAT_SESSION SET (the last section; every other case runs with it unset): a renamed side session lists no agent (no call, also on a stale
# record) and its side record ends as above; its row gets the project (the record's, else the origin's; none = the same refusal) and no_role=1, no role,
# so it shows as a session made by hand; the unregistered watch posts nothing about it.
# A --dry-run run directly inside OLD's own pane (TMUX_PANE set) says nothing is typed (a pane cannot type into itself) and names the queued
# `sala op rename` path that types from outside; with no TMUX_PANE, as the queue's unit runs it, the plan types /rename itself.
# THE PROJECT RECORD DECIDES (a section of its own): whether a rename has an entry to rename is read from stackshot's project record alone (no pages.py exists any more)
# (a name some page reader answered "no project page", exit 0, once read as listed and left the entry under the old name): OLD on a project's agents map and
# NEW on none = the call with the record's project key; NEW listed, or OLD on no map = no call; a stale or missing record refuses with its reason, nothing renamed,
# --sync goes on with the reason on stderr; no record and no stackshot on the box = nothing to ask.
# Usage: bash tests/rename.sh   (exit 0 = pass; ~40 s)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_CHAT_SESSION
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null
as_op_unit
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/work"
touch "$HOME/.claude/salamander-rc.stopped"
cc -o "$HOME/.local/bin/claude" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
export PATH="$HOME/.local/bin:$PATH"; export FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="cat >> $POSTS"
export SALA_AUTO_UPDATE=off SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT"
SALA="$ROOT/bin/salamander"; SOCK="sala-rename-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
RP=""
cleanup() {
    local f p
    [ -n "$RP" ] && kill "$RP" 2>/dev/null
    for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    for p in $(pgrep -x claude); do [ "$HOME/.local/bin/claude" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done   # only our fakes
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
U1=aaaaaaaa-0000-4000-8000-000000000001 U2=aaaaaaaa-0000-4000-8000-000000000002 U3=aaaaaaaa-0000-4000-8000-000000000003
U4=aaaaaaaa-0000-4000-8000-000000000004 U5=aaaaaaaa-0000-4000-8000-000000000005 U6=aaaaaaaa-0000-4000-8000-000000000006
U7=aaaaaaaa-0000-4000-8000-000000000007 U8=aaaaaaaa-0000-4000-8000-000000000008 U9=aaaaaaaa-0000-4000-8000-000000000009
U10=aaaaaaaa-0000-4000-8000-00000000000a U11=aaaaaaaa-0000-4000-8000-00000000000b
TYPED="$HOME/typed.log"; CALLS="$HOME/client-calls.txt"
row() { awk -F'\t' -v s="$1" '$1==s' "$MAP" 2>/dev/null; }
regfile() { echo "$HOME/.claude/sessions/$(claude_pid_under "$(tmux display -p -t "$1" '#{pane_pid}')").json"; }
hand() { $T new-session -d -s "$1" -c "$3" -e FAKE_SESSION_ID="$2" -e FAKE_NAME="$1" -e FAKE_LOG="$FAKE_LOG" -e FAKE_TYPED_LOG="$TYPED"; $T send-keys -t "$1" 'claude' Enter; }
setname() { python3 - "$(regfile "$1")" "$2" <<'PY'
import json, sys; p = sys.argv[1]; d = json.load(open(p)); d["name"] = sys.argv[2]; json.dump(d, open(p, "w"))
PY
}
dropstatus() { python3 - "$(regfile "$1")" "$2" <<'PY'
import json, sys; p = sys.argv[1]; d = json.load(open(p))
if sys.argv[2] == "drop": d.pop("status", None)
else: d["status"] = sys.argv[2]
json.dump(d, open(p, "w"))
PY
}
calls() { local n=0 l; [ -r "$CALLS" ] || { echo 0; return; }; { while IFS= read -r l || [ -n "$l" ]; do n=$((n + 1)); done < "$CALLS"; } 2>/dev/null; echo "$n"; }

# stackshot's side, stubbed. The project record: a file in the contract's schema (below); client.py: logs its arguments (one line, fields split by \x1f) and answers in the real
# client's words per mode in $HOME/client-mode: renamed (default; moves the entry in the record), already (200 "already renamed"), 409, 404, 403, unreachable ([0]), garbage (exit 0, not JSON)
cat > "$HOME/fake-client.py" <<'PY'
import json, os, sys
home = os.environ["HOME"]
a = sys.argv[1:]
if a[:2] == ["get", "project"]:   # the READ-BACK: stackshot's live answer for a project, from the record file; counted apart from the posts ($HOME/readback-calls.txt)
    open(home + "/readback-calls.txt", "a").write(a[2] + "\n")
    if os.path.exists(home + "/readback-mode") and open(home + "/readback-mode").read().strip() == "down":
        print("stackshot: project not read [0] URLError: <urlopen error [Errno 111] Connection refused>", file=sys.stderr); sys.exit(1)
    rec = json.load(open(home + "/projects.json"))
    for pr in rec["projects"].values():
        if pr["key"] == a[2]: print(json.dumps(pr)); sys.exit(0)
    print("stackshot: no such project [404]", file=sys.stderr); sys.exit(1)
if a[:2] in (["get", "state-files"], ["get", "projects-record"], ["get", "roster"]):   # the project record and the board's roster: sala asks stackshot for them first (lib/stackshot_record.py); this stub gives neither, so the record's file copy answers (tests/recordlive.sh tests the live answers); not counted
    print("stackshot: %s not read [0] URLError: <urlopen error [Errno 111] Connection refused>" % a[1], file=sys.stderr); sys.exit(1)
open(home + "/client-calls.txt", "a").write("\x1f".join(sys.argv[1:]) + "\n")
mode = open(home + "/client-mode").read().strip() if os.path.exists(home + "/client-mode") else "renamed"
if a[:2] == ["post", "project-agent"]:   # a side session becoming an agent: the real client prints its refusals on stdout, exit 1
    amode = open(home + "/client-mode-agent").read().strip() if os.path.exists(home + "/client-mode-agent") else "recorded"
    project, name = a[2], a[3]
    arefusals = {"403": f"stackshot: agent not listed [403] refused: {project} is hidden, not listed. List it again first with `client.py post project-list --key {project}`, then add the agent",
                 "400": f"stackshot: agent not listed [400] {name!r} does not start with the project's name: an agent of {project} is called gamma-foo-<role>",
                 "409": f"stackshot: agent not listed [409] {name} was already registered for {project} by another session (x) and its page line is still owed",
                 "unreachable": "stackshot: agent not listed [0] URLError: <urlopen error [Errno 111] Connection refused>"}
    if amode in arefusals: print(arefusals[amode]); sys.exit(1)
    mand = a[a.index("--mandate") + 1] if "--mandate" in a else ""
    if amode == "norecord": print(f"Recorded in prj_example ({project}): {name}"); sys.exit(0)   # a 200 that changes nothing in the record: what the read-back must catch
    if True:
        rp = home + "/projects.json"; rec = json.load(open(rp))
        for pr in rec["projects"].values():
            if pr["key"] == project: pr["agents"][name] = {"front": "--front" in a, "role": a[a.index("--role") + 1] if "--role" in a else "x", "mandate_line": mand}
        json.dump(rec, open(rp, "w"))
    print(f"Recorded in prj_example ({project}) in stackshot's record only: the page line is still owed. Add `{name}: {mand}` under `agents:`")
    sys.exit(0)
if a[:2] != ["post", "project-agent-rename"] or len(a) < 5: print("usage: client.py post project-agent-rename <project> <OLD> <NEW> [--sender <label>]", file=sys.stderr); sys.exit(1)
project, old, new = a[2], a[3], a[4]
refusals = {"409": f"stackshot: agent not renamed [409] {new} is already listed on {project}",
            "404": f"stackshot: agent not renamed [404] {old} is not listed on {project}",
            "409busy": f"stackshot: agent not renamed [409] a rename of {project} is in progress",
            "403": "stackshot: agent not renamed [403] refused: only the web form may rename an agent's entry on a page: `sender` must be a label in [project_agent] form_senders and the token must be a machine in form_machines",
            "unreachable": "stackshot: agent not renamed [0] URLError: <urlopen error [Errno 111] Connection refused>"}
if mode in refusals: print(refusals[mode], file=sys.stderr); sys.exit(1)
if mode == "garbage": print("<html>not json</html>"); sys.exit(0)
front = old != "sala-test-o2"
role = new.split("-", 2)[2] if new.count("-") >= 2 else "?"
line = "builds the foo things" if front else "watches the foo inbox"
if mode == "already" and old == "sala-test-o4":   # the earlier rename (sala started it) did happen on stackshot's side: the record already shows NEW and not OLD (the other "already" case, o3, is not sala's: nothing is read back there)
    rp = home + "/projects.json"; rec = json.load(open(rp))
    for pr in rec["projects"].values():
        if pr["key"] == project and old in pr["agents"]: pr["agents"][new] = pr["agents"].pop(old)
    json.dump(rec, open(rp, "w"))
if mode == "renamed":
    rp = home + "/projects.json"; rec = json.load(open(rp))   # stackshot rewrites its record a few minutes later: the entry moves to NEW
    for pr in rec["projects"].values():
        if pr["key"] == project and old in pr["agents"]: pr["agents"][new] = pr["agents"].pop(old)
    json.dump(rec, open(rp, "w"))
print(json.dumps({"project": "prj_example", "key": project, "result": "renamed" if mode in ("renamed", "noshow") else "already renamed", "old": old, "new": new,
                  "front": front, "role": role, "mandate": line, "note": "stub"}))
PY
python3 - "$HOME/projects.json" <<'PY'
import datetime, json, sys
def agents(*names): return {n: {"front": n != "sala-test-o2", "role": "builder", "mandate_line": "builds the foo things"} for n in names}
foo = {"gamma-foo-main": {"front": True, "role": "main", "mandate_line": "the front door"}}
# the names a case renames in place are on the record, as stackshot's record has an agent its project lists; every other name is on none
foo.update(agents("sala-test-o1", "sala-test-o2", "sala-test-o3", "sala-test-o4", "sala-test-side-l2", "sala-test-nw1", "sala-test-side-l5", "sala-test-r2", "gamma-foo-dup"))
ax = {"delta-ax-main": {"front": True, "role": "main", "mandate_line": "the front door"}, "sala-test-r1": {"front": True, "role": "engineer", "mandate_line": "builds the ax things"}}
d = {"schema": 1, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
     "projects": {"prj_example": {"id": "prj_example", "key": "projects/foo", "keeper": "gamma-foo-main", "agents": foo},
                  "prj_ax": {"id": "prj_ax", "key": "projects/bar", "keeper": "delta-ax-main", "agents": ax}},
     "by_key": {"projects/foo": "prj_example", "projects/bar": "prj_ax"}}
json.dump(d, open(sys.argv[1], "w"))
PY
export SALA_PROJECT_RECORD="$HOME/projects.json" SALA_STACKSHOT_CLIENT="$HOME/fake-client.py"
# The record is written once at the top; the readers refuse a copy older than 600 s by default, and a loaded runner can take longer than that
# to reach the later cases (seen in CI). Half an hour keeps the fixture fresh for the whole run; the stale case (d) writes one that is an hour old.
export SALA_PROJECT_RECORD_MAX_AGE=1800
unset SALA_AGENT_CHECK SALA_RENAME_SENDER
mode() { printf '%s\n' "$1" > "$HOME/client-mode"; }
# stackshot's pure name check (`get agent-name`), stubbed through SALA_AGENT_NAME_CMD: the answer per mode in $HOME/name-mode (ok default, prefix, format, clash, listed, pending, down, garbage); the key and names are its arguments, each call logged
cat > "$HOME/fake-name.sh" <<'SH'
#!/bin/sh
m=$(cat "$HOME/name-mode" 2>/dev/null || echo ok); shift; echo "$*" >> "$HOME/name-calls.txt"
case "$m" in down) exit 1 ;; garbage) echo "<html>no</html>"; exit 0 ;; esac
n=$1
case "$m" in
  ok) printf '{"results":[{"name":"%s","valid":true,"code":"ok","reason":"free"}]}\n' "$n" ;;
  *) printf '{"results":[{"name":"%s","valid":false,"code":"%s","reason":"%s is refused here (%s)"}]}\n' "$n" "$m" "$n" "$m" ;;
esac
SH
chmod +x "$HOME/fake-name.sh"; export SALA_AGENT_NAME_CMD="$HOME/fake-name.sh"
namemode() { printf '%s\n' "$1" > "$HOME/name-mode"; }
untouched() { tmux has-session -t "=$1" 2>/dev/null && ! tmux has-session -t "=$2" 2>/dev/null && [ "$(slurp "$MAP")" = "$MAP_BEFORE" ]; }   # <OLD> <NEW>: the rename changed nothing
refused() {  # <label> <OLD> <NEW> <expected text>: runs the rename, expects a refusal naming the text, one stackshot call, nothing changed
    local n0 out rc; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
    out=$("$SALA" rename "$2" "$3" 2>&1); rc=$?
    echo "$out" | sed 's/^/    /' | cut -c1-300
    [ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: " && has "$out" "$4" && [ "$(calls)" = $((n0 + 1)) ] && untouched "$2" "$3" \
        && ok "$1: refused with stackshot's reason, one call, tmux session and pane map unchanged" || bad "$1: rc=$rc calls=$(calls) (was $n0)"
}

echo "== setup: six sessions made by hand and adopted (o3 is the one the refusals are tried on)"
for i in 1 2 3 4 5 6; do eval "u=\$U$i"; hand sala-test-o$i "$u" "$HOME/work"; done; fake_up sala-test-o1 sala-test-o2 sala-test-o3 sala-test-o4 sala-test-o5 sala-test-o6
. "$LIB_COMMON"; MAP="$SALA_SIDECAR"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
for i in 1 2 3 4 5 6; do "$SALA" adopt sala-test-o$i >/dev/null 2>&1; done
[ "$(wc -l < "$MAP")" = 6 ] && ok "six rows in the pane map" || bad "map: $(slurp "$MAP")"
MAP_BEFORE=$(slurp "$MAP")

echo "== --dry-run: says what it would ask stackshot, calls nothing, writes nothing"
setname sala-test-o1 gamma-foo-hosting
out=$("$SALA" rename sala-test-o1 gamma-foo-hosting --dry-run 2>&1); rc=$?
echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && has "$out" "rename 'sala-test-o1' to 'gamma-foo-hosting' on projects/foo's page, in place (stackshot: post project-agent-rename, label sala-rename)" \
    && ok "the plan names the page, the call and the label" || bad "dry run: rc=$rc"
[ "$(calls)" = 0 ] && ok "no stackshot call made" || bad "calls: $(slurp "$CALLS")"
untouched sala-test-o1 gamma-foo-hosting && ok "tmux session and pane map untouched" || bad "after the dry run: $(tmux ls 2>&1 | head -3) / $(slurp "$MAP")"

echo "== the plan asks stackshot's name check: a NEW its project refuses is refused at queue time with stackshot's reason; an unreachable check does not refuse"
for m in prefix format clash; do
    namemode "$m"; out=$("$SALA" rename sala-test-o1 gamma-foo-hosting --dry-run 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed" && has "$out" "gamma-foo-hosting is refused here ($m)" && [ "$(calls)" = 0 ] \
        && ok "name check says $m: the dry run (the plan) refuses with its reason, no post call" || bad "name check $m: rc=$rc $out"
done
out=$("$SALA" rename sala-test-o1 gamma-foo-hosting 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "is refused here (clash)" && untouched sala-test-o1 gamma-foo-hosting && [ "$(calls)" = 0 ] \
    && ok "the real run refuses the same way before anything is typed or posted" || bad "real run clash: rc=$rc $out"
for m in listed pending ok; do
    namemode "$m"; out=$("$SALA" rename sala-test-o1 gamma-foo-hosting --dry-run 2>&1); rc=$?
    [ "$rc" = 0 ] && ok "name check says $m: the plan is not refused (the rename decides that itself)" || bad "name check $m: rc=$rc $out"
done
out=$("$SALA" rename sala-test-o1 gamma-foo-hosting --dry-run 2>&1)
has "$out" "stackshot's name check (get agent-name) takes 'gamma-foo-hosting'" && ok "a passed check is said in the plan" || bad "no check line: $out"
for m in down garbage; do
    namemode "$m"; out=$("$SALA" rename sala-test-o1 gamma-foo-hosting --dry-run 2>&1); rc=$?
    [ "$rc" = 0 ] && has "$out" "was not checked against projects/foo's naming rules" \
        && ok "name check $m: not refused, and the plan says the name was not checked" || bad "name check $m: rc=$rc $out"
done
namemode ok
[ "$(calls)" = 0 ] && ok "no stackshot post call was made by any of these" || bad "calls: $(slurp "$CALLS")"

echo "== --dry-run run directly inside OLD's own pane (TMUX_PANE set): the self text says what is true; run from outside it, the runner's line"
O1PANE=$(tmux display -p -t sala-test-o1 '#{pane_id}')
out=$(TMUX_PANE="$O1PANE" "$SALA" rename sala-test-o1 gamma-foo-selfcase --dry-run 2>&1); rc=$?
echo "$out" | sed 's/^/    /'
[ "$rc" = 0 ] && has "$out" "a direct run inside this pane, which cannot type into itself: nothing typed" && has "$out" "/rename gamma-foo-selfcase has to be typed in the pane by hand if it is not 'gamma-foo-selfcase' yet" \
    && has "$out" 'a queued `sala op rename sala-test-o1 gamma-foo-selfcase` types it from outside once the pane is idle' && ! has "$out" "type /rename gamma-foo-selfcase here yourself" && ! has "$out" "it is this pane" && ! has "$out" "type /rename gamma-foo-selfcase (pane now:" \
    && ok "a direct run in the pane: nothing typed, the text names the hand step and the queued path that types from outside" || bad "self dry run: rc=$rc — $out"
out=$("$SALA" rename sala-test-o1 gamma-foo-selfcase --dry-run 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "type /rename gamma-foo-selfcase (pane now:" && ! has "$out" "cannot type into itself" \
    && ok "the same dry run with no TMUX_PANE (the queue runner's): it types /rename itself" || bad "runner dry run: rc=$rc — $out"
[ "$(calls)" = 0 ] && untouched sala-test-o1 gamma-foo-hosting && ok "still no call, nothing changed" || bad "after the self dry runs: $(slurp "$CALLS") / $(slurp "$MAP")"

echo "== the note store is relabeled through a scratch file that never stays in TMPDIR"
SCR="$HOME/scratch"; mkdir -p "$SCR" "$HOME/failawk"; NOTES_F="$SALA_LOG_DIR/salamander-notes.tsv"
printf '1\tsala-test-o1\t%s\t2026-01-01T00:00:00Z\t0\t-\t-\tremember this\n2\tsala-test-o2\t%s\t2026-01-01T00:00:00Z\t0\t-\t-\tand this\n' "$U1" "$U2" > "$NOTES_F"
printf '#!/bin/sh\ncase "$*" in *salamander-notes*) exit 1 ;; esac\nexec %s "$@"\n' "$(command -v awk)" > "$HOME/failawk/awk"; chmod +x "$HOME/failawk/awk"   # fails only on the note store
scratch_left() { ls -A "$SCR" 2>/dev/null | tr '\n' ' '; }

echo "== renamed: stackshot renames OLD's entry in place and the rename goes on"
out=$(TMPDIR="$SCR" "$SALA" rename sala-test-o1 gamma-foo-hosting 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-230
[ "$rc" = 0 ] && has "$out" "✅ 'sala-test-o1' is now 'gamma-foo-hosting'" && ok "renamed (rc 0)" || bad "rename: rc=$rc"
[ "$(calls)" = 1 ] && [ "$(slurp "$CALLS")" = $'post\x1fproject-agent-rename\x1fprojects/foo\x1fsala-test-o1\x1fgamma-foo-hosting\x1f--sender\x1fsala-rename' ] \
    && ok "one call: post project-agent-rename projects/foo sala-test-o1 gamma-foo-hosting --sender sala-rename (no role, side or line sent)" || bad "client calls: $(slurp "$CALLS" | tr '\037' ' ')"
has "$out" "'sala-test-o1' is now 'gamma-foo-hosting' on projects/foo's page (stackshot, in place): front agent, role hosting, line: builds the foo things" && ok "the output says what stackshot answered" || bad "no rename note"
tmux has-session -t =gamma-foo-hosting 2>/dev/null && [ -n "$(row gamma-foo-hosting)" ] && [ -z "$(row sala-test-o1)" ] && ok "tmux session and map row follow the name" || bad "after the rename: $(slurp "$MAP")"
awk -F'\t' -v u="$U1" '$3==u {print $2}' "$NOTES_F" | grep -qx gamma-foo-hosting && [ -z "$(scratch_left)" ] && ok "the open note follows the new name and the relabel left TMPDIR empty" || bad "note row: $(slurp "$NOTES_F" | head -2); TMPDIR holds: $(scratch_left)"

echo "== a background entry, and SALA_RENAME_SENDER as the label"
setname sala-test-o2 gamma-foo-watch-2
out=$(TMPDIR="$SCR" PATH="$HOME/failawk:$PATH" SALA_RENAME_SENDER=other-label "$SALA" rename sala-test-o2 gamma-foo-watch-2 2>&1); rc=$?   # the note store's awk fails here
last=$(tail -1 "$CALLS" | tr '\037' ' ')
[ -z "$(scratch_left)" ] && has "$out" "the note store was locked" && ok "the relabel's awk failing: the rename goes on, the scratch file is not left in TMPDIR" || bad "after a failed relabel TMPDIR holds: $(scratch_left); out: $out"
[ "$rc" = 0 ] && [ "$last" = "post project-agent-rename projects/foo sala-test-o2 gamma-foo-watch-2 --sender other-label" ] && has "$out" "background agent, role watch-2, line: watches the foo inbox" \
    && ok "label other-label; stackshot's answer (background) is relayed" || bad "back agent: rc=$rc $last"

echo "== refusals: 409, 404, 403, an unreachable stackshot, an answer that is not JSON: nothing renamed each time"
setname sala-test-o3 gamma-foo-baz; setname sala-test-o4 gamma-foo-qux
mode 409; refused "409 (NEW is already listed)" sala-test-o4 gamma-foo-qux "stackshot: agent not renamed [409] gamma-foo-qux is already listed on projects/foo"
mode 404; refused "404 (OLD is not listed)" sala-test-o3 gamma-foo-baz "stackshot: agent not renamed [404] sala-test-o3 is not listed on projects/foo"
mode 403; refused "403 (not the form)" sala-test-o4 gamma-foo-qux "stackshot: agent not renamed [403] refused: only the web form may rename an agent's entry on a page"
mode garbage; refused "exit 0 but not JSON" sala-test-o3 gamma-foo-baz "unreadable answer"
mode unreachable; refused "stackshot unreachable" sala-test-o4 gamma-foo-qux "[0] URLError"
[ -s "$SALA_STATE_DIR/rename-listed.tsv" ] && grep -q "sala-test-o4.gamma-foo-qux" "$SALA_STATE_DIR/rename-listed.tsv" && ! grep -q "sala-test-o3" "$SALA_STATE_DIR/rename-listed.tsv" \
    && ok "only the unreached call is remembered as started (its outcome is unknown); the clear refusals are not" || bad "marker file: $(slurp "$SALA_STATE_DIR/rename-listed.tsv" 2>&1)"

echo "== already renamed: success only for a rename sala started (the retry after the unreached call), refused otherwise"
mode already; refused "already renamed, not started here" sala-test-o3 gamma-foo-baz "this machine did not start that rename"
n0=$(calls)
out=$("$SALA" rename sala-test-o4 gamma-foo-qux 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-260
[ "$rc" = 0 ] && has "$out" "'gamma-foo-qux' was already listed on projects/foo's page in place of 'sala-test-o4' (stackshot: already renamed): taken as the retry of the rename sala started earlier" \
    && has "$out" "✅ 'sala-test-o4' is now 'gamma-foo-qux'" && [ "$(calls)" = $((n0 + 1)) ] && tmux has-session -t =gamma-foo-qux 2>/dev/null && ok "the retry goes on, and the log line says it was taken as a retry" || bad "already renamed retry: rc=$rc"
mode renamed

echo "== the READ-BACK: after stackshot's yes the record must show the change, or nothing is typed or renamed here"
export SALA_READBACK_WAIT=2 SALA_READBACK_POLL=1
# (a) stackshot says renamed but its record still lists OLD and not NEW (the record lags; it was seen to take 91 to 158 s): the pane step is handed to the background worker (the same path as a
# busy pane); nothing is typed or renamed now and the run does not die; the worker reads back again each try, and gives up visibly (its post) when the record never shows it
export SALA_RENAME_RETRY_EVERY=1 SALA_RENAME_RETRY_TRIES=2
mode noshow; n0=$(calls); MAP_BEFORE=$(slurp "$MAP"); : > "$HOME/readback-calls.txt"; TYPED0=$(slurp "$TYPED"); : > "$POSTS"; : > "$SALA_LOG_DIR/salamander-rename.log"
out=$("$SALA" rename gamma-foo-qux gamma-foo-quux 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-300
[ "$rc" = 0 ] && has "$out" "its record does not show it yet" && has "$out" "retrying every minute for 2 h in the background" && ! has "$out" "RENAME-WORKER" \
    && [ -s "$HOME/readback-calls.txt" ] && untouched gamma-foo-qux gamma-foo-quux && [ "$(slurp "$TYPED")" = "$TYPED0" ] \
    && ok "read-back exhausted after a 200: handed to the retry worker (exit 0, no die), nothing typed, the tmux session and the pane map unchanged" || bad "read-back lag: rc=$rc calls=$(calls) (was $n0) — $out"
waitfor "grep -q 'could not be renamed in 2 h' '$SALA_LOG_DIR/salamander-rename.log' 2>/dev/null" 60 \
    && [ "$(nposts "Rename of gamma-foo-qux gave up")" = 1 ] && untouched gamma-foo-qux gamma-foo-quux && [ "$(slurp "$TYPED")" = "$TYPED0" ] \
    && ok "the worker read back again each try, then gave up with the failure post; the pane still has its name" || bad "worker give-up: $(slurp "$SALA_LOG_DIR/salamander-rename.log" | tail -3) / posts: $(slurp "$POSTS")"
# under the queue (SALA_OP_ID set) the hand-off exits 7 and names the worker's pid, so the op can wait for it; the worker posts nothing of its own then
: > "$POSTS"
out=$(SALA_OP_ID=1760000000-9 "$SALA" rename gamma-foo-qux gamma-foo-quux 2>&1); rc=$?
wpid=$(sed -n 's/^RENAME-WORKER \([0-9][0-9]*\)$/\1/p' <<< "$out" | tail -1)
[ "$rc" = 7 ] && [ -n "$wpid" ] && has "$out" "retrying every minute" && ok "under the queue: exit 7 and the worker's pid on a RENAME-WORKER line" || bad "queue hand-off: rc=$rc — $out"
waitfor "! kill -0 '$wpid' 2>/dev/null" 60 && [ "$(nposts "gave up")" = 0 ] && untouched gamma-foo-qux gamma-foo-quux && ok "the queue's worker ended and posted nothing itself (the op's own post tells the result)" || bad "queue worker: pid $wpid posts: $(slurp "$POSTS")"
unset SALA_RENAME_RETRY_EVERY SALA_RENAME_RETRY_TRIES
# (b) the success path says it read the record back
mode renamed; : > "$HOME/readback-calls.txt"; setname gamma-foo-qux gamma-foo-quux   # (what the CLI does once it takes /rename)
out=$("$SALA" rename gamma-foo-qux gamma-foo-quux 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "ℹ read back: the record lists 'gamma-foo-quux' on projects/foo and no longer 'gamma-foo-qux'" && [ -s "$HOME/readback-calls.txt" ] && tmux has-session -t =gamma-foo-quux 2>/dev/null \
    && ok "read-back succeeds: said, and the rename goes on" || bad "read-back success: rc=$rc — $out"
# (c) stackshot's live answer unreachable: the published record file decides (it shows the change here, so the rename goes on)
printf 'down\n' > "$HOME/readback-mode"; mode renamed; setname gamma-foo-quux gamma-foo-quuux
out=$("$SALA" rename gamma-foo-quux gamma-foo-quuux 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "ℹ read back: the record lists 'gamma-foo-quuux'" && tmux has-session -t =gamma-foo-quuux 2>/dev/null && ok "live answer unreachable: read back from the published record file, the rename goes on" || bad "read-back via the file: rc=$rc — $out"
# (d) neither the live answer nor the record shows it (the file is stale or lacks it): handed to the worker, nothing renamed
mode noshow; export SALA_RENAME_RETRY_EVERY=1 SALA_RENAME_RETRY_TRIES=1
out=$("$SALA" rename gamma-foo-quuux gamma-foo-quuuux 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "its record does not show it yet" && tmux has-session -t =gamma-foo-quuux 2>/dev/null && ok "live answer unreachable and the file lacks NEW: handed to the worker, nothing renamed" || bad "read-back down+noshow: rc=$rc — $out"
waitfor "grep -q 'could not be renamed in 2 h' '$SALA_LOG_DIR/salamander-rename.log' 2>/dev/null" 60; unset SALA_RENAME_RETRY_EVERY SALA_RENAME_RETRY_TRIES
rm -f "$HOME/readback-mode"; mode renamed
# the worker's way through: the record catches up while it is still trying, and a 409 "a rename of the page is in progress" is retried, not fatal (the plain 409 above, NEW already listed, stays a refusal)
python3 - "$HOME/projects.json" <<'PY'
import json, sys
rec = json.load(open(sys.argv[1]))
for pr in rec["projects"].values():
    if pr["key"] == "projects/foo":
        for n in ("sala-test-rn1", "sala-test-rn2"): pr["agents"][n] = {"front": True, "role": "builder", "mandate_line": "builds the foo things"}
json.dump(rec, open(sys.argv[1], "w"))
PY
hand sala-test-rn1 cccccccc-0000-4000-8000-000000000061 "$HOME/work"; hand sala-test-rn2 cccccccc-0000-4000-8000-000000000062 "$HOME/work"; fake_up sala-test-rn1 sala-test-rn2
"$SALA" adopt sala-test-rn1 >/dev/null 2>&1; "$SALA" adopt sala-test-rn2 >/dev/null 2>&1
export SALA_RENAME_RETRY_EVERY=1 SALA_RENAME_RETRY_TRIES=30
posted() { [ "$(nposts "Renamed $1 to $2")" = 1 ]; }   # <OLD> <NEW> → the worker posted the rename
: > "$POSTS"; mode noshow; setname sala-test-rn1 gamma-foo-rn1   # (what the CLI does once it takes /rename)
out=$("$SALA" rename sala-test-rn1 gamma-foo-rn1 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "retrying every minute" && tmux has-session -t =sala-test-rn1 2>/dev/null && ok "a lagging record: handed to the worker, the session keeps its name for now" || bad "lag hand-off: rc=$rc — $out"
python3 - "$HOME/projects.json" sala-test-rn1 gamma-foo-rn1 <<'PY'
import json, sys
rp, old, new = sys.argv[1:4]; rec = json.load(open(rp))
for pr in rec["projects"].values():
    if pr["key"] == "projects/foo" and old in pr["agents"]: pr["agents"][new] = pr["agents"].pop(old)
json.dump(rec, open(rp, "w"))
PY
waitfor "tmux has-session -t =gamma-foo-rn1 2>/dev/null && posted sala-test-rn1 gamma-foo-rn1" 90 && [ -z "$(row sala-test-rn1)" ] && [ -n "$(row gamma-foo-rn1)" ] \
    && ok "the record caught up: the worker read it back, renamed the session and the map row, and posted" || bad "worker success: $(slurp "$SALA_LOG_DIR/salamander-rename.log" | tail -3) / $(slurp "$POSTS")"
: > "$POSTS"; mode 409busy; setname sala-test-rn2 gamma-foo-rn2
out=$("$SALA" rename sala-test-rn2 gamma-foo-rn2 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-300
[ "$rc" = 0 ] && has "$out" "stackshot is busy with another rename of projects/foo" && has "$out" "retrying every minute" && ! has "$out" "rename refused" && tmux has-session -t =sala-test-rn2 2>/dev/null \
    && ok "409 in progress on the first attempt: handed to the worker, no refusal, nothing renamed yet" || bad "409 busy: rc=$rc — $out"
sleep 2; mode renamed
waitfor "tmux has-session -t =gamma-foo-rn2 2>/dev/null && posted sala-test-rn2 gamma-foo-rn2" 90 && ok "the page freed up: the worker's next try renamed it" || bad "409 busy worker: $(slurp "$SALA_LOG_DIR/salamander-rename.log" | tail -3)"
unset SALA_RENAME_RETRY_EVERY SALA_RENAME_RETRY_TRIES
tmux kill-session -t =gamma-foo-rn1 2>/dev/null; tmux kill-session -t =gamma-foo-rn2 2>/dev/null
# put the name back to what the sections below expect (o4's renamed session was gamma-foo-qux): none of them uses it, the session is closed
tmux kill-session -t =gamma-foo-quuux 2>/dev/null; MAP_BEFORE=$(slurp "$MAP")

echo "== no client: refused, naming it; a hand rename (--sync) is followed, never calls stackshot"
n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$(SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR= "$SALA" rename sala-test-o3 gamma-foo-baz 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "no stackshot client.py on this box" && [ "$(calls)" = "$n0" ] && untouched sala-test-o3 gamma-foo-baz && ok "no client.py: refused, naming it, nothing changed" || bad "no client: rc=$rc $out"
setname sala-test-o6 gamma-foo-hand
out=$(SALA_RENAME_SYNC=1 "$SALA" rename sala-test-o6 gamma-foo-hand 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-hand 2>/dev/null && ok "followed, no call" || bad "sync: rc=$rc $out"

echo "== the project record decides: OLD on a project's agents map and NEW on none is renamed there"
RU1=aaaaaaaa-0000-4000-8000-000000000041 RU2=aaaaaaaa-0000-4000-8000-000000000042 RU3=aaaaaaaa-0000-4000-8000-000000000043 RU4=aaaaaaaa-0000-4000-8000-000000000044 RU5=aaaaaaaa-0000-4000-8000-000000000045 RU6=aaaaaaaa-0000-4000-8000-000000000046 RU7=aaaaaaaa-0000-4000-8000-000000000047 RU8=aaaaaaaa-0000-4000-8000-000000000048 RU9=aaaaaaaa-0000-4000-8000-000000000049; RU10=${RU9%??}50
for i in 1 2 3 4 5 6 7 8 9 10; do eval "u=\$RU$i"; hand sala-test-r$i "$u" "$HOME/work"; done; fake_up sala-test-r1 sala-test-r2 sala-test-r3 sala-test-r4 sala-test-r5 sala-test-r6 sala-test-r7 sala-test-r8 sala-test-r9 sala-test-r10
for i in 1 2 3 4 5 6 7 8 9 10; do "$SALA" adopt sala-test-r$i >/dev/null 2>&1; done
mode renamed
# (a) the defect: sala-test-r1 is on projects/bar's agents map, its new name on no map
setname sala-test-r1 delta-ax-builder
n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$("$SALA" rename sala-test-r1 delta-ax-builder --dry-run 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "rename 'sala-test-r1' to 'delta-ax-builder' on projects/bar's page, in place" && [ "$(calls)" = "$n0" ] && untouched sala-test-r1 delta-ax-builder \
    && ok "the plan names the project the record gives (projects/bar) and calls nothing" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "defect plan: rc=$rc"; }
out=$("$SALA" rename sala-test-r1 delta-ax-builder 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-260
[ "$rc" = 0 ] && [ "$(calls)" = $((n0 + 1)) ] && [ "$(tail -1 "$CALLS" | tr '\037' ' ')" = "post project-agent-rename projects/bar sala-test-r1 delta-ax-builder --sender sala-rename" ] \
    && has "$out" "'sala-test-r1' is now 'delta-ax-builder' on projects/bar's page (stackshot, in place)" \
    && ok "the entry is renamed: one call, post project-agent-rename projects/bar sala-test-r1 delta-ax-builder --sender sala-rename" || bad "defect run: rc=$rc calls=$(calls) (was $n0): $(tail -1 "$CALLS" | tr '\037' ' ')"
tmux has-session -t =delta-ax-builder 2>/dev/null && [ -n "$(row delta-ax-builder)" ] && [ -z "$(row sala-test-r1)" ] && ok "tmux session and map row follow the name" || bad "after the defect rename: $(slurp "$MAP")"
# (b) NEW already on a project's agents map: nothing to rename, no call, the rename of the pane goes on
setname sala-test-r2 gamma-foo-dup; n0=$(calls)
out=$("$SALA" rename sala-test-r2 gamma-foo-dup 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-dup 2>/dev/null && ! has "$out" "in place" && ok "NEW already listed: no call, the pane renamed" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "listed NEW: rc=$rc calls=$(calls) (was $n0)"; }
# (c) OLD on no project's agents map (a scratch pane): no entry to rename, no call, not an error
setname sala-test-r3 gamma-foo-scratch; n0=$(calls)
out=$("$SALA" rename sala-test-r3 gamma-foo-scratch 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-scratch 2>/dev/null && ! has "$out" "in place" && ok "OLD on no map: no call, the pane renamed" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "unlisted OLD: rc=$rc calls=$(calls) (was $n0)"; }
# (c2) OLD on no map of this record, yet its registry row names a project (its entry may sit in another board's record, which sala neither reads nor writes):
# the rename goes on, makes no call, and prints the exact client command that renames the entry there (it used to say nothing, and that entry kept the old name)
"$SALA" sessions tag sala-test-r10 --project projects/demo-a --role back >/dev/null 2>&1
setname sala-test-r10 gamma-foo-r10; n0=$(calls)
out=$("$SALA" rename sala-test-r10 gamma-foo-r10 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-330
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-r10 2>/dev/null \
    && has "$out" "its registry row says project projects/demo-a" && has "$out" "post project-agent-rename projects/demo-a sala-test-r10 gamma-foo-r10 --sender sala-rename" \
    && ok "OLD on no map of this record but on a project's row: the pane renames, no call, the exact command for the other board's entry is printed" || bad "row project, no map: rc=$rc calls=$(calls) (was $n0)"
# (c3) the board's own front or back agent on no project: stackshot moves the board's setting itself, so no listing command is printed and nothing is posted
python3 -I -c 'import datetime, json; print(json.dumps({"schema": 1, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "board": "alpha", "projects": {}, "fields": {"back": "gamma-foo-r10"}, "agents": {"gamma-foo-r10": {"board": "alpha", "front": False, "projects": []}}}))' > "$HOME/roster.json"
n0=$(calls)
out=$(SALA_ROSTER_FILE="$HOME/roster.json" "$SALA" rename gamma-foo-r10 acme-cos-back --dry-run 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-330
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && has "$out" "is the board's own back agent, on no project: stackshot moves the board's back setting to 'acme-cos-back' itself" && ! has "$out" "post project-agent-rename" \
    && ok "the board's back agent on no project: the plan says stackshot moves the setting, no listing command" || bad "board agent rename: rc=$rc calls=$(calls) (was $n0)"
# (d) a record that cannot answer (stale) refuses the rename with its reason, nothing renamed; --sync goes on and says it on stderr
python3 - "$HOME/projects.json" "$HOME/stale.json" <<'PY'
import datetime, json, sys
d = json.load(open(sys.argv[1])); d["generated"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
json.dump(d, open(sys.argv[2], "w"))
PY
setname sala-test-r4 gamma-foo-r4s; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$(SALA_PROJECT_RECORD="$HOME/stale.json" "$SALA" rename sala-test-r4 gamma-foo-r4s 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-300
[ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: stackshot's project record cannot say whether 'sala-test-r4' has an entry on a project's agents map (the project record is stale" && [ "$(calls)" = "$n0" ] \
    && untouched sala-test-r4 gamma-foo-r4s && ok "stale record: refused with the record's reason, no call, nothing changed" || bad "stale record: rc=$rc calls=$(calls) (was $n0)"
out=$(SALA_PROJECT_RECORD="$HOME/stale.json" "$SALA" rename sala-test-r4 gamma-foo-r4s --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "the project record is stale" && ok "the plan (--dry-run, sala op --plan) refuses the same way" || bad "stale plan: rc=$rc $out"
out=$(SALA_PROJECT_RECORD="$HOME/stale.json" SALA_RENAME_SYNC=1 "$SALA" rename sala-test-r4 gamma-foo-r4s 2>"$HOME/sync.err"); rc=$?
[ "$rc" = 0 ] && has "$(slurp "$HOME/sync.err")" "ℹ stackshot's project record cannot say whether 'sala-test-r4' has an entry" && has "$(slurp "$HOME/sync.err")" "the project record is stale" && [ "$(calls)" = "$n0" ] \
    && tmux has-session -t =gamma-foo-r4s 2>/dev/null && ok "--sync with a stale record: the hand rename is followed, the reason is on stderr, no call" || { slurp "$HOME/sync.err" | sed 's/^/    /' | cut -c1-260; bad "sync with a stale record: rc=$rc $out"; }
# (e) no record file: refused when stackshot's client is there; nothing to ask (and no refusal) on a box with no stackshot at all
setname sala-test-r5 gamma-foo-r5; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$(SALA_PROJECT_RECORD="$HOME/none.json" "$SALA" rename sala-test-r5 gamma-foo-r5 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: stackshot's project record cannot say" && has "$out" "no project record at $HOME/none.json" && [ "$(calls)" = "$n0" ] && untouched sala-test-r5 gamma-foo-r5 \
    && ok "no record file, client present: refused with the reason, nothing changed" || bad "missing record: rc=$rc $out"
out=$(SALA_PROJECT_RECORD="$HOME/none.json" SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR= "$SALA" rename sala-test-r5 gamma-foo-r5 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-r5 2>/dev/null && ok "no record file and no stackshot on the box: nothing to ask, the pane renamed (sala runs without stackshot)" || bad "no stackshot: rc=$rc $out"
# (f) a record that EXISTS but cannot be read is the record's own refusal, not "no stackshot on this box" (no client either): refused, nothing renamed (skipped as root: root reads it)
if [ "$(id -u)" = 0 ]; then echo "  skip an unreadable record: running as root, which reads any file"; else
    setname sala-test-r6 gamma-foo-r6; cp "$HOME/projects.json" "$HOME/locked.json"; chmod 000 "$HOME/locked.json"; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
    out=$(SALA_PROJECT_RECORD="$HOME/locked.json" SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR= "$SALA" rename sala-test-r6 gamma-foo-r6 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: stackshot's project record cannot say" && has "$out" "the project record at $HOME/locked.json is not readable" && ! has "$out" "no stackshot on this box" \
        && [ "$(calls)" = "$n0" ] && untouched sala-test-r6 gamma-foo-r6 && ok "an existing record that cannot be read (no client.py either): refused with its own reason, not taken for no stackshot" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "unreadable record: rc=$rc"; }
    chmod 600 "$HOME/locked.json"
fi
# (g) ONE snapshot of the record for both names: a rewrite between the two reads cannot make a plan from two snapshots. The record the first read sees lists OLD and NEW; the file
# is swapped for one that lists OLD only right after that read (a wrapper round project_record_agent), so a second read of the FILE would find NEW free and plan a rename
python3 - "$HOME/mix-v1.json" "$HOME/mix-v2.json" <<'PY'
import datetime, json, sys
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def rec(names):
    return {"schema": 1, "generated": now, "projects": {"prj_example": {"id": "prj_example", "key": "projects/foo", "keeper": "gamma-foo-main",
            "agents": {n: {"front": True, "role": "x", "mandate_line": "a line"} for n in names}}}, "by_key": {"projects/foo": "prj_example"}}
json.dump(rec(["gamma-foo-main", "gamma-foo-mixold", "gamma-foo-mixnew"]), open(sys.argv[1], "w"))
json.dump(rec(["gamma-foo-main", "gamma-foo-mixold"]), open(sys.argv[2], "w"))
PY
MIXREC="$HOME/mix.json"; cp "$HOME/mix-v2.json" "$MIXREC"; mkdir -p "$HOME/rtmp"   # a TMPDIR of its own: the copies the plans make
( export TMPDIR="$HOME/rtmp" SALA_PROJECT_RECORD="$MIXREC"; rename_record_plan gamma-foo-mixold gamma-foo-mixnew; echo "$? ${RL_HUB:-none}" > "$HOME/mix-v2.res" )
[ "$(slurp "$HOME/mix-v2.res")" = "0 projects/foo" ] && ok "the second snapshot alone plans a rename (OLD listed, NEW free): the mixed case is told apart from the consistent one" || bad "v2 alone: $(slurp "$HOME/mix-v2.res")"
cp "$HOME/mix-v1.json" "$MIXREC"; rm -f "$HOME/mix.swapped"
( export TMPDIR="$HOME/rtmp" SALA_PROJECT_RECORD="$MIXREC"
  eval "$(declare -f project_record_agent | sed '1s/^project_record_agent/_pra_real/')"
  project_record_agent() { _pra_real "$@"; local r=$?; [ -e "$HOME/mix.swapped" ] || { : > "$HOME/mix.swapped"; cp "$HOME/mix-v2.json" "$MIXREC"; }; return "$r"; }   # the first read done: stackshot rewrites the record
  rename_record_plan gamma-foo-mixold gamma-foo-mixnew; echo "$? ${RL_HUB:-none} $RL_WHY" > "$HOME/mix.res" )
[ -e "$HOME/mix.swapped" ] && cmp -s "$HOME/mix-v2.json" "$MIXREC" && [ "$(cut -d' ' -f1,2 "$HOME/mix.res")" = "2 none" ] && has "$(slurp "$HOME/mix.res")" "'gamma-foo-mixnew' is already on the agents map of projects/foo" \
    && ok "a record rewritten between the two reads: both names read from the first snapshot, no rename planned from a mix" || bad "mixed snapshots: swapped=$([ -e "$HOME/mix.swapped" ] && echo yes || echo no) $(slurp "$HOME/mix.res")"
[ -z "$(ls -A "$HOME/rtmp")" ] && ok "the copy of the record is removed after each plan" || bad "left in TMPDIR: $(ls -A "$HOME/rtmp")"
# (h) OLD on the agents maps of TWO projects: the record names no one project as its entry's (the first match in sorted order would be an arbitrary one): refused, nothing renamed, both keys named
recwith() {   # <out file> <name> <project key>…: the fixture record with <name> added to each named project's agents map
    python3 - "$HOME/projects.json" "$@" <<'PY'
import json, sys
src, out, name, keys = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
d = json.load(open(src))
for p in d["projects"].values():
    if p["key"] in keys: p["agents"][name] = {"front": True, "role": "engineer", "mandate_line": "a line"}
json.dump(d, open(out, "w"))
PY
}
recwith "$HOME/dup.json" sala-test-r7 projects/foo projects/bar
setname sala-test-r7 gamma-foo-r7; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$(SALA_PROJECT_RECORD="$HOME/dup.json" "$SALA" rename sala-test-r7 gamma-foo-r7 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-300
[ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: 'sala-test-r7' is on the agents maps of more than one project (projects/bar and projects/foo)" && [ "$(calls)" = "$n0" ] \
    && untouched sala-test-r7 gamma-foo-r7 && ok "OLD on two projects: refused with both keys named, no call, nothing changed" || bad "two projects: rc=$rc calls=$(calls) (was $n0)"
out=$(SALA_PROJECT_RECORD="$HOME/dup.json" "$SALA" rename sala-test-r7 gamma-foo-r7 --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "projects/bar and projects/foo" && ok "the plan (--dry-run, sala op --plan) refuses the same way" || bad "two projects plan: rc=$rc $out"
out=$(SALA_PROJECT_RECORD="$HOME/dup.json" SALA_RENAME_SYNC=1 "$SALA" rename sala-test-r7 gamma-foo-r7 2>"$HOME/sync.err"); rc=$?
[ "$rc" = 0 ] && has "$(slurp "$HOME/sync.err")" "ℹ 'sala-test-r7' is on the agents maps of more than one project (projects/bar and projects/foo)" && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-r7 2>/dev/null \
    && ok "--sync with OLD on two projects: the hand rename is followed, both keys on stderr, no call" || { slurp "$HOME/sync.err" | sed 's/^/    /' | cut -c1-260; bad "sync, two projects: rc=$rc $out"; }
( export SALA_PROJECT_RECORD="$HOME/dup.json"; rename_record_plan sala-test-r7 gamma-foo-r7x; echo "$? ${RL_HUB:-none} $RL_WHY" > "$HOME/dup.res"
  recwith "$HOME/dup3.json" sala-test-r7 projects/foo projects/bar; python3 - "$HOME/dup3.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["projects"]["prj_third"] = {"id": "prj_third", "key": "projects/baz", "keeper": "x-main", "agents": {"sala-test-r7": {"front": True, "role": "x", "mandate_line": "l"}}}; d["by_key"]["projects/baz"] = "prj_third"
json.dump(d, open(sys.argv[1], "w"))
PY
  SALA_PROJECT_RECORD="$HOME/dup3.json" rename_record_plan sala-test-r7 gamma-foo-r7x; echo "$? $RL_WHY" > "$HOME/dup3.res" )
[ "$(cut -d' ' -f1,2 "$HOME/dup.res")" = "3 none" ] && has "$(slurp "$HOME/dup3.res")" "(projects/bar, projects/baz and projects/foo)" \
    && ok "the plan answers 3 with no project key; three projects are all named" || bad "plan on two and three projects: $(slurp "$HOME/dup.res") / $(slurp "$HOME/dup3.res")"
# the name on ONE project (case a) still renames in place; NEW listed on a project wins over an OLD on two (nothing to rename, as before)
recwith "$HOME/dupnew.json" gamma-foo-r7y projects/foo
( export SALA_PROJECT_RECORD="$HOME/dupnew.json"; rename_record_plan sala-test-r7 gamma-foo-r7y; echo "$? $RL_WHY" > "$HOME/dupnew.res" )
[ "$(cut -d' ' -f1 "$HOME/dupnew.res")" = 2 ] && ok "OLD on no project and NEW listed: still nothing to rename (rc 2)" || bad "new listed: $(slurp "$HOME/dupnew.res")"
# (i) a READABLE record that cannot be copied for the one snapshot is no answer: the file is never read twice instead. An unwritable TMPDIR (skipped as root, which writes anywhere)
recwith "$HOME/snap.json" sala-test-r8 projects/foo
if [ "$(id -u)" = 0 ]; then echo "  skip an unwritable TMPDIR: running as root, which writes anywhere"; else
    mkdir -p "$HOME/rtmp-ro"; chmod 500 "$HOME/rtmp-ro"
    setname sala-test-r8 gamma-foo-r8; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
    out=$(TMPDIR="$HOME/rtmp-ro" SALA_PROJECT_RECORD="$HOME/snap.json" "$SALA" rename sala-test-r8 gamma-foo-r8 2>&1); rc=$?
    echo "$out" | sed 's/^/    /' | cut -c1-300
    [ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: stackshot's project record cannot say whether 'sala-test-r8' has an entry on a project's agents map (could not take a snapshot of the project record)" \
        && [ "$(calls)" = "$n0" ] && untouched sala-test-r8 gamma-foo-r8 && ok "an unwritable TMPDIR with a readable record: refused (could not take a snapshot), no call, nothing changed" || bad "unwritable TMPDIR: rc=$rc calls=$(calls) (was $n0)"
    ( export TMPDIR="$HOME/rtmp-ro" SALA_PROJECT_RECORD="$HOME/snap.json"; rename_record_plan sala-test-r8 gamma-foo-r8; echo "$? ${RL_HUB:-none} $RL_WHY" > "$HOME/snap.res" )
    [ "$(slurp "$HOME/snap.res")" = "1 none could not take a snapshot of the project record" ] && ok "the plan answers 1 with that reason and no project key" || bad "snapshot plan: $(slurp "$HOME/snap.res")"
    cp "$HOME/projects.json" "$HOME/locked2.json"; chmod 000 "$HOME/locked2.json"
    ( export TMPDIR="$HOME/rtmp-ro" SALA_PROJECT_RECORD="$HOME/locked2.json" SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR=; rename_record_plan sala-test-r8 gamma-foo-r8; echo "$? $RL_WHY" > "$HOME/snap2.res" )
    has "$(slurp "$HOME/snap2.res")" "the project record at $HOME/locked2.json is not readable" && ! has "$(slurp "$HOME/snap2.res")" "snapshot" && ok "an UNREADABLE record keeps the record's own refusal, whatever TMPDIR is" || bad "unreadable + unwritable TMPDIR: $(slurp "$HOME/snap2.res")"
    chmod 600 "$HOME/locked2.json"; chmod 700 "$HOME/rtmp-ro"
fi
# a copy that fails with a writable TMPDIR (cp itself, a full disk) is the same refusal, and leaves no temp file behind
( export TMPDIR="$HOME/rtmp" SALA_PROJECT_RECORD="$HOME/snap.json"; cp() { return 1; }; rename_record_plan sala-test-r8 gamma-foo-r8; echo "$? ${RL_HUB:-none} $RL_WHY" > "$HOME/snapcp.res" )
[ "$(slurp "$HOME/snapcp.res")" = "1 none could not take a snapshot of the project record" ] && [ -z "$(ls -A "$HOME/rtmp")" ] && ok "a failing cp: the same refusal, no temp file left" || bad "failing cp: $(slurp "$HOME/snapcp.res") / $(ls -A "$HOME/rtmp")"
# (j) a record behind a directory that denies traversal: stat fails with EACCES, which is no "absent" (`[ -e ]` is false for both). With no stackshot client that was taken for a box with no stackshot and the
# pane rename went on over an entry it could not see; now it is the record's own refusal. ENOENT and ENOTDIR stay "absent" (skipped as root, which traverses any directory)
if [ "$(id -u)" = 0 ]; then echo "  skip a record behind a denying directory: running as root, which traverses any directory"; else
    mkdir -p "$HOME/lockdir"; recwith "$HOME/lockdir/p.json" sala-test-r9 projects/foo; chmod 000 "$HOME/lockdir"
    setname sala-test-r9 gamma-foo-r9; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
    out=$(SALA_PROJECT_RECORD="$HOME/lockdir/p.json" SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR= "$SALA" rename sala-test-r9 gamma-foo-r9 2>&1); rc=$?
    echo "$out" | sed 's/^/    /' | cut -c1-300
    [ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: stackshot's project record cannot say" && has "$out" "the project record at $HOME/lockdir/p.json cannot be reached (Permission denied)" && ! has "$out" "no stackshot on this box" \
        && [ "$(calls)" = "$n0" ] && untouched sala-test-r9 gamma-foo-r9 && ok "a record behind a denying directory, no client.py: refused with its own reason, not taken for no stackshot" || bad "denying parent, no client: rc=$rc calls=$(calls) (was $n0)"
    out=$(SALA_PROJECT_RECORD="$HOME/lockdir/p.json" "$SALA" rename sala-test-r9 gamma-foo-r9 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "cannot be reached (Permission denied)" && [ "$(calls)" = "$n0" ] && untouched sala-test-r9 gamma-foo-r9 && ok "the same with stackshot's client present: refused, no call" || bad "denying parent, client present: rc=$rc $out"
    out=$(SALA_PROJECT_RECORD="$HOME/lockdir/p.json" SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR= "$SALA" rename sala-test-r9 gamma-foo-r9 --dry-run 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "cannot be reached (Permission denied)" && ok "the plan (--dry-run, sala op --plan) refuses the same way" || bad "denying parent plan: rc=$rc $out"
    out=$(SALA_PROJECT_RECORD="$HOME/lockdir/p.json" SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR= SALA_RENAME_SYNC=1 "$SALA" rename sala-test-r9 gamma-foo-r9 2>"$HOME/sync.err"); rc=$?
    [ "$rc" = 0 ] && has "$(slurp "$HOME/sync.err")" "cannot be reached (Permission denied)" && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-r9 2>/dev/null && ok "--sync: the hand rename is followed, the reason is on stderr" || bad "denying parent, sync: rc=$rc $out"
    pr=$(SALA_PROJECT_RECORD="$HOME/lockdir/p.json" project_record_agent "" sala-test-r9); prc=$?
    [ "$prc" = 1 ] && has "$pr" "the project record at $HOME/lockdir/p.json is not readable" && ! has "$pr" "no project record" && ok "the record reader says 'not readable' for a record behind a denying directory, not 'no project record'" || bad "reader, denying parent: rc=$prc $pr"
    chmod 700 "$HOME/lockdir"
fi
# a path through a regular file is ENOTDIR, which is absent: with no client that is a box with no stackshot, as for a missing file
: > "$HOME/plainfile"
( export SALA_PROJECT_RECORD="$HOME/plainfile/p.json" SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR=; rename_record_plan sala-test-r9 gamma-foo-r9z; echo "$? $RL_WHY" > "$HOME/notdir.res" )
[ "$(cut -d' ' -f1 "$HOME/notdir.res")" = 2 ] && has "$(slurp "$HOME/notdir.res")" "no stackshot on this box" && ok "a record path through a regular file (ENOTDIR) is absent: no stackshot, nothing to ask" || bad "ENOTDIR: $(slurp "$HOME/notdir.res")"
mode renamed

echo "== a status that cannot be read is unknown, not busy: it goes ahead"
dropstatus sala-test-o5 busy
out=$("$SALA" rename sala-test-o5 gamma-foo-nu --dry-run 2>&1)
has "$out" "registry says 'busy'" && ok "a busy pane is still named busy in the plan" || bad "busy plan: $out"
dropstatus sala-test-o5 drop
out=$("$SALA" rename sala-test-o5 gamma-foo-nu --dry-run 2>&1)
has "$out" "status unknown, not busy: it would go ahead as for an idle pane" && ok "the plan says unknown, would go ahead" || bad "unknown plan: $out"
: > "$TYPED"
( "$SALA" rename sala-test-o5 gamma-foo-nu > "$HOME/unknown.out" 2>&1; echo $? > "$HOME/unknown.rc" ) &
RP=$!
waitfor "grep -q ' /rename gamma-foo-nu\$' '$TYPED'" 60 && ok "/rename typed into the pane, without waiting for a status" || bad "nothing typed: $(typed_ctx "$TYPED") / $(slurp "$HOME/unknown.out")"
setname sala-test-o5 gamma-foo-nu   # what the CLI does once it takes /rename
wait "$RP"; RP=""
out=$(slurp "$HOME/unknown.out"); echo "$out" | sed 's/^/    /' | cut -c1-200
has "$out" "'sala-test-o5' reports no status (unknown, not busy): going ahead as for an idle pane" && ok "the note is printed" || bad "no unknown note"
[ "$(slurp "$HOME/unknown.rc")" = 0 ] && has "$out" "✅ 'sala-test-o5' is now 'gamma-foo-nu'" && ! has "$out" "retrying every minute" && ok "renamed at once: no 2 h retry worker" || bad "unknown status: rc=$(slurp "$HOME/unknown.rc")"

# rename_late <needle> <landing command> <command…>: what a spawn does late (lands a row, a registry file, a side record) is done only once the
# rename has said it is waiting. The command (a rename) runs in the background with its output in a file; the landing runs 2.5 s after <needle>
# shows in the file (so the rename really waited, whatever the load), then the command is waited for. Sets out, rc and el (start to finish).
# A fixed `( sleep 3; land ) &` raced a rename that started late on a loaded box: the landing came first, no wait line was printed (seen in CI).
_has_line() { grep -qF -- "$1" "$2" 2>/dev/null; }   # <needle> <file>
rename_late() {
    local needle=$1 land=$2 f="$HOME/late.out" pid seen=0; shift 2
    : > "$f"; SECONDS=0
    "$@" > "$f" 2>&1 & pid=$!
    waitfor '_has_line "$needle" "$f" || ! kill -0 "$pid" 2>/dev/null' 120
    _has_line "$needle" "$f" && { seen=1; nap 2.5; }
    eval "$land"
    wait "$pid"; rc=$?; el=$SECONDS; out=$(<"$f"); rm -f "$f"
    [ "$seen" = 1 ] || out="(the rename never printed its waiting line: $needle) $out"
}

echo "== the spawn window: a session whose spawn has not landed its pane-map row yet is waited for; any other session without a row is refused at once"
# (a) a young session, its row lands 2.5 s after the rename says it waits (what a spawn does on its way out): the rename waits, then goes ahead.
hand sala-test-w1 "$U7" "$HOME/work"; fake_up sala-test-w1; setname sala-test-w1 gamma-foo-w1
rename_late "… waiting for the spawn of 'sala-test-w1' to land its pane-map row" '"$SALA" adopt sala-test-w1 >/dev/null 2>&1' "$SALA" rename sala-test-w1 gamma-foo-w1
echo "$out" | sed 's/^/    /' | cut -c1-200
[ "$rc" = 0 ] && has "$out" "… waiting for the spawn of 'sala-test-w1' to land its pane-map row" && [ "$el" -ge 2 ] && tmux has-session -t =gamma-foo-w1 2>/dev/null && [ -n "$(row gamma-foo-w1)" ] \
    && ok "young session, row landed after ~3 s: waited (${el} s), then renamed (tmux session and map row follow)" || bad "young session, row lands: rc=$rc after ${el} s"
# (b) a young session with no row: refused with exit 4 after SALA_RENAME_MAP_WAIT (2 s here); the dry run waits the same way
hand sala-test-w2 "$U8" "$HOME/work"; fake_up sala-test-w2; setname sala-test-w2 gamma-foo-w2
MAP_BEFORE=$(slurp "$MAP")
SECONDS=0; out=$(SALA_RENAME_MAP_WAIT=2 "$SALA" rename sala-test-w2 gamma-foo-w2 2>&1); rc=$?; el=$SECONDS
echo "$out" | sed 's/^/    /' | cut -c1-200
[ "$rc" = 4 ] && has "$out" "… waiting for the spawn of 'sala-test-w2' to land its pane-map row" && has "$out" "'sala-test-w2' is not in the pane map" && [ "$el" -ge 2 ] && [ "$el" -lt "$(scale 15)" ] \
    && untouched sala-test-w2 gamma-foo-w2 && ok "young session, no row: refused with exit 4 after the wait (${el} s), nothing changed" || bad "young session, no row: rc=$rc after ${el} s"
SECONDS=0; out=$(SALA_RENAME_MAP_WAIT=2 "$SALA" rename sala-test-w2 gamma-foo-w2 --dry-run 2>&1); rc=$?; el=$SECONDS
[ "$rc" = 4 ] && has "$out" "… waiting for the spawn of 'sala-test-w2'" && [ "$el" -ge 2 ] && ok "the dry run (sala op --plan) waits the same way" || bad "dry run: rc=$rc after ${el} s: $out"
# (c) an old session (older than SALA_RENAME_YOUNG, 1 s here) with no row, no spawn operation: refused at once, no wait line
hand sala-test-w3 "$U9" "$HOME/work"; fake_up sala-test-w3; setname sala-test-w3 gamma-foo-w3; sleep 2
SECONDS=0; out=$(SALA_RENAME_YOUNG=1 SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-w3 gamma-foo-w3 2>&1); rc=$?; el=$SECONDS
echo "$out" | sed 's/^/    /' | cut -c1-200
[ "$rc" = 4 ] && has "$out" "'sala-test-w3' is not in the pane map" && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] \
    && ok "old session, no row: refused at once (exit 4, ${el} s, no wait)" || bad "old session: rc=$rc after ${el} s"
# (d) --sync (SALA_RENAME_SYNC=1) never waits, young session or not (it relies on exit 4 being fast)
SECONDS=0; out=$(SALA_RENAME_SYNC=1 SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-w2 gamma-foo-w2 2>&1); rc=$?; el=$SECONDS
[ "$rc" = 4 ] && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] && ok "--sync: refused at once on a young session (exit 4, ${el} s)" || bad "sync: rc=$rc after ${el} s"
# (e) a spawn operation in flight for the name (the marker op.sh writes) is waited for however old the session is; a finished one is not
mkdir -p "$SALA_STATE_DIR/ops"; OPF="$SALA_STATE_DIR/ops/1-1.op"
printf 'id=1-1\nverb=spawn\narg=sala-test-w3\narg=--project\narg=projects/foo\nstate=running\n' > "$OPF"
SECONDS=0; out=$(SALA_RENAME_YOUNG=1 SALA_RENAME_MAP_WAIT=2 "$SALA" rename sala-test-w3 gamma-foo-w3 2>&1); rc=$?; el=$SECONDS
[ "$rc" = 4 ] && has "$out" "… waiting for the spawn of 'sala-test-w3'" && [ "$el" -ge 2 ] && ok "a running spawn operation for the name: waited, then the same refusal" || bad "spawn marker: rc=$rc after ${el} s"
sed -i 's/^state=running/state=done/' "$OPF"
SECONDS=0; out=$(SALA_RENAME_YOUNG=1 SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-w3 gamma-foo-w3 2>&1); rc=$?; el=$SECONDS
[ "$rc" = 4 ] && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] && ok "a finished spawn operation does not count: refused at once" || bad "done marker: rc=$rc after ${el} s"
rm -f "$OPF"

echo "== the same window one step earlier: the claude is up but its registry entry has not landed (the file is hidden, then put back)"
# (f) a young, mapped session whose registry entry lands 3 s late: the rename waits for it (one shared budget), then goes ahead
hand sala-test-w4 "$U10" "$HOME/work"; fake_up sala-test-w4; setname sala-test-w4 gamma-foo-w4; "$SALA" adopt sala-test-w4 >/dev/null 2>&1
RF4=$(regfile sala-test-w4); mv "$RF4" "$RF4.hold"
rename_late "… waiting for the spawn of 'sala-test-w4' to land its registry entry" 'mv "$RF4.hold" "$RF4"' "$SALA" rename sala-test-w4 gamma-foo-w4
echo "$out" | sed 's/^/    /' | cut -c1-200
[ "$rc" = 0 ] && has "$out" "… waiting for the spawn of 'sala-test-w4' to land its registry entry" && [ "$el" -ge 2 ] && tmux has-session -t =gamma-foo-w4 2>/dev/null && [ -n "$(row gamma-foo-w4)" ] \
    && ok "registry entry landed after ~3 s: waited (${el} s), then renamed" || bad "registry lands late: rc=$rc after ${el} s"
# (g) a young session that never gets an entry: refused after SALA_RENAME_MAP_WAIT (2 s), with the same message
hand sala-test-w5 "$U11" "$HOME/work"; fake_up sala-test-w5; setname sala-test-w5 gamma-foo-w5
RF5=$(regfile sala-test-w5); mv "$RF5" "$RF5.hold"
SECONDS=0; out=$(SALA_RENAME_MAP_WAIT=2 "$SALA" rename sala-test-w5 gamma-foo-w5 2>&1); rc=$?; el=$SECONDS
echo "$out" | sed 's/^/    /' | cut -c1-200
[ "$rc" != 0 ] && has "$out" "… waiting for the spawn of 'sala-test-w5' to land its registry entry" && has "$out" "no registry entry for 'sala-test-w5' (pid " && [ "$el" -ge 2 ] && [ "$el" -lt "$(scale 15)" ] \
    && ok "young session, no entry: refused after the wait (${el} s), same message" || bad "no entry, young: rc=$rc after ${el} s"
# (h) an old session with no entry: refused at once, no wait line; (i) --sync never waits
SECONDS=0; out=$(SALA_RENAME_YOUNG=1 SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-w5 gamma-foo-w5 2>&1); rc=$?; el=$SECONDS
[ "$rc" != 0 ] && has "$out" "no registry entry for 'sala-test-w5' (pid " && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] && ok "old session, no entry: refused at once (${el} s, no wait)" || bad "no entry, old: rc=$rc after ${el} s"
SECONDS=0; out=$(SALA_RENAME_SYNC=1 SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-w5 gamma-foo-w5 2>&1); rc=$?; el=$SECONDS
[ "$rc" != 0 ] && has "$out" "no registry entry for 'sala-test-w5' (pid " && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] && ok "--sync: refused at once on a young session (${el} s)" || bad "no entry, sync: rc=$rc after ${el} s"

echo "== a side session renamed to an agent name: NEW is listed through project-agent, then the rename goes on and the side record ends"
# side records are written the way spawn --side writes them (common.sh, THE SIDE SESSIONS); a row's fields are read from the session registry
SU1=aaaaaaaa-0000-4000-8000-000000000021 SU2=aaaaaaaa-0000-4000-8000-000000000022 SU3=aaaaaaaa-0000-4000-8000-000000000023 SU4=aaaaaaaa-0000-4000-8000-000000000024 SU5=aaaaaaaa-0000-4000-8000-000000000025
mkdir -p "$SALA_SIDE_DIR"
sidemake() {  # <name> <project> <origin> → a live side session with its record, mandate file and registry fields
    local head="## Rowan's instructions for this conversation"   # the older heading, still accepted
    case "$1" in sala-test-side-a|sala-test-side-l1) head="## Instructions for this conversation" ;; esac   # the heading spawn writes now
    printf '# Side conversation: %s\n\nYou are a side conversation.\n\n%s\nlook into the foo hosting move\nthen report\n' "$1" "$head" > "$HOME/mandate-$1.md"
    { echo "name=$1"; echo "kind=fork"; echo "origin=$3"; echo "project=$2"; echo "item=board#53"; echo "agents="; echo "summary_to=$3"; echo "started=$(date +%s)"; echo "uuid="; echo "origin_uuid="
      echo "mandate=$HOME/mandate-$1.md"; } > "$(side_file "$1")"
    sessions_set "$1" "side=1" "side_origin=$3" "side_item=board#53" "side_at=2026-10-28T00:00:00Z"
}
rowfield() {  # <name> <field> → the newest live registry row's field of that name (empty when none or null)
    python3 -I - "$SALA_SESSIONS_FILE" "$1" "$2" <<'PY'
import json, sys
try: rows = [r for r in json.load(open(sys.argv[1]))["sessions"].values() if r.get("state") == "live" and r.get("name") == sys.argv[2]]
except Exception: rows = []
rows.sort(key=lambda r: r.get("created") or "")
print((rows[-1].get(sys.argv[3]) or "") if rows else "")
PY
}
hand sala-test-side-a "$SU1" "$HOME/work"; hand sala-test-side-b "$SU2" "$HOME/work"; hand sala-test-side-c "$SU3" "$HOME/work"; hand sala-test-side-d "$SU4" "$HOME/work"; hand sala-test-side-e "$SU5" "$HOME/work"
fake_up sala-test-side-a sala-test-side-b sala-test-side-c sala-test-side-d sala-test-side-e
for n in a b c d e; do "$SALA" adopt sala-test-side-$n >/dev/null 2>&1; done
sidemake sala-test-side-a projects/foo gamma-foo-main
sidemake sala-test-side-b projects/foo gamma-foo-main
sidemake sala-test-side-c "" gamma-foo-hand          # no project on the record, and its origin has none
sidemake sala-test-side-e projects/foo gamma-foo-main
sidemake sala-test-side-d "" gamma-foo-hand         # no project on the record: the origin's row gives it (below)
sessions_set gamma-foo-hand "project=projects/foo" "role=front"   # the origin agent's registry row names a project
[ -f "$(side_file sala-test-side-a)" ] && [ "$(rowfield sala-test-side-a side)" = 1 ] && ok "side records and registry rows in place" || bad "side setup: $(rowfield sala-test-side-a side)"
mode renamed; printf 'recorded\n' > "$HOME/client-mode-agent"
setname sala-test-side-a gamma-foo-promoted; setname sala-test-side-b gamma-foo-refused; setname sala-test-side-c gamma-foo-noproj; setname sala-test-side-d gamma-foo-viaorigin; setname sala-test-side-e gamma-foo-already

# (a) the plan names the project, the line and the side record; nothing is called or changed
n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$("$SALA" rename sala-test-side-a gamma-foo-promoted --dry-run 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-260
[ "$rc" = 0 ] && has "$out" "rename: lists 'gamma-foo-promoted' on projects/foo (front, line: look into the foo hosting move) and ends the side record" \
    && has "$out" "role promoted" && has "$out" "write-up (sala side done" && ok "the plan: lists NEW on projects/foo (front, Rowan's first line as the mandate) and ends the side record" || bad "side plan: rc=$rc"
[ "$(calls)" = "$n0" ] && [ -f "$(side_file sala-test-side-a)" ] && untouched sala-test-side-a gamma-foo-promoted && ok "the dry run calls nothing and changes nothing" || bad "dry run changed something"

# (b) the real run: project-agent (label sala-web), the rename, the record gone
out=$("$SALA" rename sala-test-side-a gamma-foo-promoted 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-260
[ "$rc" = 0 ] && has "$out" "✅ 'sala-test-side-a' is now 'gamma-foo-promoted'" && has "$out" "'gamma-foo-promoted' is listed on projects/foo as a front agent (role promoted" && has "$out" "no longer a side session" \
    && ok "renamed; the output says it is listed (pending) and no longer a side session" || bad "side rename: rc=$rc"
[ "$(calls)" = $((n0 + 1)) ] && [ "$(tail -1 "$CALLS" | tr '\037' ' ')" = "post project-agent projects/foo gamma-foo-promoted --role promoted --front --mandate look into the foo hosting move --sender sala-web" ] \
    && ok "one call: post project-agent projects/foo gamma-foo-promoted --role promoted --front --mandate <Rowan's first line> --sender sala-web" || bad "side call: $(tail -1 "$CALLS" | tr '\037' ' ')"
tmux has-session -t =gamma-foo-promoted 2>/dev/null && [ -n "$(row gamma-foo-promoted)" ] && [ -z "$(row sala-test-side-a)" ] && ok "tmux session and map row follow the name" || bad "after the side rename: $(slurp "$MAP")"
[ ! -e "$(side_file sala-test-side-a)" ] && [ ! -e "$(side_done_file sala-test-side-a)" ] && [ -f "$SALA_SIDE_DIR/retired/sala-test-side-a.side" ] && grep -q '^renamed_to=gamma-foo-promoted$' "$SALA_SIDE_DIR/retired/sala-test-side-a.side" \
    && ok "the side record is gone from side/ (kept in side/retired/, saying where it went), no marker left" || bad "side files: $(ls "$SALA_SIDE_DIR" "$SALA_SIDE_DIR/retired" 2>&1 | tr '\n' ' ')"
[ -z "$(rowfield gamma-foo-promoted side)" ] && [ -z "$(rowfield gamma-foo-promoted side_origin)" ] && [ -z "$(rowfield gamma-foo-promoted side_item)" ] && [ -z "$(rowfield gamma-foo-promoted side_at)" ] \
    && [ "$(rowfield gamma-foo-promoted project)" = projects/foo ] && [ "$(rowfield gamma-foo-promoted role)" = front ] \
    && ok "the registry row: side fields cleared, tagged projects/foo / front" || bad "row fields: side=$(rowfield gamma-foo-promoted side) project=$(rowfield gamma-foo-promoted project) role=$(rowfield gamma-foo-promoted role)"
out=$(record_name_unlisted gamma-foo-promoted); rc=$?   # (the client stub put the entry on the record)
[ "$rc" = 1 ] && ok "afterwards the name counts as listed (record_name_unlisted: no), as the project record's entry makes it" || bad "still unlisted: $out"

# (c) stackshot refuses (403, 400, unreachable): nothing renamed, the record and the row kept, the reason printed
for m in 403 400 409 unreachable; do
    printf '%s\n' "$m" > "$HOME/client-mode-agent"; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
    out=$("$SALA" rename sala-test-side-b gamma-foo-refused 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: stackshot's project-agent call failed (exit 1): stackshot: agent not listed [$([ "$m" = unreachable ] && echo 0 || echo "$m")]" && [ "$(calls)" = $((n0 + 1)) ] \
        && untouched sala-test-side-b gamma-foo-refused && [ -f "$(side_file sala-test-side-b)" ] && [ "$(rowfield sala-test-side-b side)" = 1 ] && [ -z "$(rowfield sala-test-side-b project)" ] \
        && ok "$m: refused with stackshot's reason, one call, tmux session, pane map, side record and row unchanged" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "$m: rc=$rc calls=$(calls) (was $n0)"; }
done
# (c2) stackshot says recorded (200) but its record does not list NEW: the read-back refuses, nothing typed or renamed, the side record kept
printf 'norecord\n' > "$HOME/client-mode-agent"; n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$(SALA_READBACK_WAIT=2 SALA_READBACK_POLL=1 "$SALA" rename sala-test-side-b gamma-foo-refused 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "stackshot answered the listing of 'gamma-foo-refused' on projects/foo, but the record does not show it" && has "$out" "nothing was typed or renamed here" && [ "$(calls)" = $((n0 + 1)) ] \
    && untouched sala-test-side-b gamma-foo-refused && [ -f "$(side_file sala-test-side-b)" ] && [ "$(rowfield sala-test-side-b side)" = 1 ] \
    && ok "side listing read back: the record lacks NEW: refused, tmux session, pane map, side record and row unchanged" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "side read-back failure: rc=$rc calls=$(calls) (was $n0)"; }
printf 'recorded\n' > "$HOME/client-mode-agent"
n0=$(calls)
out=$(SALA_STACKSHOT_CLIENT="$HOME/nowhere.py" SALA_STACKSHOT_DIR= "$SALA" rename sala-test-side-b gamma-foo-refused 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "no stackshot client.py on this box" && [ "$(calls)" = "$n0" ] && untouched sala-test-side-b gamma-foo-refused && [ -f "$(side_file sala-test-side-b)" ] \
    && ok "no client.py: refused, naming it, the side record kept" || bad "no client: rc=$rc $out"

# (c3) the project record cannot answer whether NEW is listed (stale): refused before anything, no call, nothing typed or renamed, the side record kept: a guess would register nothing or twice
n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$(SALA_PROJECT_RECORD="$HOME/stale.json" "$SALA" rename sala-test-side-b gamma-foo-refused 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "rename refused, nothing renamed: stackshot's project record cannot say whether 'gamma-foo-refused' is on a project's agents map" && has "$out" "stale" && [ "$(calls)" = "$n0" ] && untouched sala-test-side-b gamma-foo-refused && [ -f "$(side_file sala-test-side-b)" ] \
    && ok "a side session renamed to an agent name with a stale record: refused with the record's reason, no call, nothing renamed, the side record kept" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "side rename, stale record: rc=$rc calls=$(calls) (was $n0)"; }

# (d) no project on the record and none on its origin: refused in the plan, with the reason, before anything started
n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
sessions_set gamma-foo-hand "project=" "role="
out=$("$SALA" rename sala-test-side-c gamma-foo-noproj --dry-run 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-260
[ "$rc" != 0 ] && has "$out" "'sala-test-side-c' is a side session with no project on its record (nor has its origin 'gamma-foo-hand' one)" && [ "$(calls)" = "$n0" ] && [ -f "$(side_file sala-test-side-c)" ] && untouched sala-test-side-c gamma-foo-noproj \
    && ok "no project: refused in --dry-run (the plan) with the reason, no call, nothing changed" || bad "no project plan: rc=$rc"
out=$("$SALA" rename sala-test-side-c gamma-foo-noproj 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "is a side session with no project on its record" && [ "$(calls)" = "$n0" ] && untouched sala-test-side-c gamma-foo-noproj && ok "the real run is refused the same way, before anything started" || bad "no project run: rc=$rc"

# (e) no project on the record, but the origin agent's registry row names one: that is the project
sessions_set gamma-foo-hand "project=projects/foo" "role=front"
out=$("$SALA" rename sala-test-side-d gamma-foo-viaorigin 2>&1); rc=$?
[ "$rc" = 0 ] && has "$(tail -1 "$CALLS" | tr '\037' ' ')" "post project-agent projects/foo gamma-foo-viaorigin --role viaorigin --front" && [ ! -e "$(side_file sala-test-side-d)" ] \
    && ok "the origin's project is used when the record has none" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "origin fallback: rc=$rc $(tail -1 "$CALLS" | tr '\037' ' ')"; }

# (f) a side session renamed to another side name, or followed by --sync, never calls project-agent; --sync moves the record to the new name with it
n0=$(calls)
out=$(SALA_RENAME_SYNC=1 "$SALA" rename sala-test-side-b gamma-foo-refused 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-refused 2>/dev/null && [ ! -e "$(side_file sala-test-side-b)" ] && [ -f "$(side_file gamma-foo-refused)" ] && [ "$(side_val gamma-foo-refused name)" = gamma-foo-refused ] && ok "--sync (a hand rename): followed, no call, the record follows to the new name" || bad "sync of a side session: rc=$rc $out"

# (g) NEW already listed on its project (a page line, or a pending entry): no call; the side record still ends, so it is not left behind under the old name
python3 - "$HOME/projects.json" <<'PY'
import json, sys
rec = json.load(open(sys.argv[1]))
rec["projects"]["prj_example"]["agents"]["gamma-foo-already"] = {"front": True, "role": "already", "mandate_line": "listed before"}
json.dump(rec, open(sys.argv[1], "w"))
PY
n0=$(calls)
out=$("$SALA" rename sala-test-side-e gamma-foo-already 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-already 2>/dev/null && [ ! -e "$(side_file sala-test-side-e)" ] && [ -f "$SALA_SIDE_DIR/retired/sala-test-side-e.side" ] \
    && [ -z "$(rowfield gamma-foo-already side)" ] && [ -z "$(rowfield gamma-foo-already project)" ] \
    && ok "NEW already listed: renamed with no project-agent call, the side record ended (the row not tagged: no listing was made)" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "listed NEW: rc=$rc calls=$(calls)"; }

echo "== the side record of a spawn in flight: the side-or-in-place decision waits for the .side file (spawn --side writes it late), on the same budget"
LU1=aaaaaaaa-0000-4000-8000-000000000031 LU2=aaaaaaaa-0000-4000-8000-000000000032 LU3=aaaaaaaa-0000-4000-8000-000000000033 LU4=aaaaaaaa-0000-4000-8000-000000000034
LU5=aaaaaaaa-0000-4000-8000-000000000035 LU6=aaaaaaaa-0000-4000-8000-000000000036
for n in l1:sala-test-side-l1:$LU1 l2:sala-test-side-l2:$LU2 l3:sala-test-nw1:$LU3 l4:sala-test-side-l4:$LU4 l5:sala-test-side-l5:$LU5 l6:sala-test-nw2:$LU6; do
    IFS=: read -r k s u <<<"$n"; hand "$s" "$u" "$HOME/work"; fake_up "$s"; "$SALA" adopt "$s" >/dev/null 2>&1; setname "$s" "gamma-foo-$k"
done
# (a) a young -side- session, its .side file lands 3 s late: the plan waits for it and takes the side path (lists NEW, ends the record), no in-place call
n0=$(calls)
rename_late "… waiting for the spawn of 'sala-test-side-l1' to land its side record" 'sidemake sala-test-side-l1 projects/foo gamma-foo-main' "$SALA" rename sala-test-side-l1 gamma-foo-l1 --dry-run
echo "$out" | sed 's/^/    /' | cut -c1-240
[ "$rc" = 0 ] && has "$out" "… waiting for the spawn of 'sala-test-side-l1' to land its side record (up to 60 s)" && [ "$el" -ge 2 ] && [ "$el" -lt "$(scale 15)" ] \
    && has "$out" "rename: lists 'gamma-foo-l1' on projects/foo (front, line: look into the foo hosting move) and ends the side record" && has "$out" "the side record of 'sala-test-side-l1' ends" \
    && ! has "$out" "in place" && [ "$(calls)" = "$n0" ] && ok "side record landed after ~3 s: waited (${el} s), the plan lists NEW and ends the side record, no in-place call planned" || bad "side record lands late: rc=$rc after ${el} s"
# (b) the same with no side file ever: today's behaviour after SALA_RENAME_MAP_WAIT (2 s): the in-place plan; one wait line only (the budget is spent once)
SECONDS=0; out=$(SALA_RENAME_MAP_WAIT=2 "$SALA" rename sala-test-side-l2 gamma-foo-l2 --dry-run 2>&1); rc=$?; el=$SECONDS
echo "$out" | sed 's/^/    /' | cut -c1-240
[ "$rc" = 0 ] && has "$out" "… waiting for the spawn of 'sala-test-side-l2' to land its side record (up to 2 s)" && [ "$el" -ge 2 ] && [ "$el" -lt "$(scale 9)" ] \
    && has "$out" "in place" && ! has "$out" "lists 'gamma-foo-l2'" && [ "$(echo "$out" | grep -c "waiting for the spawn")" = 1 ] \
    && ok "no side record: waited (${el} s), then the in-place plan as before, the wait spent once" || bad "no side record: rc=$rc after ${el} s"
# (c) a young session that is not a side one: no side-record wait, the in-place plan at once
SECONDS=0; out=$(SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-nw1 gamma-foo-l3 --dry-run 2>&1); rc=$?; el=$SECONDS
[ "$rc" = 0 ] && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] && has "$out" "in place" && ok "young non-side session: no extra wait line (${el} s), the in-place plan" || bad "young non-side: rc=$rc after ${el} s: $out"
# (d) --sync never waits, a young -side- session without a record included
SECONDS=0; out=$(SALA_RENAME_SYNC=1 SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-side-l4 gamma-foo-l4 2>&1); rc=$?; el=$SECONDS
[ "$rc" = 0 ] && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] && tmux has-session -t =gamma-foo-l4 2>/dev/null && ok "--sync: no wait on a young -side- session without a record (${el} s), the hand rename followed" || bad "sync, side-named: rc=$rc after ${el} s: $out"
# (e) the spawn operation answers exactly: an in-flight spawn op for a -side- name WITHOUT --side is no side spawn (no side-record wait)...
mkdir -p "$SALA_STATE_DIR/ops"; OPF="$SALA_STATE_DIR/ops/2-1.op"
printf 'id=2-1\nverb=spawn\narg=sala-test-side-l5\narg=--project\narg=projects/foo\narg=--role\narg=front\nstate=running\n' > "$OPF"
SECONDS=0; out=$(SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-side-l5 gamma-foo-l5 --dry-run 2>&1); rc=$?; el=$SECONDS
[ "$rc" = 0 ] && ! has "$out" "waiting for the spawn" && [ "$el" -lt "$(scale 6)" ] && has "$out" "in place" && ok "a spawn op without --side: not waited for, whatever the name says" || bad "op without --side: rc=$rc after ${el} s: $out"
# (f) ...and one with --side is, whatever the name (the side record lands 3 s late here too)
printf 'id=2-1\nverb=spawn\narg=sala-test-nw2\narg=--side\narg=--fork-of\narg=gamma-foo-main\nstate=running\n' > "$OPF"
rename_late "… waiting for the spawn of 'sala-test-nw2' to land its side record" 'sidemake sala-test-nw2 projects/foo gamma-foo-main' env SALA_RENAME_MAP_WAIT=30 "$SALA" rename sala-test-nw2 gamma-foo-l6 --dry-run
[ "$rc" = 0 ] && has "$out" "… waiting for the spawn of 'sala-test-nw2' to land its side record" && [ "$el" -ge 2 ] && has "$out" "rename: lists 'gamma-foo-l6' on projects/foo" && ! has "$out" "in place" \
    && ok "a spawn op with --side: waited for the record (${el} s), then the side plan" || { echo "$out" | sed 's/^/    /' | cut -c1-240; bad "op with --side: rc=$rc after ${el} s"; }
rm -f "$OPF"

echo "== SALA_CHAT_SESSION set (the one front agent): a renamed side session lists no agent and is a session of its project with no role"
KU1=aaaaaaaa-0000-4000-8000-000000000051 KU2=aaaaaaaa-0000-4000-8000-000000000052 KU3=aaaaaaaa-0000-4000-8000-000000000053 KU4=aaaaaaaa-0000-4000-8000-000000000054
export SALA_CHAT_SESSION=gamma-foo-chat
python3 -I - "$HOME/projects.json" <<'PY'
import datetime, json, sys   # a loaded box can run the cases above for longer than the record stays fresh: stamp it again
d = json.load(open(sys.argv[1])); d["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
json.dump(d, open(sys.argv[1], "w"))
PY
hand sala-test-side-k1 "$KU1" "$HOME/work"; hand sala-test-side-k2 "$KU2" "$HOME/work"; hand gamma-foo-control "$KU3" "$HOME/work"; hand sala-test-side-k3 "$KU4" "$HOME/work"
fake_up sala-test-side-k1 sala-test-side-k2 gamma-foo-control sala-test-side-k3
for n in sala-test-side-k1 sala-test-side-k2 gamma-foo-control sala-test-side-k3; do "$SALA" adopt "$n" >/dev/null 2>&1; done
sidemake sala-test-side-k1 projects/foo gamma-foo-main; sidemake sala-test-side-k2 "" gamma-foo-hand; sidemake sala-test-side-k3 "" gamma-foo-nobody
setname sala-test-side-k1 gamma-foo-kept; setname sala-test-side-k2 gamma-foo-handkept; setname sala-test-side-k3 gamma-foo-nohub
printf 'recorded\n' > "$HOME/client-mode-agent"
ended() {  # <old> <new> → the side record ended (in retired/, saying where it went, no was= line), the row is no side session: project projects/foo, no_role=1, no role
    [ ! -e "$(side_file "$1")" ] && [ ! -e "$(side_file "$2")" ] && [ ! -e "$(side_done_file "$1")" ] && [ ! -e "$(side_done_file "$2")" ] && grep -qxF "renamed_to=$2" "$SALA_SIDE_DIR/retired/$1.side" \
        && ! grep -q '^was=' "$SALA_SIDE_DIR/retired/$1.side" \
        && [ -z "$(rowfield "$2" side)" ] && [ -z "$(rowfield "$2" side_origin)" ] && [ -z "$(rowfield "$2" side_item)" ] && [ -z "$(rowfield "$2" side_at)" ] \
        && [ "$(rowfield "$2" project)" = projects/foo ] && [ "$(rowfield "$2" no_role)" = 1 ] && [ -z "$(rowfield "$2" role)" ]
}
kstate() { echo "side/: $(ls "$SALA_SIDE_DIR" "$SALA_SIDE_DIR/retired" | grep -E 'kept|side-k' | tr '\n' ' ') row: side=$(rowfield "$1" side) project=$(rowfield "$1" project) role=$(rowfield "$1" role) no_role=$(rowfield "$1" no_role)"; }
# (a) the plan, with a project record that cannot answer: nothing is asked of it, and it says what the row gets
n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$(SALA_PROJECT_RECORD="$HOME/stale.json" "$SALA" rename sala-test-side-k1 gamma-foo-kept --dry-run 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-260
[ "$rc" = 0 ] && has "$out" "the row tagged projects/foo, no role (no_role=1): no agent is listed" && has "$out" "the side record of 'sala-test-side-k1' ends" && ! has "$out" "lists 'gamma-foo-kept'" && ! has "$out" "in place" \
    && [ "$(calls)" = "$n0" ] && [ -f "$(side_file sala-test-side-k1)" ] && untouched sala-test-side-k1 gamma-foo-kept && ok "the plan: nothing listed, the record ends, the row gets the project and no_role; no call, nothing changed" || bad "chat plan: rc=$rc"
# (b) the real run, a write-up marker under the old name and a stale record: no stackshot call at all, the side record ends, the row has the project and no_role=1
: > "$(side_done_file sala-test-side-k1)"; n0=$(calls)
out=$(SALA_PROJECT_RECORD="$HOME/stale.json" "$SALA" rename sala-test-side-k1 gamma-foo-kept 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | cut -c1-260
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && ! has "$out" "is listed on" && tmux has-session -t =gamma-foo-kept 2>/dev/null && [ -n "$(row gamma-foo-kept)" ] \
    && ok "renamed with no stackshot call: no project-agent post, no record read" || bad "chat rename: rc=$rc calls=$(calls) (was $n0)"
ended sala-test-side-k1 gamma-foo-kept && ok "the side record ended (retired, no was= line, no marker owed); the row: side fields cleared, project projects/foo, no_role=1, no role" || bad "chat state: $(kstate gamma-foo-kept)"
# (c) the unregistered-session watch says nothing about it (a row with no_role is no agent to list), and does report an ordinary unlisted pane
python3 -c 'import datetime,json;print(json.dumps({"generated":datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"ids":{},"sessions":{}}))' > "$HOME/fresh-roles.json"   # the watch also asks the merged roles list (any board); a fresh one that names nobody
: > "$POSTS"; SALA_ROLES_FILE="$HOME/fresh-roles.json" SALA_RECORD_LIVE=off SALA_UNREGISTERED_GRACE=0 "$SALA" watch --unregistered >/dev/null 2>&1
grep -qF '*gamma-foo-control is live but not registered' "$POSTS" && ! grep -qF 'gamma-foo-kept' "$POSTS" \
    && ok "the watch posts about the control pane only, never about the renamed session" || bad "watch posts: $(grep -o '[a-z0-9-]* is live but not registered' "$POSTS" | tr '\n' ';')"
# (d) no project on the record: the origin's row gives it
n0=$(calls)
out=$("$SALA" rename sala-test-side-k2 gamma-foo-handkept 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && tmux has-session -t =gamma-foo-handkept 2>/dev/null && ended sala-test-side-k2 gamma-foo-handkept \
    && ok "the origin's project is the fallback: the same end state, no call" || { echo "$out" | sed 's/^/    /' | cut -c1-260; bad "chat rename, origin's project: rc=$rc $(kstate gamma-foo-handkept)"; }
# (e) no project anywhere: the existing refusal, in the plan too, nothing renamed, the record kept
n0=$(calls); MAP_BEFORE=$(slurp "$MAP")
out=$("$SALA" rename sala-test-side-k3 gamma-foo-nohub --dry-run 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "is a side session with no project on its record (nor has its origin 'gamma-foo-nobody' one)" && untouched sala-test-side-k3 gamma-foo-nohub \
    && ok "no hub: refused in the plan" || bad "no hub plan: rc=$rc $out"
out=$("$SALA" rename sala-test-side-k3 gamma-foo-nohub 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "is a side session with no project on its record" && [ "$(calls)" = "$n0" ] && untouched sala-test-side-k3 gamma-foo-nohub && [ -f "$(side_file sala-test-side-k3)" ] && [ "$(rowfield sala-test-side-k3 side)" = 1 ] \
    && ok "no hub: refused, nothing renamed, record and row kept, no call" || bad "no hub: rc=$rc calls=$(calls)"
unset SALA_CHAT_SESSION

echo "== the state keyed by the session's name follows the rename: compact.tsv, the watch state (wrap, wrapwhy, wakefail, wakeunknown), stuck.state, a side record"
# One session renamed with every state seeded under its name and under a neighbor's (st2, and st1x whose name starts like OLD's): afterward only NEW has the keys,
# the neighbors' are untouched; the helpers run again change nothing (a retry); a state with no file or no key for the session is no failure.
SK1=aaaaaaaa-0000-4000-8000-000000000031 SK2=aaaaaaaa-0000-4000-8000-000000000032 SK3=aaaaaaaa-0000-4000-8000-000000000033 SK4=aaaaaaaa-0000-4000-8000-000000000034
hand sala-test-st1 "$SK1" "$HOME/work"; hand sala-test-st3 "$SK3" "$HOME/work"; hand sala-test-side-s1 "$SK4" "$HOME/work"
fake_up sala-test-st1 sala-test-st3 sala-test-side-s1
for n in sala-test-st1 sala-test-st3 sala-test-side-s1; do "$SALA" adopt $n >/dev/null 2>&1; done
WS="$SALA_LOG_DIR/salamander-watch.state"; SQ="$SALA_STATE_DIR/stuck.state"
mkdir -p "$SALA_STATE_DIR" "$SALA_LOG_DIR"
printf 'sala-test-st1\t400000\nsala-test-st2\t300000\nsala-test-st1x\t250000\n' > "$SALA_COMPACT"
printf 'boot=1\nwrap.sala-test-st1=cleared 1700000000 conv-a 4242\nwrapwhy.sala-test-st1=busy\nwakefail.sala-test-st1=1700000100\nwakeunknown.sala-test-st1=1700000200\nwrap.sala-test-st2=sent 1 c 2 0\nwrapwhy.sala-test-st1x=idle\nwakefail.sala-test-st2=9\nsleepfail.sala-test-st1=7\n' > "$WS"
printf 's.sala-test-st1.hash=abc\ns.sala-test-st1.since=1700000300\ns.sala-test-st1.posted=1\ns.sala-test-st1.pane=%%7\ns.sala-test-st1.sess=sala-test-st1\ns.sala-test-st2.hash=zzz\ns.sala-test-st2.sess=sala-test-st2\ns.sala-test-st1x.hash=yyy\n' > "$SQ"
WS_BEFORE=$(slurp "$WS"); SQ_BEFORE=$(slurp "$SQ"); CT_BEFORE=$(slurp "$SALA_COMPACT")
setname sala-test-st1 sala-test-st1n   # the fake CLI takes the /rename (as the side cases above do)
out=$("$SALA" rename sala-test-st1 sala-test-st1n 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "✅ 'sala-test-st1' is now 'sala-test-st1n'" && ! has "$out" "⚠" && ok "the rename itself went through, no warning" || { echo "$out" | sed 's/^/    /' | cut -c1-230; bad "state rename: rc=$rc"; }
[ "$(slurp "$SALA_COMPACT")" = $'sala-test-st1n\t400000\nsala-test-st2\t300000\nsala-test-st1x\t250000' ] && ok "compact.tsv: the row follows, the neighbors' rows stand" || bad "compact.tsv: $(slurp "$SALA_COMPACT")"
for k in wrap wrapwhy wakefail wakeunknown; do
    grep -q "^$k.sala-test-st1=" "$WS" && bad "watch state still has $k.sala-test-st1" ; grep -q "^$k.sala-test-st1n=" "$WS" || bad "watch state lacks $k.sala-test-st1n"
done
grep -qx 'wrap.sala-test-st1n=cleared 1700000000 conv-a 4242' "$WS" && grep -qx 'wrapwhy.sala-test-st1n=busy' "$WS" && grep -qx 'wakefail.sala-test-st1n=1700000100' "$WS" && grep -qx 'wakeunknown.sala-test-st1n=1700000200' "$WS" \
    && grep -qx 'boot=1' "$WS" && grep -qx 'wrap.sala-test-st2=sent 1 c 2 0' "$WS" && grep -qx 'wrapwhy.sala-test-st1x=idle' "$WS" && grep -qx 'wakefail.sala-test-st2=9' "$WS" && grep -qx 'sleepfail.sala-test-st1=7' "$WS" \
    && [ "$(wc -l < "$WS")" = "$(printf '%s\n' "$WS_BEFORE" | wc -l)" ] \
    && ok "watch state: wrap, wrapwhy, wakefail and wakeunknown follow with their values; other sessions' keys, boot and the project-keyed sleepfail stand" || { slurp "$WS" | sed 's/^/    /'; bad "watch state after the rename"; }
grep -q '^s\.sala-test-st1\.' "$SQ" && bad "stuck.state still has s.sala-test-st1.*"
grep -qx 's.sala-test-st1n.hash=abc' "$SQ" && grep -qx 's.sala-test-st1n.since=1700000300' "$SQ" && grep -qx 's.sala-test-st1n.posted=1' "$SQ" && grep -qx 's.sala-test-st1n.pane=%7' "$SQ" && grep -qx 's.sala-test-st1n.sess=sala-test-st1n' "$SQ" \
    && grep -qx 's.sala-test-st2.hash=zzz' "$SQ" && grep -qx 's.sala-test-st2.sess=sala-test-st2' "$SQ" && grep -qx 's.sala-test-st1x.hash=yyy' "$SQ" && [ "$(wc -l < "$SQ")" = 8 ] \
    && ok "stuck.state: every s.<name>.* field follows (the .sess value is the new name); the neighbors' stand" || { slurp "$SQ" | sed 's/^/    /'; bad "stuck.state after the rename"; }
# a retry of the same rename: the helpers find nothing under OLD and write nothing (the neighbors' keys, and NEW's, are not dropped)
WS_AFTER=$(slurp "$WS"); SQ_AFTER=$(slurp "$SQ"); CT_AFTER=$(slurp "$SALA_COMPACT"); wsm=$(stat -c %Y.%y "$WS"); sleep 1
compact_rename sala-test-st1 sala-test-st1n; c1=$?; watch_state_rename sala-test-st1 sala-test-st1n; c2=$?; stuck_state_rename sala-test-st1 sala-test-st1n; c3=$?
[ "$c1$c2$c3" = 000 ] && [ "$(slurp "$WS")" = "$WS_AFTER" ] && [ "$(slurp "$SQ")" = "$SQ_AFTER" ] && [ "$(slurp "$SALA_COMPACT")" = "$CT_AFTER" ] && [ "$(stat -c %Y.%y "$WS")" = "$wsm" ] \
    && ok "run again: rc 0 and nothing rewritten" || bad "retry: rc=$c1$c2$c3"
# no file at all, and no key for the session: no-ops that succeed
mv "$WS" "$WS.off"; mv "$SQ" "$SQ.off"; mv "$SALA_COMPACT" "$SALA_COMPACT.off"
compact_rename a b && watch_state_rename a b && stuck_state_rename a b && [ ! -e "$WS" ] && [ ! -e "$SQ" ] && [ ! -e "$SALA_COMPACT" ] && ok "a missing file is a no-op (and not created)" || bad "missing files"
mv "$WS.off" "$WS"; mv "$SQ.off" "$SQ"; mv "$SALA_COMPACT.off" "$SALA_COMPACT"
compact_rename nosuch other && watch_state_rename nosuch other && stuck_state_rename nosuch other && [ "$(slurp "$WS")" = "$WS_AFTER" ] && [ "$(slurp "$SQ")" = "$SQ_AFTER" ] && [ "$(slurp "$SALA_COMPACT")" = "$CT_AFTER" ] && ok "a session with no key is a no-op" || bad "missing keys"
# a rename whose NEW already has stale keys: OLD's keys replace them
printf 'wrap.sala-test-st3=sent 5 c 6 0\nwrap.sala-test-stz=failed 1 c 2\nwakefail.sala-test-stz=3\n' >> "$WS"
setname sala-test-st3 sala-test-stz
out=$("$SALA" rename sala-test-st3 sala-test-stz 2>&1); rc=$?
[ "$rc" = 0 ] && grep -qx 'wrap.sala-test-stz=sent 5 c 6 0' "$WS" && [ "$(grep -c '^wrap.sala-test-stz=' "$WS")" = 1 ] && grep -qx 'wakefail.sala-test-stz=3' "$WS" && ! grep -q '^wrap.sala-test-st3=' "$WS" \
    && ok "NEW's stale key of a kind OLD has gives way to OLD's; a kind OLD lacks is left" || { slurp "$WS" | sed 's/^/    /'; bad "stale NEW keys: rc=$rc"; }
# a side session renamed to another side name: its record (and write-up marker) follow, the name= line says the new name; the retry finds nothing
sidemake sala-test-side-s1 projects/foo gamma-foo-main; : > "$(side_done_file sala-test-side-s1)"
setname sala-test-side-s1 sala-test-side-s2
n0=$(calls); out=$("$SALA" rename sala-test-side-s1 sala-test-side-s2 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(calls)" = "$n0" ] && [ ! -e "$(side_file sala-test-side-s1)" ] && [ ! -e "$(side_done_file sala-test-side-s1)" ] && [ -f "$(side_file sala-test-side-s2)" ] && [ -f "$(side_done_file sala-test-side-s2)" ] \
    && [ "$(side_val sala-test-side-s2 name)" = sala-test-side-s2 ] && [ "$(side_val sala-test-side-s2 origin)" = gamma-foo-main ] && [ "$(side_val sala-test-side-s2 project)" = projects/foo ] && [ -z "$(ls "$SALA_SIDE_DIR/retired" 2>/dev/null | grep side-s)" ] \
    && ok "side to side: the .side record and the .done marker move to the new name, the record's other lines kept, nothing retired" || { echo "$out" | sed 's/^/    /' | cut -c1-230; bad "side record: rc=$rc"; }
rename_side_move sala-test-side-s1 sala-test-side-s2 && [ "$(side_val sala-test-side-s2 name)" = sala-test-side-s2 ] && ok "side record: run again, a no-op" || bad "side record retry"

echo "== a rename leaves no state file keyed by the old name: scan the whole HOME for it afterward"
# Every file sala keeps per session NAME is seeded the way its writer writes it (the real function, or the writer's own printf), one session renamed, then the HOME is
# searched for the old name. A file that still holds it is a miss unless it is on the keep-list (a record of the past: logs, the map and session histories, the rename
# record, the registry's alias list, the CLI's own session files). A new name-keyed file is found here by its first rename, and is moved in lib/rename.sh or listed.
# KNOWN_MISSES is the files a rename still leaves under the old name and no fix exists for yet: the suite fails when one STOPS missing (delete its line then), so the list only shrinks.
KNOWN_MISSES=()
SC1=aaaaaaaa-0000-4000-8000-000000000041 SC2=aaaaaaaa-0000-4000-8000-000000000042 SC3=aaaaaaaa-0000-4000-8000-000000000043
hand sala-test-sc1 "$SC1" "$HOME/work"; hand sala-test-sc2 "$SC2" "$HOME/work"; hand sala-test-side-sc1 "$SC3" "$HOME/work"
fake_up sala-test-sc1 sala-test-sc2 sala-test-side-sc1
for n in sala-test-sc1 sala-test-sc2 sala-test-side-sc1; do "$SALA" adopt $n >/dev/null 2>&1; done
scan_old() {  # <old name> → the files under HOME that hold it as a whole name, in their text or in their path, and are not on the keep-list, one path (below HOME) per line
    local f rel
    while IFS= read -r f; do
        rel=${f#"$HOME"/}
        case "$rel" in
            *.log|*/map-history/*|*/sessions-history/*|*-renames.jsonl|.claude/sessions/*.json|*rename-listed.tsv) continue ;;
            .local/state/salamander/sessions.json)   # the registry: the name stays only in a row's `aliases` list
                python3 -I - "$f" "$1" <<'PY' && continue
import json, re, sys
def strip(x):
    if isinstance(x, dict): return {k: strip(v) for k, v in x.items() if k != "aliases"}
    if isinstance(x, list): return [strip(v) for v in x]
    return x
sys.exit(1 if re.search(re.escape(sys.argv[2]) + r"($|[^A-Za-z0-9_-])", json.dumps(strip(json.load(open(sys.argv[1]))))) else 0)
PY
                ;;
        esac
        printf '%s\n' "$rel"
    done < <({ grep -rIlE "$1(\$|[^A-Za-z0-9_-])" "$HOME" 2>/dev/null; find "$HOME" -type f 2>/dev/null | grep -E "$1(\$|[^A-Za-z0-9_-])"; } | LC_ALL=C sort -u)   # contents, and file NAMES (a name in a path)
}
miss_known() { local f; for f in ${KNOWN_MISSES[@]+"${KNOWN_MISSES[@]}"}; do [ "$f" = "$1" ] && return 0; done; return 1; }
seeded() { grep -qE "$2(\$|[^A-Za-z0-9_-])" "$1" 2>/dev/null && ok "seeded: ${1#"$HOME"/} holds $2" || bad "seed lacks $2: ${1#"$HOME"/}"; }   # the scan means nothing over a file that never had the name

mkdir -p "$SALA_STATE_DIR" "$SALA_LOG_DIR" "$SALA_SET_DIR"
_lane_locked _lane_put sala-test-sc1 subscription-1; _lane_locked _lane_put sala-test-sc2 subscription-1
lane_home_set sala-test-sc1 subscription-1 opus; lane_pin_set sala-test-sc1 subscription-1
_model_locked _model_put sala-test-sc1 opus high; _model_locked _model_put sala-test-sc2 opus high
printf 'sala-test-sc1\t400000\nsala-test-sc2\t300000\n' > "$SALA_COMPACT"
printf 'wrap.sala-test-sc1=cleared 1700000000 conv-a 4242\nwrapwhy.sala-test-sc1=busy\nwakefail.sala-test-sc1=1700000100\nwakeunknown.sala-test-sc1=1700000200\nwrap.sala-test-sc2=sent 1 c 2 0\n' > "$WS"
printf 's.sala-test-sc1.hash=abc\ns.sala-test-sc1.sess=sala-test-sc1\ns.sala-test-sc2.hash=zzz\ns.sala-test-sc2.sess=sala-test-sc2\n' > "$SQ"
note_add_for sala-test-sc1 "$SC1" 4242 "an open note for the pane" >/dev/null
defer_add sala-test-sc1 "still busy" 0 1700000000-111; defer_add sala-test-sc2 "still busy" 0 1700000000-111
printf '1700000000\t%s\tsala-test-sc1\n1700000001\t%s\tsala-test-sc2\n' "$SC1" "$SC2" > "$SALA_INBOX_LEDGER"
set_create 1700000000-111 Recycle recycle 3 0 2.1.0 1 out=sala-test-sc1 out=sala-test-sc2 later=sala-test-sc1 back=sala-test-sc3
# a revive --only set and its pointer file (sets/current.only.<name>), the same for a list; the auto engineer's marker (and its retire clock), a side mandate, the anchor-hub held keys
set_create 1700000000-222 Revive only.sala-test-sc1 1 0 2.1.0 1 out=sala-test-sc1 "fscope=sala-test-sc1"; set_point only.sala-test-sc1 1700000000-222
set_create 1700000000-333 Revive only.sala-test-sc2,sala-test-sc1 2 0 2.1.0 1 out=sala-test-sc2 out=sala-test-sc1 "fscope=sala-test-sc2,sala-test-sc1"; set_point only.sala-test-sc2,sala-test-sc1 1700000000-333
mkdir -p "$SALA_STATE_DIR/auto" "$SALA_STATE_DIR/mandates" "$SALA_INBOX_HOLD_DIR"
printf 'item=item-7\nproject=projects/foo\nlead=gamma-foo-main\nname=sala-test-sc1\nautoretire=sala-test-sc1\nlane=subscription-1\nts=1700000000\nop=op-1\ntmuxid=$1:1700000000\n' > "$SALA_STATE_DIR/auto/sala-test-sc1"
printf 'item=item-7\nproject=projects/foo\nlead=gamma-foo-main\nname=sala-test-sc2\nlane=subscription-1\nts=1700000000\nop=op-2\n' > "$SALA_STATE_DIR/auto/sala-test-sc2"
printf '1700000000 check\n' > "$SALA_STATE_DIR/auto/.try-sala-test-sc1"
printf '# Side conversation: sala-test-sc1\n\nYou are `sala-test-sc1`, a SIDE CONVERSATION.\n' > "$SALA_STATE_DIR/mandates/side-sala-test-sc1.md"
printf '%s\n%s\n%s\n' "$SC1" sala-test-sc1 sala-test-sc2 > "$SALA_INBOX_HOLD_DIR/held-msg.txt"; printf 'sala-test-sc1\nsala-test-sc3\n' > "$SALA_INBOX_HOLD_DIR/held-hub.txt"
for f in "$SALA_LANES" "$SALA_LANE_HOME" "$SALA_LANE_PINS" "$SALA_MODELS" "$SALA_COMPACT" "$WS" "$SQ" "$SALA_LOG_DIR/salamander-notes.tsv" "$SALA_DEFERRED" "$SALA_INBOX_LEDGER" "$SALA_SET_DIR/1700000000-111" "$SALA_SET_DIR/1700000000-222" "$SALA_SET_DIR/1700000000-333" "$SALA_STATE_DIR/auto/sala-test-sc1" "$SALA_STATE_DIR/mandates/side-sala-test-sc1.md" "$SALA_INBOX_HOLD_DIR/held-msg.txt" "$SALA_INBOX_HOLD_DIR/held-hub.txt" "$MAP"; do seeded "$f" sala-test-sc1; done
[ -f "$SALA_SET_DIR/current.only.sala-test-sc1" ] && [ -f "$SALA_SET_DIR/current.only.sala-test-sc2_sala-test-sc1" ] && [ -f "$SALA_STATE_DIR/auto/.try-sala-test-sc1" ] && ok "seeded: the set pointer files and the auto retire clock exist under the old name" || bad "seed lacks the set pointer files or the auto clock"
setname sala-test-sc1 sala-test-sc1n
out=$("$SALA" rename sala-test-sc1 sala-test-sc1n 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "✅ 'sala-test-sc1' is now 'sala-test-sc1n'" || { echo "$out" | sed 's/^/    /' | cut -c1-230; bad "scan rename: rc=$rc"; }
left=$(scan_old sala-test-sc1); new_known=(); sc_bad=0
while IFS= read -r f; do
    [ -n "$f" ] || continue
    if miss_known "$f"; then new_known+=("$f"); else sc_bad=1; bad "after the rename a file still holds the old name and is not on the keep-list: $f: $(grep -hE 'sala-test-sc1($|[^A-Za-z0-9_-])' "$HOME/$f" | head -2 | cut -c1-140 | tr '\n' '|')"; fi
done <<< "$left"
for f in ${KNOWN_MISSES[@]+"${KNOWN_MISSES[@]}"}; do [[ " ${new_known[*]-} " == *" $f "* ]] || { sc_bad=1; bad "known miss now fixed, delete it from KNOWN_MISSES: $f"; }; done
[ "$sc_bad" = 0 ] && ok "no file outside the keep-list holds the old name after the rename"
# the neighbor's rows (sala-test-sc2) stand in every file the rename touched
grep -q 'sala-test-sc2' "$SALA_DEFERRED" && grep -q 'sala-test-sc2' "$SALA_INBOX_LEDGER" && grep -qx 'out=sala-test-sc2' "$SALA_SET_DIR/1700000000-111" && grep -qx 'back=sala-test-sc3' "$SALA_SET_DIR/1700000000-111" \
    && ok "the neighbor's deferred row, inbox hold and set lines stand" || bad "the neighbor's rows were touched"
awk -F'\t' '$1=="sala-test-sc1n" && $6=="1700000000-111"' "$SALA_DEFERRED" | grep -q . && grep -q "^[0-9]*	$SC1	sala-test-sc1n$" "$SALA_INBOX_LEDGER" && grep -qx 'out=sala-test-sc1n' "$SALA_SET_DIR/1700000000-111" && grep -qx 'later=sala-test-sc1n' "$SALA_SET_DIR/1700000000-111" \
    && ok "the deferred row, the inbox hold and the set's out= and later= lines carry the new name, other columns kept" || bad "moved rows: $(slurp "$SALA_DEFERRED") $(slurp "$SALA_INBOX_LEDGER")"
# the leftovers: scope lines and pointer files of --only sets, the auto marker, the side mandate, the anchor-hub held keys
SD1="$SALA_SET_DIR/1700000000-222"; SD2="$SALA_SET_DIR/1700000000-333"
grep -qx 'scope=only.sala-test-sc1n' "$SD1" && grep -qx 'fscope=sala-test-sc1n' "$SD1" && grep -qx 'out=sala-test-sc1n' "$SD1" && grep -qx 'scope=only.sala-test-sc2,sala-test-sc1n' "$SD2" && grep -qx 'fscope=sala-test-sc2,sala-test-sc1n' "$SD2" \
    && ok "a revive --only set: scope= and fscope= say the new name (one name swapped in a list)" || bad "set scope lines: $(slurp "$SD1") $(slurp "$SD2")"
[ ! -e "$SALA_SET_DIR/current.only.sala-test-sc1" ] && [ "$(slurp "$SALA_SET_DIR/current.only.sala-test-sc1n")" = 1700000000-222 ] && [ ! -e "$SALA_SET_DIR/current.only.sala-test-sc2_sala-test-sc1" ] && [ "$(slurp "$SALA_SET_DIR/current.only.sala-test-sc2_sala-test-sc1n")" = 1700000000-333 ] \
    && ok "the set pointer files moved to the new name, their set id kept" || bad "set pointer files: $(ls "$SALA_SET_DIR" | tr '\n' ' ')"
AM="$SALA_STATE_DIR/auto/sala-test-sc1n"
[ ! -e "$SALA_STATE_DIR/auto/sala-test-sc1" ] && [ ! -e "$SALA_STATE_DIR/auto/.try-sala-test-sc1" ] && [ -f "$SALA_STATE_DIR/auto/.try-sala-test-sc1n" ] && grep -qx 'name=sala-test-sc1n' "$AM" && grep -qx 'autoretire=sala-test-sc1n' "$AM" && grep -qx 'tmuxid=\$1:1700000000' "$AM" && grep -qx 'op=op-1' "$AM" && grep -qx 'name=sala-test-sc2' "$SALA_STATE_DIR/auto/sala-test-sc2" \
    && ok "the auto marker and its retire clock moved, name= and autoretire= say the new name, the rest and the neighbor's marker stand" || bad "auto marker: $(slurp "$AM")"
MD="$SALA_STATE_DIR/mandates/side-sala-test-sc1n.md"
[ ! -e "$SALA_STATE_DIR/mandates/side-sala-test-sc1.md" ] && grep -qx '# Side conversation: sala-test-sc1n' "$MD" && grep -q 'You are `sala-test-sc1n`, a SIDE' "$MD" \
    && ok "the side mandate file moved to side-<new>.md, its heading and text say the new name" || bad "side mandate: $(slurp "$MD")"
[ "$(slurp "$SALA_INBOX_HOLD_DIR/held-msg.txt")" = "$(printf '%s\n%s\n%s' "$SC1" sala-test-sc1n sala-test-sc2)" ] && [ "$(slurp "$SALA_INBOX_HOLD_DIR/held-hub.txt")" = "$(printf '%s\n%s' sala-test-sc1n sala-test-sc3)" ] \
    && ok "the anchor-hub held keys moved to the new name (both files), the other keys stand" || bad "held keys: $(slurp "$SALA_INBOX_HOLD_DIR/held-msg.txt") | $(slurp "$SALA_INBOX_HOLD_DIR/held-hub.txt")"
# the deferred list's lock: concurrent defer_add calls lose no row, and the watch's settle of a pass keeps what a rename or a defer_add did meanwhile
SAVE_DEFERRED=$SALA_DEFERRED; SALA_DEFERRED="$HOME/race-deferred.tsv"; rm -f "$SALA_DEFERRED"
for i in 1 2 3 4 5 6 7 8; do defer_add "sala-test-rc$i" "busy" 0 "" & done; wait
[ "$(wc -l < "$SALA_DEFERRED")" = 8 ] && [ "$(cut -f1 "$SALA_DEFERRED" | sort -u | wc -l)" = 8 ] && ok "eight concurrent defer_add calls leave eight rows" || bad "concurrent defer_add: $(wc -l < "$SALA_DEFERRED") rows: $(cut -f1 "$SALA_DEFERRED" | tr '\n' ' ')"
rm -f "$SALA_DEFERRED"; printf 'pa\t1\tw\t0\t0\t\npb\t1\tw\t0\t0\t\n' > "$SALA_DEFERRED"
printf 'pa\npb\n' > "$HOME/race.seen"; printf 'pa\t1\tw\t0\t0\t-\t5\t2\t0\n' > "$HOME/race.kept"      # the pass read pa and pb, keeps pa (with its later-list state) and drops pb
deferred_rename pa pn; defer_add pc "busy" 0 ""                                                  # while it ran: pa renamed, pc deferred
deferred_settle "$HOME/race.seen" "$HOME/race.kept"
[ "$(cut -f1 "$SALA_DEFERRED" | sort | tr '\n' ' ')" = "pc pn " ] && ok "the settle keeps a row renamed meanwhile (under the new name, not reverted) and a row added meanwhile, and drops what the pass dropped" || bad "settle: $(cut -f1 "$SALA_DEFERRED" | tr '\n' ' ')"
printf 'pn\t1\tw\t0\t0\t\n' > "$SALA_DEFERRED"; printf 'pn\n' > "$HOME/race.seen"; printf 'pn\t1\tw\t0\t0\t-\t0\t0\t0\n' > "$HOME/race.kept"; defer_add pn "busy" 0 setX
deferred_settle "$HOME/race.seen" "$HOME/race.kept"
[ "$(cut -f6 "$SALA_DEFERRED")" = setX ] && ok "the settle keeps the set id a defer_add moved meanwhile" || bad "settle set id: $(cat "$SALA_DEFERRED")"
rm -f "$SALA_DEFERRED" "$SALA_DEFERRED.lock" "$HOME/race.seen" "$HOME/race.kept"; SALA_DEFERRED=$SAVE_DEFERRED
# a side session renamed to another side name (its record and marker move; the registry row, the map row and the lane rows as above)
sidemake sala-test-side-sc1 projects/foo gamma-foo-main; : > "$(side_done_file sala-test-side-sc1)"
mv "$HOME/mandate-sala-test-side-sc1.md" "$HOME/mandate-m1.md"; sed -i 's/sala-test-side-sc1/x/' "$HOME/mandate-m1.md" "$(side_file sala-test-side-sc1)"; sed -i "s#^mandate=.*#mandate=$HOME/mandate-m1.md#; s#^name=.*#name=sala-test-side-sc1#" "$(side_file sala-test-side-sc1)"
mkdir -p "$SALA_STATE_DIR/mandates"; printf '# Side conversation: sala-test-side-sc1\n\nYou are `sala-test-side-sc1`.\n' > "$SALA_STATE_DIR/mandates/side-sala-test-side-sc1.md"
sed -i "s#^mandate=.*#mandate=$SALA_STATE_DIR/mandates/side-sala-test-side-sc1.md#" "$(side_file sala-test-side-sc1)"
seeded "$(side_file sala-test-side-sc1)" sala-test-side-sc1
setname sala-test-side-sc1 sala-test-side-sc2
out=$("$SALA" rename sala-test-side-sc1 sala-test-side-sc2 2>&1); rc=$?
[ "$rc" = 0 ] || { echo "$out" | sed 's/^/    /' | cut -c1-230; bad "side scan rename: rc=$rc"; }
[ -f "$SALA_STATE_DIR/mandates/side-sala-test-side-sc2.md" ] && grep -qx "mandate=$SALA_STATE_DIR/mandates/side-sala-test-side-sc2.md" "$(side_file sala-test-side-sc2)" && ok "a side session: the mandate file moved and its record's mandate= line points at it" || bad "side mandate: $(slurp "$(side_file sala-test-side-sc2)")"
left=$(scan_old sala-test-side-sc1)
[ -z "$left" ] && ok "a side session: no file outside the keep-list holds the old name" || bad "a side session's rename left the old name in: $(echo $left)"

echo "== the READ-BACK default wait outlasts the record's lag (stackshot's record took 20-60 s to show a rename: one try must complete)"
# A stand-in clock: sleep advances SECONDS and costs no time; the record shows the rename 50 s after the first look. The default wait (no SALA_READBACK_WAIT) must reach it.
rb=$(env -u SALA_READBACK_WAIT -u SALA_READBACK_POLL ROOT="$ROOT" RBDIR="$HOME" bash -c '
    source "$LIB_COMMON"
    stackshot_client() { return 1; }
    printf "{\"schema\":1,\"by_key\":{\"projects/foo\":\"p1\"},\"projects\":{\"p1\":{\"key\":\"projects/foo\",\"agents\":{\"%s\":{\"front\":true}}}}}\n" new > "$RBDIR/rb-new.json"
    printf "{\"schema\":1,\"by_key\":{\"projects/foo\":\"p1\"},\"projects\":{\"p1\":{\"key\":\"projects/foo\",\"agents\":{\"%s\":{\"front\":true}}}}}\n" old > "$RBDIR/rb-old.json"
    SECONDS=0
    record_file_r() { local -n _o=$1; if [ "$SECONDS" -ge 50 ]; then _o=$RBDIR/rb-new.json; else _o=$RBDIR/rb-old.json; fi; REC_NOTE="stub"; }
    sleep() { SECONDS=$((SECONDS + ${1%.*})); }
    if agent_record_read_back projects/foo new old; then echo "ok at ${SECONDS}s (wait ${SALA_READBACK_WAIT}s)"; else echo "FAILED at ${SECONDS}s (wait ${SALA_READBACK_WAIT}s): $ARB_WHY"; fi' 2>&1 | tail -1)
case "$rb" in "ok at "*) ok "a record that shows the rename after 50 s is read back inside the default wait ($rb)" ;; *) bad "default read-back wait cut a 50 s lag: $rb" ;; esac
rm -f "$HOME/rb-new.json" "$HOME/rb-old.json"

[ "$fail" = 0 ] && echo "rename: all passed" || { echo "rename: FAILED"; exit 1; }
