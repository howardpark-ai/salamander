#!/usr/bin/env bash
# A throwaway is retired with no words, by whoever may (the session that started a throwaway may end it with no words, and retiring a
# throwaway must never need the owner; lib/op.sh op_own_retire_ok and
# op_own_target_ok, lib/spawn.sh and common.sh A THROWAWAY'S SPAWNER, docs/session-registry.md). Checked here, with the compiled fake claude on a
# private tmux socket and an isolated HOME (no real session, pane or unit is touched, and nothing is queued on the live queue: SALA_OP_QUEUE=off,
# the state folder is under the temporary HOME):
#   - a bare `sala spawn` from a Claude session's pane records that session as the row's spawned_by; the same spawn from a plain shell
#     records none;
#   - `op retire NAME --from YOU` with no --words is queued when NAME is a throwaway (a live row, no project, no role, not a side session, on no
#     project's agents map, not YOU) and YOU may end it: its spawner; or any session when it has no live spawner (none on the row, or the spawner's session is gone) and a throwaway's name
#     (scratch-*, *-check-*, *-test-*, *-probe-*); the marker says which rule (an empty words, a `nowords=` note) and `op --list` shows the note,
#     not an empty quote;
#   - (a review finding; the bypass flags are --busy, --skip-writeup, --self and --leave-items since Sun Nov 1st 2026, with --id and the old --force refused too) the bypass flags and --keep-web are never taken with no words (queue time, flag before or after the name, and the runner on
#     a marker edited by hand); the agents-map check FAILS CLOSED for the any-session door: a stale, missing or unreadable project
#     record is a refusal (no page reader is asked: a pages.py stub here is a tripwire that must never run), while the spawner door still
#     queues; a pane with no row id anywhere passes only under a throwaway's name
#     with a fresh "unlisted" answer, whichever door let the caller in (a victim with no id renamed onto a dead row's name is refused);
#   - every other case keeps the refusal, and the refusal says when no words are allowed and why this one is not: a throwaway whose spawner is
#     live; a project agent (also with a throwaway name and no spawner); a side session; a name on the project record's agents map; the
#     asking session itself; a row with no spawner or a dead one and a name that is not a throwaway's; a name that is not the row's own (its id);
#     a name with no row; another verb with no words;
#   - the caller is placed by PROCESS ANCESTRY (a pane process in tmux list-panes -a, a claude on the way up), never by TMUX_PANE or --from:
#     calls run as children of a driver pane process (`callin`) that is a copy of bash under the fake install folder, run through a symlink named claude (a real install's exe, comm claude); a plain shell, an orphaned (double-forked)
#     call, a person's pane with no claude above the call, and a claude child with TMUX_PANE set to another pane are all refused, and a
#     spawn from those records no spawner (or the pane's own);
#   - the target is bound to the row by its process (SALA_SESSION_ID = the row id): a victim renamed to a dead throwaway's name (with or without a
#     spawner on its row) is refused; a pane from before ids (no process carries one, a Claude Code process among them) is bound by its name, one
#     with no Claude in it is refused; with no tmux session of that name left the retire is queued;
#   - a process that only wears the name claude (a symlink to bash, a bash copy outside the account's install folder) is no caller; every
#     process in every pane of the target must carry the row's id (a child or a second window without it refuses);
#   - the runner judges a no-words retire again (marker ownrow=): a session replaced after queueing, a changed or deleted ownrow goes stuck
#     with nothing ended and, even with SALA_OP_STUCK=on, no claude -p helper started (it could run salamander retire unchecked); a child that
#     exited mid-read is skipped; the untouched one is retired;
#   - the owner's words still queue any retire as before.
# The throwaway tag and the reason door (revive, restore) are tests/retire-own-doors.sh.
# Usage: bash tests/retire-own.sh   (exit 0 = pass; ~5 min on a quiet box)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SESSION_ID SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT \
      SALA_RELAUNCH_KIND SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_REBOOT SALA_OP_STUCK SALA_REBOOT_HOOKS SALA_NO_RELAUNCH \
      SALA_STACKSHOT_DIR SALA_AGENT_CHECK_SCRIPT SALA_PROJECT_RECORD
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, fake_up, tmux_socket_rm, as_op_unit
. "$ROOT/tests/fixtures/retire-own-harness.sh"

echo "== spawn records the spawning Claude session on a bare throwaway's row, and only then"
out=$(spawn sala-test-own1 "$(uuid 11)" "$PO"); rc=$?
[ "$rc" = 0 ] && [ "$(rowq sala-test-own1 spawned_by)" = sala-test-owner ] && ok "spawned from owner's pane: spawned_by = sala-test-owner" || bad "own1: rc=$rc spawned_by='$(rowq sala-test-own1 spawned_by)' $out"
out=$(spawn sala-test-own2 "$(uuid 12)" "$PO"); [ $? = 0 ] && [ "$(rowq sala-test-own2 spawned_by)" = sala-test-owner ] && ok "a second one from owner: the same" || bad "own2: '$(rowq sala-test-own2 spawned_by)' $out"
out=$(spawn sala-test-theirs "$(uuid 13)" "$PX"); [ $? = 0 ] && [ "$(rowq sala-test-theirs spawned_by)" = sala-test-other ] && ok "spawned from other's pane: spawned_by = sala-test-other" || bad "theirs: '$(rowq sala-test-theirs spawned_by)' $out"
out=$(spawn sala-test-nospawn "$(uuid 14)"); [ $? = 0 ] && [ "$(rowq sala-test-nospawn spawned_by)" = "" ] && [ "$(rowq sala-test-nospawn id)" != "<none>" ] && ok "spawned from a plain shell: a live row with no spawned_by" || bad "nospawn: '$(rowq sala-test-nospawn spawned_by)' $out"
out=$(spawn sala-plain-nospawn "$(uuid 18)"); [ $? = 0 ] && [ "$(rowq sala-plain-nospawn spawned_by)" = "" ] && ok "the same under a name that is no throwaway's (sala-plain-nospawn)" || bad "plain-nospawn: '$(rowq sala-plain-nospawn spawned_by)' $out"
[ "$(rowq sala-test-owner spawned_by)" = "" ] && ok "owner and other, started from a shell, have none either" || bad "owner: '$(rowq sala-test-owner spawned_by)'"
# the other kinds of row: started by owner like any throwaway, then given what the real spawns set
out=$(spawn sala-test-proj "$(uuid 15)" "$PO"); out2=$(spawn sala-test-sidey "$(uuid 16)" "$PO"); out3=$(spawn sala-test-mast "$(uuid 17)" "$PO")
sessions_set sala-test-proj project=projects/test role=back
sessions_set sala-test-sidey side=1
[ "$(rowq sala-test-proj spawned_by)" = sala-test-owner ] && [ "$(rowq sala-test-sidey spawned_by)" = sala-test-owner ] && [ "$(rowq sala-test-mast spawned_by)" = sala-test-owner ] && [ "$(rowq sala-test-proj project)" = projects/test ] && [ "$(rowq sala-test-sidey side)" = 1 ] \
    && ok "three more of owner's, made into a project agent and a side session by setting their fields (the third is an ordinary throwaway)" || bad "rows: spawned_by $(rowq sala-test-proj spawned_by) $(rowq sala-test-sidey spawned_by) $(rowq sala-test-mast spawned_by) / proj=$(rowq sala-test-proj project) side=$(rowq sala-test-sidey side)"
