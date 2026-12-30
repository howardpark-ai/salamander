#!/usr/bin/env bash
# Which session names a machine starts (lib/common.sh, THE NAMES THIS MACHINE STARTS): SALA_NEVER_START_FILE lists names another machine owns,
# SALA_ONLY_START_FILE the only names this one starts. Checked on a private tmux server with the compiled fake claude: unset = nothing changes; spawn (dry
# run, with a role and mandate, a generated throwaway, the queued op), rename into (and --sync), revive, wake, restore, adopt, a move's receiving check and
# a sweep all refuse a listed name and say which list; an ordinary name still starts; a never-start file that cannot be read refuses nothing and is
# reported, an only-these file that cannot be read starts nothing. Names are invented. The auto spawn door is checked in tests/autospawn.sh.
# SAFETY: every kill is through kill_fake_claude (this suite's own fake under its temporary HOME); the tmux server is a private socket.
# Usage: bash tests/nameown.sh   (exit 0 = pass)
set -u
unset SALA_NEVER_START_FILE SALA_ONLY_START_FILE SALA_CGROUP_FILE SALA_OP_ID SALA_OP_FROM SALA_OWNER_GATE SALA_SESSION_ID SALA_STATE_DIR SALA_SLEEP_DIR \
      SALA_FLEET_HOSTS SALA_BOOT_ID SALA_STACKSHOT_DIR SALA_STACKSHOT_CLIENT SALA_PROJECT_RECORD
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
sandbox_init --tmux --fake-claude
as_op_unit
export SALA_OP_QUEUE=off SALA_OP_STUCK=off SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off
mkdir -p "$HOME/work"
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
case "$*" in *is-active*) exit 3 ;; *is-system-running*) echo running; exit 0 ;; *cat*tmux.service*) exit 1 ;; *) exit 0 ;; esac
EOF
chmod +x "$HOME/.local/bin/systemctl"
tmux new-session -d -s keep-alive; tmux set -g exit-empty off
tmux set-environment -g FAKE_LOG "$FAKE_LOG"; tmux set-environment -g FAKE_TYPED_LOG "$FAKE_TYPED_LOG"
lib_r common.sh
# shellcheck source=/dev/null
. "$LIB_FILE"
NEVER="$HOME/never-names"; ONLY="$HOME/only-names"
printf '# owned by the other machine\nscratch-owned   scratch-taken # two\n' > "$NEVER"
printf 'scratch-mine\n' > "$ONLY"

OUT=""; RC=0
run() { OUT=$("$SALA" "$@" 2>&1); RC=$?; }
never() { SALA_NEVER_START_FILE=$NEVER run "$@"; }
only() { SALA_ONLY_START_FILE=$ONLY run "$@"; }
has() { grep -qF -- "$2" <<< "$1"; }
exists() { tmux has-session -t "=$1" 2>/dev/null; }
refused() {  # <label> <text the refusal holds>
    [ "$RC" != 0 ] && has "$OUT" "$2" && ok "$1" || bad "$1: rc=$RC — $OUT"
}
mk() {  # <name> <uuid n> → a fake claude in a session of that name, in the pane map
    tmux new-session -d -s "$1" -c "$HOME/work" -e FAKE_SESSION_ID="$(uuid "$2")" -e FAKE_NAME="$1"
    tmux send-keys -t "$1" 'claude' Enter
    fake_up "$1" >/dev/null || bad "the fake claude of $1 did not come up"
    ledger_write add "$1" "$(uuid "$2")" "$1" "$HOME/work" >/dev/null 2>&1
}
gone() { ledger_write add "$1" "$(uuid "$2")" "$1" "$HOME/work" >/dev/null 2>&1; }   # <name> <uuid n> → a pane-map row with no tmux session

echo "== neither set: nothing changes"
run spawn scratch-owned --dry-run
[ "$RC" = 0 ] && has "$OUT" "would spawn 'scratch-owned'" && ok "a plain dry run would spawn it" || bad "unset: rc=$RC — $OUT"