sessions_set sala-test-owner spawned_by=sala-test-owner   # an odd row: owner marked as its own spawner

echo "== own throwaway: queued with no words, the marker says so"
enq_as "$PO" retire sala-test-own1 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && ok "queued (exit 0): $(head -1 <<< "$OUT")" || bad "own: rc=$RC — $OUT"
if [ -n "$ID" ]; then
    [ "$(mval "$ID" verb)" = retire ] && [ "$(mval "$ID" arg)" = sala-test-own1 ] && [ "$(mval "$ID" from)" = sala-test-owner ] && [ -z "$(mval "$ID" words)" ] && [ "$(mval "$ID" nowords)" = "$NOWORDS" ] && [ "$(mval "$ID" state)" = queued ] \
        && ok "the marker: retire sala-test-own1, from sala-test-owner, words empty, nowords='$NOWORDS'" || bad "marker: $(<"$OPS/$ID.op")"
    has "$OUT" "$NOWORDS" && ok "the queued line carries the note" || bad "queued line: $OUT"
    LIST=$("$SALA" op --list 2>&1)
    has "$LIST" "$NOWORDS" && ! has "$LIST" '""' && ok "op --list shows the note, not an empty quote" || bad "op --list: $LIST"
fi
dropall
enq_as "$PO" retire sala-test-own1 --from sala-test-owner --words "   "
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NOWORDS" ] && ok "blank words are no words: the same rule" || bad "blank words: rc=$RC — $OUT"
dropall

echo "== every other case keeps the refusal (nothing queued; the message says when no words are allowed, and why not here)"
refuse "another live session's throwaway" "was started by 'sala-test-other', who is still live" "$PO" retire sala-test-theirs --from sala-test-owner
refuse "the other asker, for owner's throwaway (owner is live)" "was started by 'sala-test-owner', who is still live" "$PX" retire sala-test-own2 --from sala-test-other
refuse "a project agent (even one the asker started)" "is a project agent, not a throwaway" "$PO" retire sala-test-proj --from sala-test-owner
refuse "a side session (even one the asker started)" "is a side session" "$PO" retire sala-test-sidey --from sala-test-owner
refuse "a row with no spawned_by under a name that is no throwaway's" "has no spawner on its registry row and its name is not a throwaway's" "$PO" retire sala-plain-nospawn --from sala-test-owner
refuse "the asking session itself (its row names itself)" "is the asking session itself" "$PO" retire sala-test-owner --from sala-test-owner
refuse "a name with no row" "has no live registry row under that exact name" "$PO" retire sala-test-ghost --from sala-test-owner
refuse "the row's id in place of its name" "is not the registry row's own name" "$PO" retire "$(rowq sala-test-own2 id)" --from sala-test-owner
SALA_MASTER=sala-test-mast enq_as "$PO" retire sala-test-mast --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NOWORDS" ] && ok "a SALA_MASTER line left in the config naming it changes nothing: owner's throwaway, queued by its spawner (note '$NOWORDS')" || { bad "retire of the name a leftover line holds: rc=$RC — $OUT"; }
dropall
enq_as "$PO" rename sala-test-own2 sala-test-renamed --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "no --words" && ! has "$OUT" "refused here: " && ok "another verb on owner's own throwaway (rename): still needs words" || { bad "rename: rc=$RC — $OUT"; dropall; }
enq_as "$PO" retire sala-test-own2 sala-test-own1 --from sala-test-owner   # two names: not the retire shape
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && ok "a retire of two names is refused by the shape" || { bad "two names: rc=$RC — $OUT"; dropall; }

echo "== Rowan's words still queue any retire as before"
enq_as "$PO" retire sala-test-theirs --from sala-test-owner --words "retire theirs"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" words)" = "retire theirs" ] && [ -z "$(mval "$ID" nowords)" ] && ok "another session's throwaway, with words: queued, words kept, no nowords note" || bad "words: rc=$RC — $OUT"
dropall

echo "== the caller is placed by process ancestry, never by TMUX_PANE or --from (a review finding)"
OUT=$("$SALA" op retire sala-test-own1 --from sala-test-owner 2>&1); RC=$?
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && has "$OUT" "refused here: " && ok "a plain shell with no words: refused (a human there passes --words)" || { bad "plain shell: rc=$RC queued=$(queued) — $OUT"; dropall; }
OUT=$(TMUX_PANE="$PANE_O" "$SALA" op retire sala-test-own1 --from sala-test-owner 2>&1); RC=$?
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a plain shell with TMUX_PANE set to owner's pane and --from owner: refused" || { bad "plain shell, spoofed pane: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-other env TMUX_PANE="$PANE_O" "$SALA" op retire sala-test-own1 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "this call runs in session 'sala-test-other'" && ok "a claude child in other's pane with TMUX_PANE = owner's pane, --from owner: refused (placed in other, not owner)" || { bad "spoofed pane: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-other env TMUX_PANE="$PANE_O" "$SALA" op retire sala-test-own1 --from sala-test-other
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "was started by 'sala-test-owner', who is still live" && ok "the same call as --from other: it is other's own name now, and owner (live) still owns its throwaway" || { bad "spoofed pane as other: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-human env TMUX_PANE="$PANE_O" "$SALA" op retire sala-test-own1 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a person's shell in a pane (no claude above the call), TMUX_PANE spoofed: refused" || { bad "human pane: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-owner env -u TMUX_PANE "$SALA" op retire sala-test-own1 --from sala-test-owner
[ "$RC" = 0 ] && [ "$(queued)" = 1 ] && ok "a claude child in owner's pane with no TMUX_PANE at all: queued (the pane is found by ancestry)" || { bad "no TMUX_PANE in a real pane: rc=$RC queued=$(queued) — $OUT"; }
dropall
rm -f "$HOME/orph.out"
callin sala-test-owner bash -c '( ( while kill -0 $$ 2>/dev/null; do sleep 0.05; done; "$1" op retire sala-test-own1 --from sala-test-owner > "$2" 2>&1; echo "rc=$?" >> "$2" ) & )' _ "$SALA" "$HOME/orph.out"
waitfor "grep -q '^rc=' '$HOME/orph.out' 2>/dev/null" 60 || bad "the orphaned call did not end"
OUT=$(<"$HOME/orph.out")
has "$OUT" "rc=1" && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "an orphaned call (double fork, adopted by init) from owner's pane, --from owner: refused" || { bad "orphan: $OUT"; dropall; }
tmux set-environment -g FAKE_SESSION_ID "$(uuid 31)"; tmux set-environment -g FAKE_NAME sala-test-spoofed
callin sala-test-other env TMUX_PANE="$PANE_O" "$SALA" spawn sala-test-spoofed --cwd "$HOME/work"
[ "$RC" = 0 ] && [ "$(rowq sala-test-spoofed spawned_by)" = sala-test-other ] && ok "spawn from other's pane with TMUX_PANE = owner's: spawned_by is other (the pane's process), not owner" || bad "spoofed spawn: rc=$RC spawned_by='$(rowq sala-test-spoofed spawned_by)' $OUT"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 32)"; tmux set-environment -g FAKE_NAME sala-test-byhuman
callin sala-test-human env TMUX_PANE="$PANE_O" "$SALA" spawn sala-test-byhuman --cwd "$HOME/work"
[ "$RC" = 0 ] && [ "$(rowq sala-test-byhuman spawned_by)" = "" ] && [ "$(rowq sala-test-byhuman id)" != "<none>" ] && ok "spawn from a person's pane (no claude), TMUX_PANE spoofed: no spawned_by" || bad "human spawn: rc=$RC spawned_by='$(rowq sala-test-byhuman spawned_by)' $OUT"
[ "$(rowq sala-test-byhuman throwaway)" = 1 ] && [ "$(rowq sala-test-spoofed throwaway)" = 1 ] && ok "the raw spawns of the ancestry cases (a person's pane, a Claude pane) carry it" || bad "raw spawns: byhuman='$(rowq sala-test-byhuman throwaway)' spoofed='$(rowq sala-test-spoofed throwaway)'"

echo "== a session renamed to a dead throwaway's name is not that throwaway (a review finding)"
out=$(spawn sala-test-own3 "$(uuid 21)" "$PO"); [ $? = 0 ] && [ "$(rowq sala-test-own3 spawned_by)" = sala-test-owner ] && ok "owner's third throwaway, row live and spawned_by owner" || bad "own3: '$(rowq sala-test-own3 spawned_by)' $out"
OWN3_ID=$(rowq sala-test-own3 id)
tmux kill-session -t =sala-test-own3   # it dies; its row stays live
out=$(spawn sala-test-victim "$(uuid 22)"); [ $? = 0 ] && [ -n "$OWN3_ID" ] && [ "$(rowq sala-test-victim id)" != "$OWN3_ID" ] && ok "a victim session of its own (its pane carries its own row id)" || bad "victim: $out"
tmux rename-session -t =sala-test-victim sala-test-own3
enq_as "$PO" retire sala-test-own3 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "is not the throwaway on that registry row" && ok "the victim renamed to the dead throwaway's name: refused, nothing queued" || { bad "renamed victim: rc=$RC queued=$(queued) — $OUT"; dropall; }
tmux kill-session -t =sala-test-own3
tmux new-session -d -s sala-test-own3 "sleep 300"   # a session of that name that sala never spawned: no SALA_SESSION_ID
enq_as "$PO" retire sala-test-own3 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "carries no row id on any process" && ok "a session of that name with no row id and no Claude in it: refused" || { bad "id-less session: rc=$RC queued=$(queued) — $OUT"; dropall; }
tmux kill-session -t =sala-test-own3
enq_as "$PO" retire sala-test-own3 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "sala forget-row sala-test-own3" && ok "with no tmux session of that name left: retire is refused at the plan and names forget-row (the row is forget-row's job now)" || { bad "dead throwaway: rc=$RC queued=$(queued) — $OUT"; dropall; }
dropall

echo "== a process that merely wears the name claude is not a Claude session (a review finding: comm alone was enough)"
# Session A places a window into session B's tmux whose process is a symlink to bash named claude (comm claude, exe /bin/bash), and has it run
# `sala op retire <B's throwaway> --from B` with no words. Before: placed as B and queued. Now: the exe must be a Claude install's, so refused.
evil_try() {  # <label> <exe> → OUT of `sala op retire … --from owner` run by that exe as the pane process of a window in owner's session
    local label=$1 exe=$2
    rm -f "$HOME/evil.out"
    cat > "$HOME/evil-cmd.sh" <<EOF
"$SALA" op retire sala-test-own1 --from sala-test-owner > "$HOME/evil.out" 2>&1
echo "rc=\$?" >> "$HOME/evil.out"
EOF
    tmux new-window -d -t =sala-test-owner: "$exe $HOME/evil-cmd.sh"
    waitfor "grep -q '^rc=' '$HOME/evil.out' 2>/dev/null" 60 || bad "$label: the call did not end"
    OUT=$(<"$HOME/evil.out")
}
evil_try "symlink to bash" "$HOME/evil/claude"
has "$OUT" "rc=1" && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a symlink to bash named claude, run as a window of owner's session: refused (comm claude, exe /bin/bash)" || { bad "evil claude: $OUT"; dropall; }
mkdir -p "$HOME/evil2/claude/versions"; cp "$(command -v bash)" "$HOME/evil2/claude/versions/9.9.9"; mkdir -p "$HOME/evil2/bin"; ln -sf "$HOME/evil2/claude/versions/9.9.9" "$HOME/evil2/bin/claude"
evil_try "bash in a folder named like an install" "$HOME/evil2/bin/claude"
has "$OUT" "rc=1" && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a bash copy under .../claude/versions/ that is not this account's install: refused" || { bad "evil versions copy: $OUT"; dropall; }
callin sala-test-owner "$SALA" op retire sala-test-own1 --from sala-test-owner
[ "$RC" = 0 ] && [ "$(queued)" = 1 ] && ok "the same call from owner's real claude driver (exe under the install folder): queued" || bad "control: rc=$RC queued=$(queued) — $OUT"
dropall

echo "== the target is bound by every process in its panes, not one (a review finding)"
out=$(spawn sala-test-own4 "$(uuid 41)" "$PO"); [ $? = 0 ] && [ -n "$(rowq sala-test-own4 id)" ] && ok "owner's fourth throwaway" || bad "own4: $out"
W=$(tmux new-window -d -P -F '#{window_id}' -t =sala-test-own4: "bash -c 'env -u SALA_SESSION_ID sleep 3141; true'")
waitfor "pgrep -f 'sleep [3]141' >/dev/null" 30 || bad "the child without the id did not start"
enq_as "$PO" retire sala-test-own4 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "is not the throwaway on that registry row" && ok "a pane's child without the row id (the pane process has it): refused" || { bad "child without id: rc=$RC queued=$(queued) — $OUT"; dropall; }
tmux kill-window -t "$W"; waitfor "! pgrep -f 'sleep [3]141' >/dev/null" 30
W=$(tmux new-window -d -P -F '#{window_id}' -t =sala-test-own4: "env -u SALA_SESSION_ID sleep 3142")
waitfor "pgrep -f 'sleep [3]142' >/dev/null" 30 || bad "the second window did not start"
enq_as "$PO" retire sala-test-own4 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "is not the throwaway on that registry row" && ok "another window of the session whose pane process lacks the id: refused" || { bad "window without id: rc=$RC queued=$(queued) — $OUT"; dropall; }
tmux kill-window -t "$W"; waitfor "! pgrep -f 'sleep [3]142' >/dev/null" 30
enq_as "$PO" retire sala-test-own4 --from sala-test-owner
[ "$RC" = 0 ] && [ "$(queued)" = 1 ] && ok "with those windows gone: queued" || bad "own4 clean: rc=$RC queued=$(queued) — $OUT"
dropall

echo "== the runner judges the retire again before it ends anything (a review finding)"
out=$(spawn sala-test-own5 "$(uuid 51)" "$PO"); R5=$(rowq sala-test-own5 id)
enq_as "$PO" retire sala-test-own5 --from sala-test-owner; ID5=$ID
[ "$RC" = 0 ] && [ -n "$ID5" ] && [ "$(mval "$ID5" ownrow)" = "$R5" ] && [ -n "$R5" ] && ok "the marker carries the row id it was queued for (ownrow=$R5)" || bad "ownrow: rc=$RC id=$ID5 marker: $(cat "$OPS/$ID5.op" 2>/dev/null)"
tmux kill-session -t =sala-test-own5; waitfor "! tmux has-session -t =sala-test-own5 2>/dev/null" 20
tmux new-session -d -s sala-test-own5 "sleep 300"   # another session under that name, started by nobody: no row id
rc=$(runop "$ID5")
[ "$(dval "$ID5" state)" = stuck ] && has "$(dval "$ID5" result)" "carries no row id on any process" && has "$(dval "$ID5" result)" "nothing was ended" && ok "queued, then the session replaced: the run goes stuck with the reason (rc=$rc)" || bad "run after replace: rc=$rc marker: $(cat "$OPS/done/$ID5.op" "$OPS/$ID5.op" 2>/dev/null | tail -8)"
tmux has-session -t =sala-test-own5 2>/dev/null && [ "$(rowq sala-test-own5 id)" = "$R5" ] && ok "nothing was killed: the replacing session is alive and the row still stands" || bad "own5 after the stuck run: session $(tmux has-session -t =sala-test-own5 2>&1) row '$(rowq sala-test-own5 id)'"
! grep -q "salamander retire" "$HOME/run.out" && ok "the runner never started the retire" || bad "the retire started: $(<"$HOME/run.out")"
tmux kill-session -t =sala-test-own5
out=$(spawn sala-test-own6 "$(uuid 61)" "$PO"); R6=$(rowq sala-test-own6 id)
enq_as "$PO" retire sala-test-own6 --from sala-test-owner; ID6=$ID
sed -i 's/^ownrow=.*/ownrow=not-the-row/' "$OPS/$ID6.op"
rc=$(runop "$ID6")
[ "$(dval "$ID6" state)" = stuck ] && has "$(dval "$ID6" result)" "now is not the one the operation was queued for" && tmux has-session -t =sala-test-own6 2>/dev/null && ok "the row under the name is not the one stored in the marker: stuck, nothing killed" || bad "row mismatch: rc=$rc marker: $(cat "$OPS/done/$ID6.op" "$OPS/$ID6.op" 2>/dev/null | tail -8)"
out=$(spawn sala-test-own7 "$(uuid 71)" "$PO")
enq_as "$PO" retire sala-test-own7 --from sala-test-owner; ID7=$ID
sed -i '/^ownrow=/d' "$OPS/$ID7.op"
rc=$(runop "$ID7")
[ "$(dval "$ID7" state)" = stuck ] && has "$(dval "$ID7" result)" "not a throwaway retire that still passes its checks with its row id" && tmux has-session -t =sala-test-own7 2>/dev/null && ok "a no-words marker without its row id: stuck, nothing killed" || bad "no ownrow: rc=$rc marker: $(cat "$OPS/done/$ID7.op" "$OPS/$ID7.op" 2>/dev/null | tail -8)"
out=$(spawn sala-test-own8 "$(uuid 81)" "$PO")
enq_as "$PO" retire sala-test-own8 --from sala-test-owner; ID8=$ID
rc=$(runop "$ID8")
[ "$(dval "$ID8" state)" = done ] && ! tmux has-session -t =sala-test-own8 2>/dev/null && ok "control: the untouched throwaway is retired by the run (state done, session gone)" || bad "control run: rc=$rc session $(tmux has-session -t =sala-test-own8 2>&1) marker: $(cat "$OPS/done/$ID8.op" "$OPS/$ID8.op" 2>/dev/null | tail -8) log: $(tail -5 "$HOME/run.out")"
dropall

echo "== a failed re-check never starts the claude -p helper, and a child that exits mid-read does not refuse (the High finding of round 3)"
out=$(spawn sala-test-own9 "$(uuid 91)" "$PO"); R9=$(rowq sala-test-own9 id)
enq_as "$PO" retire sala-test-own9 --from sala-test-owner; ID9=$ID
sed -i 's/^ownrow=.*/ownrow=not-the-row/' "$OPS/$ID9.op"
rc=$(SALA_OP_STUCK=on SALA_OP_CLAUDE="$HOME/stub-helper" runop "$ID9")
[ "$(dval "$ID9" state)" = stuck ] && has "$(dval "$ID9" result)" "nothing was ended" && [ -z "$(dval "$ID9" helper)" ] && [ ! -e "$HOME/helper.called" ] && ! grep -q "claude -p" "$HOME/run.out" \
    && tmux has-session -t =sala-test-own9 2>/dev/null && ok "a no-words re-check mismatch with the helper switched on: stuck, no claude -p started (no helper= on the marker), nothing killed" \
    || bad "mismatch with helper on: rc=$rc called=$(cat "$HOME/helper.called" 2>/dev/null) marker: $(cat "$OPS/done/$ID9.op" 2>/dev/null | tail -8) log: $(tail -4 "$HOME/run.out")"
out=$(spawn sala-test-own10 "$(uuid 92)" "$PO")
enq_as "$PO" retire sala-test-own10 --from sala-test-owner; ID10=$ID
sed -i '/^ownrow=/d' "$OPS/$ID10.op"
rc=$(SALA_OP_STUCK=on SALA_OP_CLAUDE="$HOME/stub-helper" runop "$ID10")
[ "$(dval "$ID10" state)" = stuck ] && [ -z "$(dval "$ID10" helper)" ] && [ ! -e "$HOME/helper.called" ] && tmux has-session -t =sala-test-own10 2>/dev/null && ok "a no-words marker without its row id, helper on: stuck, no claude -p" || bad "no ownrow, helper on: rc=$rc marker: $(cat "$OPS/done/$ID10.op" 2>/dev/null | tail -8)"
# control: an operation queued WITH words that goes stuck for another reason still gets its helper (the attempt is recorded as helper= on the marker)
out=$(spawn sala-test-own11 "$(uuid 93)" "$PO")
enq_as "" retire sala-test-own11 --from sala-test-owner --words "Rowan asked for it"; ID11=$ID
[ -n "$ID11" ] && sed -i '/^arg=/d' "$OPS/$ID11.op"
rc=$(SALA_OP_STUCK=on SALA_OP_CLAUDE="$HOME/stub-helper" runop "$ID11")
[ -n "$ID11" ] && [ -n "$(dval "$ID11" helper)" ] && ok "control: the same helper setting still gives an operation with words its one claude -p (helper= recorded)" || bad "control: id=$ID11 rc=$rc marker: $(cat "$OPS/done/$ID11.op" 2>/dev/null | tail -8) log: $(tail -4 "$HOME/run.out")"
tmux kill-session -t =sala-test-own11 2>/dev/null; dropall
# a short-lived child of the throwaway's pane, gone (a zombie, whose environment reads empty) between the listing and the read, is skipped
out=$(spawn sala-test-own12 "$(uuid 94)" "$PO"); R12=$(rowq sala-test-own12 id)
W=$(tmux new-window -d -P -F '#{window_id}' -t =sala-test-own12: "env SALA_SESSION_ID=$R12 bash -c 'sleep 1 & exec sleep 3144'")
zombie_child() { local p; p=$(pgrep -f 'sleep [3]144' | head -1); [ -n "$p" ] && ps -o stat= --ppid "$p" 2>/dev/null | grep -q Z; }
waitfor "zombie_child" 30 || bad "the zombie child did not appear"
enq_as "$PO" retire sala-test-own12 --from sala-test-owner
[ "$RC" = 0 ] && [ "$(queued)" = 1 ] && ok "a child that exited (a zombie with an empty environment) is skipped: the retire queues" || bad "zombie child: rc=$RC queued=$(queued) — $OUT"
tmux kill-window -t "$W"; dropall

echo "== a throwaway with no live spawner is ended by any session (no words needed)"
enq_as "$PO" retire sala-test-nospawn --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_ANY" ] && [ -z "$(mval "$ID" words)" ] && [ -n "$(mval "$ID" ownrow)" ] && ok "a row with no spawner and a throwaway name (*-test-*), asked by owner: queued, note '$NW_ANY', row id stored" || bad "nospawn from owner: rc=$RC — $OUT"
dropall
enq_as "$PX" retire sala-test-nospawn --from sala-test-other
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_ANY" ] && ok "the same asked by another session: queued" || bad "nospawn from other: rc=$RC — $OUT"
dropall
callin sala-test-human env TMUX_PANE="$PANE_O" "$SALA" op retire sala-test-nospawn --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "no caller in a Claude session's pane, still refused for a no-spawner throwaway" || { bad "human, nospawn: rc=$RC queued=$(queued) — $OUT"; dropall; }
eval "$(sed -n '/^op_throwaway_name()/,/^}/p' "$ROOT/lib/op.sh")"
names_ok=1
for n in scratch-20300101-fern sala-check-oak01 x-test-y a-probe-b sala-test-nospawn; do op_throwaway_name "$n" || { names_ok=0; bad "op_throwaway_name refuses $n"; }; done
for n in sala-plain-nospawn demo-builder scratchy testing-x checkpoint-main sala-test probe-x; do op_throwaway_name "$n" && { names_ok=0; bad "op_throwaway_name takes $n"; }; done
[ "$names_ok" = 1 ] && ok "the throwaway names: scratch-*, *-check-*, *-test-*, *-probe-* are taken; a plain name, an agent's name and near misses are not"
driver_up sala-test-gone
out=$(spawn sala-test-orph2 "$(uuid 102)" sala-test-gone); out2=$(spawn sala-plain-orph "$(uuid 103)" sala-test-gone)
[ "$(rowq sala-test-orph2 spawned_by)" = sala-test-gone ] && [ "$(rowq sala-plain-orph spawned_by)" = sala-test-gone ] && ok "two throwaways started by a session (sala-test-gone) that is then closed" || bad "orph rows: '$(rowq sala-test-orph2 spawned_by)' '$(rowq sala-plain-orph spawned_by)' $out $out2"
enq_as "$PO" retire sala-test-orph2 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "was started by 'sala-test-gone', who is still live" && ok "while its spawner is live: only the spawner may" || { bad "orph while spawner live: rc=$RC queued=$(queued) — $OUT"; dropall; }
tmux kill-session -t =sala-test-gone; waitfor "! tmux has-session -t =sala-test-gone 2>/dev/null" 20
enq_as "$PO" retire sala-test-orph2 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_ANY" ] && ok "the spawner gone: any session may (note '$NW_ANY')" || bad "orph, spawner gone: rc=$RC — $OUT"
dropall
refuse "a dead spawner but a name that is no throwaway's" "who is no longer live, but its name is not a throwaway's" "$PO" retire sala-plain-orph --from sala-test-owner

echo "== a SALA_MASTER line left in the config opens no door: nobody ends a live spawner's throwaway, a project agent or a side session"
SALA_MASTER=sala-test-other enq_as "$PX" retire sala-test-own2 --from sala-test-other
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "was started by 'sala-test-owner', who is still live" && ok "the session an old config names ends no throwaway of a live spawner" || { bad "old SALA_MASTER line: rc=$RC queued=$(queued) — $OUT"; dropall; }
SALA_MASTER=sala-test-other enq_as "$PX" retire sala-test-proj --from sala-test-other
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "is a project agent, not a throwaway" && ok "nor a project agent" || { bad "old SALA_MASTER line, project: rc=$RC queued=$(queued) — $OUT"; dropall; }
SALA_MASTER=sala-test-other enq_as "$PX" retire sala-test-sidey --from sala-test-other
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "is a side session" && ok "nor a side session" || { bad "old SALA_MASTER line, side: rc=$RC queued=$(queued) — $OUT"; dropall; }
out=$(spawn sala-test-projnos "$(uuid 104)"); sessions_set sala-test-projnos project=projects/test role=front
refuse "a no-spawner row with a project and a throwaway name (the name alone is never enough)" "is a project agent, not a throwaway" "$PO" retire sala-test-projnos --from sala-test-owner
out=$(spawn sala-test-sidenos "$(uuid 105)"); sessions_set sala-test-sidenos side=1
refuse "a no-spawner side session with a throwaway name" "is a side session" "$PO" retire sala-test-sidenos --from sala-test-owner
record_set missing   # (the row below stands in for one made before the record listed the name: a spawn under a record that lists it would write its project and role)
out=$(spawn sala-test-mapped "$(uuid 106)")
record_set fresh   # (the base record again: it lists sala-test-mapped on projects/test)
refuse "a row with no project that is on a project's agents map (stackshot's record)" "is on a project's agents map" "$PO" retire sala-test-mapped --from sala-test-owner
# a bare spawn of a name the record lists is that project's agent: the row gets its project and role from the record (sessions tag --auto) and no throwaway tag
out=$(TAGGED=1 spawn sala-test-listed "$(uuid 107)")
[ "$(rowq sala-test-listed project)" = projects/test ] && [ "$(rowq sala-test-listed role)" = front ] && [ -z "$(rowq sala-test-listed throwaway)" ] \
    && ok "a bare spawn of a name the record lists takes its project and role from it, and is no throwaway" \
    || bad "bare spawn of a listed name: project='$(rowq sala-test-listed project)' role='$(rowq sala-test-listed role)' throwaway='$(rowq sala-test-listed throwaway)'"
enq_as "$PO" retire sala-test-nospawn --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && ok "with the record present, a name it does not list is still ended" || bad "record present, unlisted name: rc=$RC — $OUT"
dropall

echo "== a bypass flag, --keep-web and --id are never taken with no words (an owner's call, not a throwaway's)"
for fl in --busy --skip-writeup --self --leave-items --keep-web --force; do
    enq_as "$PO" retire sala-test-own1 --from sala-test-owner "$fl"
    if [ "$fl" = --force ]; then want="retire has no --force any more"; else want="takes no bypass flag and no --id"; fi
    [ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "$want" && ok "own throwaway, $fl, no words: refused at queue time, nothing queued, the message says what to change" || { bad "$fl no words: rc=$RC queued=$(queued) — $OUT"; dropall; }
    enq_as "$PO" retire "$fl" sala-test-own1 --from sala-test-owner   # the flag before the name
    [ "$RC" != 0 ] && [ "$(queued)" = 0 ] && ok "the same with $fl before the name: refused" || { bad "$fl first: rc=$RC queued=$(queued) — $OUT"; dropall; }
done
enq_as "$PO" retire sala-test-own1 --from sala-test-owner --busy --words "Rowan said force it"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" words)" = "Rowan said force it" ] && [ -z "$(mval "$ID" nowords)" ] && ok "with --words, --busy queues as before (words kept, no nowords note)" || bad "busy with words: rc=$RC — $OUT"
dropall
enq_as "$PO" retire --id 0a0000aa-0000 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "takes no bypass flag and no --id" && ok "--id with no words: refused at queue time, nothing queued" || { bad "--id no words: rc=$RC queued=$(queued) — $OUT"; dropall; }
dropall
out=$(spawn sala-test-flag1 "$(uuid 131)" "$PO")
enq_as "$PO" retire sala-test-flag1 --from sala-test-owner; IDF=$ID
[ "$RC" = 0 ] && [ -n "$IDF" ] && sed -i '/^arg=sala-test-flag1$/a arg=--busy' "$OPS/$IDF.op"   # a marker edited by hand after queueing: the runner asks again
rm -f "$HOME/helper.called"   # (an earlier control in this file started the stub on purpose)
rc=$(SALA_OP_STUCK=on SALA_OP_CLAUDE="$HOME/stub-helper" runop "$IDF")
[ "$(dval "$IDF" state)" = stuck ] && has "$(dval "$IDF" result)" "takes no bypass flag and no --id" && has "$(dval "$IDF" result)" "nothing was ended" && [ -z "$(dval "$IDF" helper)" ] && [ ! -e "$HOME/helper.called" ] && tmux has-session -t =sala-test-flag1 2>/dev/null \
    && ok "a no-words marker with --busy added by hand: the runner goes stuck, nothing ended, no claude -p helper (rc=$rc)" || bad "runner --busy: rc=$rc id=$IDF marker: $(cat "$OPS/done/$IDF.op" "$OPS/$IDF.op" 2>/dev/null | tail -8) log: $(tail -4 "$HOME/run.out")"
tmux kill-session -t =sala-test-flag1 2>/dev/null; dropall

echo "== the agents-map check fails closed for the any-session door (a review finding: a record that cannot answer is a refusal)"
for st in stale missing garbage; do
    record_set "$st"
    refuse "any session, a throwaway with no spawner, record $st" "could not confirm that 'sala-test-nospawn' is unlisted" "$PO" retire sala-test-nospawn --from sala-test-owner
    enq_as "$PO" retire sala-test-own1 --from sala-test-owner
    [ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NOWORDS" ] && ok "the spawner's own throwaway, record $st: still queued (its registry row is the proof)" || bad "spawner, record $st: rc=$RC — $OUT"
    dropall
done
record_set stale
echo "== no page reader is the second opinion any more: with the record stale, a pages.py that says the name is unlisted (or on no page) changes nothing, and it is never run"
PG_UNL=$(stub_pages unl 3 "not on the agents map of projects/x")
PG_NOP=$(stub_pages nop 0 "no project page for this name: nothing to check")
rm -f "$HOME/pages-ran"
SALA_AGENT_CHECK_SCRIPT=$PG_UNL refuse "stale record, a pages.py that answers 'unlisted' (exit 3)" "could not confirm that 'sala-test-nospawn' is unlisted" "$PO" retire sala-test-nospawn --from sala-test-owner
SALA_AGENT_CHECK_SCRIPT=$PG_NOP refuse "stale record, a pages.py that answers 'no project page'" "could not confirm that 'sala-test-nospawn' is unlisted" "$PO" retire sala-test-nospawn --from sala-test-owner
record_set fresh
SALA_AGENT_CHECK_SCRIPT=$PG_UNL refuse "a fresh record that lists the name refuses whatever a pages.py would say" "is on a project's agents map" "$PO" retire sala-test-mapped --from sala-test-owner
[ ! -e "$HOME/pages-ran" ] && ok "the pages.py stub was never run (the record is read alone)" || bad "pages.py ran $(wc -l < "$HOME/pages-ran") time(s)"

echo "== a plain-named row: its own spawner ends it, another live session does not (a review finding)"
out=$(spawn sala-plain-own "$(uuid 121)" "$PO"); out2=$(spawn sala-plain-othown "$(uuid 122)" "$PX")
[ "$(rowq sala-plain-own spawned_by)" = sala-test-owner ] && [ "$(rowq sala-plain-othown spawned_by)" = sala-test-other ] && ok "two rows with a plain name: one owner started, one other started" || bad "plain rows: '$(rowq sala-plain-own spawned_by)' '$(rowq sala-plain-othown spawned_by)' $out $out2"
refuse "another session, a row owner started under a name that is no throwaway's" "was started by 'sala-test-owner', who is still live" "$PX" retire sala-plain-own --from sala-test-other
enq_as "$PX" retire sala-plain-othown --from sala-test-other
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NOWORDS" ] && ok "a plain-named row it started itself: queued by the spawner door (note '$NOWORDS')" || bad "own plain row: rc=$RC — $OUT"
dropall

echo "== a pane with no row id is bound by its name alone, so the name must be a throwaway's and a fresh answer must say unlisted (a review finding)"
idless_pane() {  # <tmux session name> <uuid n> → a fake claude with no SALA_SESSION_ID (a pane from before row ids, or a victim) under that tmux session name
    tmux set-environment -g FAKE_SESSION_ID "$(uuid "$2")"; tmux set-environment -g FAKE_NAME "$1"
    tmux new-session -d -s "$1" "env -u SALA_SESSION_ID $HOME/.local/bin/claude"
    fake_up "$1" || bad "the id-less fake claude '$1' did not come up"
}
out=$(spawn sala-plain-dead "$(uuid 141)" "$PO"); tmux kill-session -t =sala-plain-dead; waitfor "! tmux has-session -t =sala-plain-dead 2>/dev/null" 20
idless_pane sala-test-victim3 143; tmux rename-session -t =sala-test-victim3 sala-plain-dead
refuse "a victim pane with no row id renamed onto a dead plain-named row owner started (the spawner door)" "carries no row id on any process (a pane from before ids) and its name is not a throwaway's" "$PO" retire sala-plain-dead --from sala-test-owner
tmux kill-session -t =sala-plain-dead 2>/dev/null
out=$(spawn sala-test-dead2 "$(uuid 142)" "$PO"); tmux kill-session -t =sala-test-dead2; waitfor "! tmux has-session -t =sala-test-dead2 2>/dev/null" 20
idless_pane sala-test-victim4 144; tmux rename-session -t =sala-test-victim4 sala-test-dead2
for st in stale missing; do
    record_set "$st"
    refuse "a pane with no row id under a throwaway name, spawner door, record $st" "could not confirm that 'sala-test-dead2' is unlisted" "$PO" retire sala-test-dead2 --from sala-test-owner
done
record_set fresh
enq_as "$PO" retire sala-test-dead2 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && ok "a pane with no row id under a throwaway name and a fresh unlisted answer: queued (by design all there is to bind it is the name)" || bad "id-less, fresh record: rc=$RC — $OUT"
dropall
tmux kill-session -t =sala-test-dead2 2>/dev/null

echo "== an old row: a pane from before row ids is bound by its name when it is a Claude Code process; a renamed session never is"
out=$(spawn sala-test-old "$(uuid 111)"); ROLD=$(rowq sala-test-old id)
tmux kill-session -t =sala-test-old; waitfor "! tmux has-session -t =sala-test-old 2>/dev/null" 20
tmux set-environment -g FAKE_SESSION_ID "$(uuid 111)"; tmux set-environment -g FAKE_NAME sala-test-old
tmux new-session -d -s sala-test-old "env -u SALA_SESSION_ID $HOME/.local/bin/claude"   # the fake claude of a pane started before row ids: no SALA_SESSION_ID
fake_up sala-test-old || bad "the id-less fake claude did not come up"
enq_as "$PO" retire sala-test-old --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_ANY" ] && [ "$(mval "$ID" ownrow)" = "$ROLD" ] && ok "a Claude pane under the name that carries no row id: queued by name binding (note '$NW_ANY')" || bad "old row: rc=$RC — $OUT"
IDOLD=$ID
rc=$(runop "$IDOLD")
[ "$(dval "$IDOLD" state)" = done ] && ! tmux has-session -t =sala-test-old 2>/dev/null && ok "and the runner's second check passes it: state done, session gone" || bad "old row run: rc=$rc session $(tmux has-session -t =sala-test-old 2>&1) marker: $(cat "$OPS/done/$IDOLD.op" "$OPS/$IDOLD.op" 2>/dev/null | tail -8) log: $(tail -5 "$HOME/run.out")"
dropall
out=$(spawn sala-test-ghr "$(uuid 112)"); tmux kill-session -t =sala-test-ghr; waitfor "! tmux has-session -t =sala-test-ghr 2>/dev/null" 20
out=$(spawn sala-test-victim2 "$(uuid 113)")
tmux rename-session -t =sala-test-victim2 sala-test-ghr
enq_as "$PO" retire sala-test-ghr --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "is not the throwaway on that registry row" && ok "a session renamed to a no-spawner throwaway's name (it carries another row's id): refused" || { bad "renamed, no spawner: rc=$RC queued=$(queued) — $OUT"; dropall; }
tmux kill-session -t =sala-test-ghr 2>/dev/null

echo "== the runner passes a no-spawner throwaway and the note stays on the archived marker"
out=$(spawn sala-test-anyrun "$(uuid 114)")
: > "$POSTS"
enq_as "$PO" retire sala-test-anyrun --from sala-test-owner; IDA=$ID
has "$OUT" "queued op $IDA" && ! has "$OUT" "one post" && ok "the queued line promises the owner no post for a throwaway's retire" || bad "queued line: $OUT"
rc=$(runop "$IDA")
[ ! -s "$POSTS" ] && ok "a throwaway's retire that succeeded posts nothing" || bad "posted: $(<"$POSTS")"
[ "$(dval "$IDA" state)" = done ] && [ "$(dval "$IDA" nowords)" = "$NW_ANY" ] && ! tmux has-session -t =sala-test-anyrun 2>/dev/null && ok "queued by owner, run: done, session gone, the archived marker keeps '$NW_ANY'" || bad "anyrun: rc=$rc marker: $(cat "$OPS/done/$IDA.op" "$OPS/$IDA.op" 2>/dev/null | tail -8) log: $(tail -5 "$HOME/run.out")"
dropall

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