echo "== spawn"
never spawn scratch-owned --dry-run; refused "never-start: the dry run refuses, naming the list" "never-start list (SALA_NEVER_START_FILE"
never spawn scratch-taken; refused "never-start: a real spawn refuses" "never-start list"
! exists scratch-taken && ok "...and no tmux session is made" || bad "a session was made"
never spawn scratch-owned --role work --mandate "one line" --dry-run; refused "never-start: with --role and --mandate" "never-start list"
only spawn scratch-free --dry-run; refused "only-these: a name not listed is refused" "only-these-names list (SALA_ONLY_START_FILE"
only spawn --dry-run; refused "only-these: a generated throwaway name is refused" "only-these-names list"
only spawn scratch-mine --dry-run
[ "$RC" = 0 ] && ok "only-these: the listed name passes" || bad "only mine: rc=$RC — $OUT"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 1)"; tmux set-environment -g FAKE_NAME scratch-free
never spawn scratch-free
[ "$RC" = 0 ] && exists scratch-free && ok "an ordinary name still starts with the never-start list set" || bad "ordinary: rc=$RC — $OUT"
tmux set-environment -gu FAKE_SESSION_ID; tmux set-environment -gu FAKE_NAME

echo "== a list that cannot be read"
SALA_NEVER_START_FILE="$HOME/no-such-file" run spawn scratch-owned --dry-run
[ "$RC" = 0 ] && has "$OUT" "cannot be read: no name on it is refused" && ok "never-start unreadable: the start goes on and the failure is said" || bad "never unreadable: rc=$RC — $OUT"
SALA_ONLY_START_FILE="$HOME/no-such-file" run spawn scratch-mine --dry-run; refused "only-these unreadable: nothing starts" "cannot be read, so no name is started"
SALA_NEVER_START_FILE="$HOME/no-such-file" run watch --check
has "$OUT" "names on that list are NOT being refused" && ok "watch --check reports the unreadable never-start list" || bad "watch never: rc=$RC — $OUT"
SALA_ONLY_START_FILE="$HOME/no-such-file" run watch --check
has "$OUT" "this machine starts no session until it can" && ok "watch --check reports the unreadable only-these list" || bad "watch only: rc=$RC — $OUT"

echo "== the queued spawn"
n0=$(ls "$SALA_STATE_DIR/ops"/*.op 2>/dev/null | wc -l)
never op spawn scratch-owned --project projects/demo --role none --from scratch-free --words "start it"; refused "op spawn refuses at queue time" "never-start list"
[ "$(ls "$SALA_STATE_DIR/ops"/*.op 2>/dev/null | wc -l)" = "$n0" ] && ok "...and nothing is queued" || bad "something was queued"

echo "== rename into"
never rename scratch-free scratch-owned; refused "rename into a listed name is refused" "never-start list"
exists scratch-free && ! exists scratch-owned && ok "...and the session keeps its name" || bad "renamed anyway"
SALA_RENAME_SYNC=1 never rename scratch-free scratch-owned; refused "the hand-rename follow (--sync) refuses it too" "never-start list"
only rename scratch-free scratch-other; refused "only-these: rename into an unlisted name is refused" "only-these-names list"
never rename scratch-free scratch-plain --dry-run
[ "$RC" = 0 ] && ok "a rename into an ordinary name passes" || bad "ordinary rename: rc=$RC — $OUT"

echo "== revive, wake, restore, adopt"
mk scratch-owned 2
pid=$(claude_pid_under "$(tmux display -p -t scratch-owned '#{pane_pid}')")
never revive --force --only scratch-owned; refused "revive --only refuses" "never-start list"
[ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && ok "...and its running claude is not stopped" || bad "the claude is gone"
never revive --force
has "$OUT" "left out: 1 " && ! has "$OUT" "scratch-owned" && kill -0 "$pid" 2>/dev/null && ok "a sweep leaves it out, one count line, and leaves it running" || bad "sweep: rc=$RC — $OUT"
never revive --force --dry-run
has "$OUT" "left out: 1 " && ! has "$OUT" "scratch-owned" && ok "...the dry run's plan says the same" || bad "dry sweep: rc=$RC — $OUT"
never adopt scratch-owned; refused "adopt refuses it" "never-start list"
gone scratch-taken 3
sessions_set scratch-taken project=projects/demo   # a project's row: a restart does not take it for a throwaway, so only the list refuses it
never restore scratch-taken --dry-run; refused "restore --dry-run refuses" "never-start list"
never restore scratch-taken; refused "restore refuses" "never-start list"
! exists scratch-taken && ok "...and no tmux session is made" || bad "a session was made"
never restore --missing; refused "restore --missing (the boot's path) refuses it" "never-start list"
never revive --only scratch-taken --cwd "$HOME/work"; refused "revive --cwd makes no session for it" "never-start list"
! exists scratch-taken && ok "...none" || bad "a session was made"
mkdir -p "$SALA_SLEEP_DIR"; printf '2026-01-01T00:00:00Z scratch-taken\n' > "$SALA_SLEEP_DIR/$(uuid 3)"
never wake scratch-taken --dry-run; refused "wake --dry-run refuses" "never-start list"
never wake scratch-taken; refused "wake refuses" "never-start list"
[ -f "$SALA_SLEEP_DIR/$(uuid 3)" ] && ! exists scratch-taken && ok "...it stays asleep and no session is made" || bad "woken"
gone scratch-plain 4
SALA_NEVER_START_FILE=$NEVER run restore scratch-plain --dry-run
[ "$RC" = 0 ] && ok "an ordinary name is still restored" || bad "ordinary restore: rc=$RC — $OUT"

echo "== a recycle leaves never-start names out: not counted, no notice, rows kept; a real failure is posted once"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="cat >> $POSTS"
tmux new-session -d -s scratch-busy -c "$HOME/work"; pane_wait_shell "$(tmux_win_t scratch-busy)" >/dev/null 2>&1   # no row: a real skip
sleeping_clear "$(uuid 3)"   # awake again: the listed row with no tmux session is then the roster compare's to pass over
rows=$(grep -c . "$SALA_SIDECAR")
recycle_sweep() {  # <set id> → the recycle's own sweep, run in the foreground, with the roster frozen as its driver freezes it
    : > "$POSTS"; ledger_freeze recycle $$ >/dev/null
    SALA_RECYCLE=1 SALA_SET="$1" SALA_NEVER_START_FILE=$NEVER run revive --force
    ledger_unfreeze test >/dev/null
}
n=$(tmux list-sessions -F x | grep -c x)   # counted before the sweep (its compare leaves scratch-plain, a throwaway, down)
recycle_sweep 1000-1
listed='scratch-owned|scratch-taken|never-start list'
! grep -qE "$listed" "$POSTS" && ok "no post names a listed session, pane or gone row" || bad "posts: $(<"$POSTS")"
has "$OUT" "left out: 1 " && ! grep -qE "$listed" <<< "$OUT" && ok "one count line, no line per name" || bad "plan: $OUT"
[ "$(grep -c '^⚠️' "$POSTS")" = 1 ] && [ "$(grep -c '• scratch-busy' "$POSTS")" = 1 ] && ok "the real failure is posted, once" || bad "posts: $(<"$POSTS")"
[ "$(set_val 1000-1 total)" = "$((n - 1))" ] && ok "the set counts $((n - 1)) of $n sessions" || bad "total=$(set_val 1000-1 total) of $n"
[ "$(grep -c . "$SALA_SIDECAR")" = "$rows" ] && ok "the rows are kept" || bad "rows: $(<"$SALA_SIDECAR")"
mkdir -p "$SALA_STATE_DIR/ops"; echo verb=recycle > "$SALA_STATE_DIR/ops/op-x.op"
SALA_OP_ID=op-x recycle_sweep 1001-1
[ "$(set_val 1001-1 closed)" = 1 ] && ! grep -q . "$POSTS" && ok "queued as an operation: the set posts nothing, the operation's post is the one" || bad "op posts: $(<"$POSTS")"
rm -f "$SALA_STATE_DIR/ops/op-x.op"; tmux kill-session -t =scratch-busy; unset SALA_NOTIFY_CMD

echo "== a move's receiving side"
SALA_OWNER_GATE=on SALA_MOVE_TRANSPORT=/bin/true never move-recv check scratch-owned <<< "uuid=$(uuid 9)"; refused "move-recv check answers no" "no 'scratch-owned' is on this machine's never-start list"

echo "== a never-start list written with commas, quotes, a BOM, CR endings or capitals still refuses"
L="$HOME/form-names"
form() {  # <label> <printf format of the file>
    printf "$2" > "$L"; SALA_NEVER_START_FILE=$L run spawn scratch-listed --dry-run; refused "$1" "is on this machine's never-start list"
}
form "commas" 'scratch-a,scratch-listed,scratch-b\n'
form "quotes" '"scratch-listed" '"'"'scratch-b'"'"'\n'
form "a byte order mark" '\357\273\277scratch-listed\n'
form "CR-only line endings" '# owned elsewhere\rscratch-a\rscratch-listed\r'
form "capitals" 'Scratch-Listed\n'
printf 'Scratch-Mine\n' > "$L"; SALA_ONLY_START_FILE=$L run spawn scratch-mine --dry-run; refused "only-these keeps capitals exact" "is not on this machine's only-these-names list"

echo "== a line the reader cannot understand"
printf 'scratch-listed\nscratch-a;scratch-b\n' > "$L"
SALA_NEVER_START_FILE=$L run spawn scratch-free2 --dry-run
[ "$RC" = 0 ] && has "$OUT" "not a list of names (line 2)" && ok "never-start: an ordinary start goes on and the line is reported" || bad "never bad line: rc=$RC — $OUT"
SALA_NEVER_START_FILE=$L run spawn scratch-listed --dry-run; refused "never-start: the names it could read are still refused" "is on this machine's never-start list"
SALA_NEVER_START_FILE=$L run watch --check
has "$OUT" "not a list of names (line 2)" && ok "watch --check reports the line" || bad "watch bad line: rc=$RC — $OUT"
printf 'scratch-mine\nscratch-a;scratch-b\n' > "$L"
SALA_ONLY_START_FILE=$L run spawn scratch-mine --dry-run; refused "only-these: anything not understood starts nothing" "no name is started"
printf 's\0c\0\n' > "$L"; SALA_ONLY_START_FILE=$L run spawn scratch-mine --dry-run; refused "only-these: a two-byte encoded file starts nothing" "no name is started"

echo "== a relative list path is beside the config file, whatever the current directory"
mkdir -p "$HOME/cfg" "$HOME/elsewhere"; : > "$HOME/cfg/config"; printf 'scratch-listed\n' > "$HOME/cfg/rel-names"; : > "$HOME/elsewhere/rel-names"
cd "$HOME/elsewhere" || exit 1
SALA_CONFIG="$HOME/cfg/config" SALA_NEVER_START_FILE=rel-names run spawn scratch-listed --dry-run; refused "the list beside the config file is the one read" "is on this machine's never-start list"
cd "$HOME" || exit 1

echo "== a list that changes while a spawn is under way"
mkdir -p "$HOME/shim"; printf 'scratch-other\n' > "$L"
cat > "$HOME/shim/python3" <<EOF
#!/bin/bash
case "\$*" in *sessions.py*" prepare "*) echo scratch-raced >> "$L" ;; esac
exec $(command -v python3) "\$@"
EOF
chmod +x "$HOME/shim/python3"
PATH="$HOME/shim:$PATH" SALA_NEVER_START_FILE=$L run spawn scratch-raced
grep -qx scratch-raced "$L" && ok "(the list took the name after the first check)" || bad "the list was not changed: $OUT"
refused "spawn asks again right before the pane" "is on this machine's never-start list"
! exists scratch-raced && ok "...and no tmux session is made" || bad "a session was made"
rm -f "$HOME/shim/python3"

echo "== a list that changes while a rename waits for a busy pane"
printf 'scratch-other\n' > "$L"; mk scratch-busy 7
pid=$(claude_pid_under "$(tmux display -p -t scratch-busy '#{pane_pid}')"); REG="$SALA_REG_DIR/$pid.json"
sed -i 's/"status":"idle"/"status":"busy"/' "$REG"
cat > "$HOME/shim/sleep" <<EOF
#!/bin/bash
if [ "\$1" = 7 ]; then echo scratch-late >> "$L"; sed -i 's/"status":"busy"/"status":"idle"/' "$REG"; exec $(command -v sleep) 0.2; fi
# the fake claude takes no /rename, so its row gets the name in the wait that follows the typing
if [ "\$1" = 2 ] && grep -qx scratch-late "$L"; then sed -i 's/"name":"scratch-busy"/"name":"scratch-late"/' "$REG"; fi
exec $(command -v sleep) "\$@"
EOF
chmod +x "$HOME/shim/sleep"
PATH="$HOME/shim:$PATH" SALA_RENAME_RETRY_EVERY=7 SALA_NEVER_START_FILE=$L run rename scratch-busy scratch-late --retry-worker
grep -qx scratch-late "$L" && ok "(the list took the name during the wait)" || bad "the worker did not wait: $OUT"
exists scratch-busy && ! exists scratch-late && ok "the worker asks again: the session keeps its name" || bad "renamed: rc=$RC — $OUT"
rm -f "$HOME/shim/sleep"

echo "== a session renamed by hand into a listed name comes back under its own name"
printf 'scratch-owned\n' > "$L"
byhand() {  # <session> <uuid n> → a pane whose conversation's stored title is the listed name, as after a hand /rename
    tmux new-session -d -s "$1" -c "$HOME/work" -e FAKE_SESSION_ID="$(uuid "$2")" -e FAKE_NAME="$1" -e FAKE_RESUME_TITLE=scratch-owned
    ledger_write add "$1" "$(uuid "$2")" "$1" "$HOME/work" >/dev/null 2>&1
}
named_after() {  # <session> → the name its running claude registers
    local p; p=$(claude_pid_under "$(tmux display -p -t "$1" '#{pane_pid}')"); [ -n "$p" ] && registry_field "$p" name
}
byhand scratch-hand 8
tmux send-keys -t scratch-hand 'claude' Enter; fake_up scratch-hand >/dev/null || bad "scratch-hand did not come up"
hpid=$(claude_pid_under "$(tmux display -p -t scratch-hand '#{pane_pid}')")   # the fake claude takes no /rename: the row a hand rename leaves is written
sed -i 's/"name":"scratch-hand",/"name":"scratch-owned","nameSource":"user",/' "$SALA_REG_DIR/$hpid.json"
[ "$(registry_field "$hpid" name)" = scratch-owned ] && [ "$(registry_field "$hpid" nameSource)" = user ] && ok "(it carries the listed name, set by hand)" || bad "the hand rename was not set up"
SALA_NEVER_START_FILE=$L run revive --force --only scratch-hand
[ "$(named_after scratch-hand)" = scratch-hand ] && ok "a running one is relaunched under the session's name" || bad "revive: claude is named '$(named_after scratch-hand)' — $OUT"
byhand Scratch_Shell 9   # at a shell, and a name with a capital and '_'
pane_wait_shell "$(tmux_win_t Scratch_Shell)" >/dev/null 2>&1
SALA_NEVER_START_FILE=$L run revive --only Scratch_Shell
[ "$(named_after Scratch_Shell)" = Scratch_Shell ] && ok "one at a shell is resumed under the session's name" || bad "shell: claude is named '$(named_after Scratch_Shell)' — $OUT"

echo "== listing another machine's name by hand (contrib/member/never-start.sh)"
mkdir -p "$HOME/list-cfg"; printf 'SALA_NEVER_START_FILE=never-start\n' > "$HOME/list-cfg/config"; : > "$HOME/list-cfg/unset"
LIST="$HOME/list-cfg/never-start"
listing() { OUT=$(SALA_CONFIG="$HOME/list-cfg/config" bash "$ROOT/contrib/member/never-start.sh" "$@" 2>&1); RC=$?; }
starts() { SALA_NEVER_START_FILE=$LIST run spawn "$1" --dry-run; }
listing add scratch-first   # no list file yet
[ "$RC" = 0 ] && [ "$(cat "$LIST" 2>/dev/null)" = scratch-first ] && ok "the first add makes the list" || bad "first add, no list file: rc=$RC — $OUT"
printf '# kept\nscratch-older' > "$LIST"
listing add scratch-vm1
[ "$RC" = 0 ] && grep -qxF scratch-vm1 "$LIST" && grep -qxF scratch-older "$LIST" && ok "add lists the name, one per line" || bad "add: rc=$RC — $OUT"
starts scratch-vm1; refused "...and this machine no longer starts it" "never-start list"
listing add scratch-vm1
[ "$RC" = 0 ] && [ "$(grep -cxF scratch-vm1 "$LIST")" = 1 ] && ok "a second add writes nothing more" || bad "add twice: rc=$RC — $OUT"
listing remove scratch-vm1
[ "$RC" = 0 ] && [ "$(cat "$LIST")" = "$(printf '# kept\nscratch-older')" ] && ok "remove takes that line only" || bad "remove: rc=$RC — $OUT"
starts scratch-vm1
[ "$RC" = 0 ] && ok "...and the name starts here again" || bad "after remove: rc=$RC — $OUT"
listing add Scratch-Free; refused "a name a session here holds (any capitals) is not listed" "is held on this machine"
listing add scratch-plain; refused "a name the pane map still holds is not listed" "is held on this machine"
! grep -qiE 'scratch-(free|plain)' "$LIST" && ok "...the list is unchanged" || bad "a held name was listed"
for bad_name in 'a b' 'x;y' '' '../x'; do listing add "$bad_name"; [ "$RC" != 0 ] || bad "name '$bad_name' was taken"; done
ok "only a session name is taken"
printf 'scratch-vm2 scratch-vm3\n' > "$LIST"
listing remove scratch-vm2; refused "a name on a shared line is left for a hand edit" "by hand"
OUT=$(SALA_CONFIG="$HOME/list-cfg/unset" bash "$ROOT/contrib/member/never-start.sh" add scratch-vm1 2>&1); RC=$?
refused "no list set: nothing to write to, said" "SALA_NEVER_START_FILE is not set"
# the list is edited byte for byte: a damaged line elsewhere in it never costs another line
printf 'kept-a\0x\nscratch-vm1\nkept-b\n' > "$LIST"; printf 'kept-a\0x\nkept-b\n' > "$HOME/list.want"
listing remove scratch-vm1
[ "$RC" = 0 ] && cmp -s "$LIST" "$HOME/list.want" && ok "remove keeps a line holding a NUL byte" || bad "NUL: rc=$RC — $OUT / $(od -c "$LIST")"
printf 'kept-\377\nscratch-vm1\nkept-b\n' > "$LIST"; printf 'kept-\377\nkept-b\n' > "$HOME/list.want"
LC_ALL=C.UTF-8 listing remove scratch-vm1
[ "$RC" = 0 ] && cmp -s "$LIST" "$HOME/list.want" && ok "remove keeps a line that is not UTF-8" || bad "UTF-8: rc=$RC — $OUT / $(od -c "$LIST")"
printf 'kept-b\n' > "$LIST"
listing add -n
[ "$RC" != 0 ] && [ "$(cat "$LIST")" = kept-b ] && ok "a name that reads as an option is refused, nothing written" || bad "add -n: rc=$RC — $OUT / $(od -c "$LIST")"
# add and remove share one lock, and remove swaps a finished file in
printf 'scratch-vm1\nkept-b\n' > "$LIST"; chmod 640 "$LIST"
for verb in "remove scratch-vm1" "add scratch-vm9"; do
    before=$(cat "$LIST"); exec 7>>"$LIST.lock"; flock 7
    SALA_CONFIG="$HOME/list-cfg/config" bash "$ROOT/contrib/member/never-start.sh" $verb >/dev/null 2>&1 7>&- & bg=$!
    sleep 2
    [ "$(cat "$LIST")" = "$before" ] && kill -0 "$bg" 2>/dev/null && ok "$verb waits while the list's lock is held" || bad "$verb did not wait: $(cat "$LIST")"
    exec 7>&-; wait "$bg" || bad "$verb after the lock: rc=$?"
done
[ "$(cat "$LIST")" = "$(printf 'kept-b\nscratch-vm9')" ] && ok "...and both edits are there afterwards" || bad "after the lock: $(cat "$LIST")"
ino=$(ls -i "$LIST" | awk '{print $1}')
listing remove scratch-vm9
[ "$RC" = 0 ] && [ "$(ls -i "$LIST" | awk '{print $1}')" != "$ino" ] && [ "$(ls -l "$LIST" | cut -c1-10)" = -rw-r----- ] && ! compgen -G "$LIST.??????" >/dev/null \
    && ok "remove renames a new file over the list, mode kept, no temp file left" || bad "rename: rc=$RC — $(ls -li "$HOME/list-cfg")"
# add fails closed: what holds a name here must be readable, not assumed empty
printf 'kept-b\n' > "$LIST"
OUT=$(tmux() { echo "error connecting to /tmp/x (Permission denied)" >&2; return 1; }; export -f tmux; SALA_CONFIG="$HOME/list-cfg/config" bash "$ROOT/contrib/member/never-start.sh" add scratch-vm4 2>&1); RC=$?
[ "$RC" != 0 ] && has "$OUT" "tmux cannot be read" && [ "$(cat "$LIST")" = kept-b ] && ok "tmux unreadable: nothing listed" || bad "tmux unreadable: rc=$RC — $OUT"
printf 'other-row\tu\tother-row\t/tmp\n' > "$HOME/list.map"; chmod 000 "$HOME/list.map"
SALA_SIDECAR="$HOME/list.map" listing add scratch-vm4
[ "$RC" != 0 ] && has "$OUT" "pane map" && [ "$(cat "$LIST")" = kept-b ] && ok "pane map unreadable: nothing listed" || bad "pane map unreadable: rc=$RC — $OUT"
OUT=$(tmux() { echo "no server running on /tmp/x" >&2; return 1; }; export -f tmux; SALA_CONFIG="$HOME/list-cfg/config" bash "$ROOT/contrib/member/never-start.sh" add scratch-vm4 2>&1); RC=$?
[ "$RC" = 0 ] && grep -qxF scratch-vm4 "$LIST" && ok "no tmux server at all holds no name: listed" || bad "no server: rc=$RC — $OUT"

[ "$fail" = 0 ] && echo "nameown: all ok" || echo "nameown: FAILURES"
exit "$fail"
